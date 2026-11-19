"""浏览器驱动模块"""
import asyncio
import base64
import dataclasses
import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

import aiofiles
import websockets
from selenium import webdriver
from selenium.common.exceptions import NoSuchDriverException, WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.firefox.options import Options as FirefoxOptions

from .auto_answer import run_pipeline
from .auto_answer._extract_html import looks_like_font
from .config import ConfigProvider
from .utils import get_path_config, global_config, save_config


@dataclasses.dataclass
class CourseSettings:
    """刷课相关设置"""
    browser: str
    url: dict[str, str]
    user_cookies: str
    restore_cookies: bool
    force_speed: bool
    speed: float

def load_settings() -> CourseSettings:
    """从 global_config 加载刷课相关设置"""
    ac_cfg: dict = global_config.get("auto_course", {})
    return CourseSettings(
        browser=ac_cfg.get("browser", ""),
        url={
            key: ac_cfg.get(f"{key}_url", "")
            for key in ["home", "login", "history"]
        },
        user_cookies=ac_cfg.get("user_cookies", ""),
        restore_cookies=ac_cfg.get("restore_cookies", True),
        force_speed=ac_cfg.get("force_speed", False),
        speed=ac_cfg.get("speed", 2.0),
    )

class CourseHandler:
    """网课处理类, 包含selenium浏览器驱动启动和 AI 答题所需的JS/PY 双向 WebSocket 服务"""
    def __init__(self, on_error: Callable[[str], None] | None = None):
        self._driver: webdriver.Firefox | webdriver.Edge | webdriver.Chrome | None = None
        self._ws_thread: threading.Thread | None = None
        self._ws_started: bool = False
        self._mouse_thread: threading.Thread | None = None
        self._monitor_thread: threading.Thread | None = None
        self._ws_client_count: int = 0
        self._settings = load_settings()
        self._script_code: str = ""
        self._monitor_active: bool = False
        self._monitor_generation: int = 0
        self._answer_lock: asyncio.Lock = asyncio.Lock()
        # 保护 driver_quit：关闭流程中工作线程与主线程兜底可能并发调用
        self._driver_quit_lock: threading.Lock = threading.Lock()
        self._on_error: Callable[[str], None] | None = on_error

    async def _messenger(self, websocket: websockets.ServerConnection) -> None:
        """WebSocket 消息处理器"""
        self._ws_client_count += 1
        ans_path: Path = get_path_config(False, "answers")
        try:
            async for msg in websocket:
                try:
                    await self._handle_message(msg, websocket, ans_path)
                except Exception:
                    logging.exception("处理 WS 消息失败，连接保持")
        finally:
            self._ws_client_count -= 1

    async def _run_answer_pipeline(self, payload: str, ans_path: Path) -> str:
        """在锁内完成「写载荷 → 跑管线 → 读答案」，返回最终答案 JSON

        整段必须持锁：多个标签页/章节可能几乎同时发来quizData，
        若写载荷在锁外，被后一个请求覆盖后前一个请求就会读到别人的题目，
        导致答案交叉污染。

        另：管线执行前先把答案文件清空为 []，否则管线异常时会把上一次
        运行的答案当成本轮结果回传。
        """
        async with self._answer_lock:
            que_path: Path = get_path_config(False, "original_questions")
            try:
                async with aiofiles.open(que_path, "w", encoding="utf-8") as f:
                    await f.write(payload)
                async with aiofiles.open(ans_path, "w", encoding="utf-8") as f:
                    await f.write("[]")
                await run_pipeline()
                async with aiofiles.open(ans_path, encoding="utf-8") as f:
                    return await f.read()
            except Exception:
                logging.exception("答题管线执行失败，回传空答案以放弃本次填答")
                return "[]"

    async def _handle_message(
        self,
        msg: str | bytes,
        websocket: websockets.ServerConnection,
        ans_path: Path,
    ) -> None:
        """处理单条消息（异常由调用方兜底，避免杀死整个连接）"""
        try:
            data: dict = json.loads(msg)
        except json.JSONDecodeError:
            logging.warning("收到非JSON消息，已忽略")
            return

        msg_type: str = data.get("type", "")

        if msg_type in ("testDocHtml", "quizData"):
            if msg_type == "testDocHtml":
                payload: str = data.get("html", "")
                logging.info("收到问题HTML, 长度: %d", len(payload))
            else:
                font_base64: str = data.get("fontBase64", "")
                # JS 取不到字体时会回传 iframe 的 HTML，作为 Python 侧的兜底来源
                html_fallback: str = data.get("html", "")
                ttf = get_path_config(False, "obf_font")
                try:
                    if font_base64:
                        font_bytes = base64.b64decode(font_base64)
                        # 校验后再落盘：JS 偶发传空/垃圾数据时不能留下 0 字节坏字体
                        if looks_like_font(font_bytes):
                            ttf.write_bytes(font_bytes)
                        else:
                            logging.warning(
                                "字体预存数据非法（%d 字节），已跳过（管线将自行降级）",
                                len(font_bytes),
                            )
                except Exception as e:
                    logging.warning("字体预存失败(管线将自行降级): %s", e)
                payload = json.dumps({
                    "fontBase64": font_base64,
                    "html": html_fallback,
                    "questions": data.get("questions", []),
                    "images": data.get("images", []),
                }, ensure_ascii=False)
                logging.info(
                    "收到 quizData, %d 题, %d 图片",
                    len(data.get("questions", [])),
                    len(data.get("images", [])),
                )

            ans_json: str = await self._run_answer_pipeline(payload, ans_path)
            await websocket.send(ans_json)

        elif msg_type == "configSync":
            payload_dict: dict = data.get("payload", {})
            ac: dict = global_config.setdefault("auto_course", {})
            if payload_dict.get("historyUrl"):
                ac["history_url"] = payload_dict["historyUrl"]
            if payload_dict.get("currentUrl"):
                ac["current_url"] = payload_dict["currentUrl"]
            save_config()
            logging.info("配置已自动更新: %s", payload_dict)
        else:
            logging.info("收到未处理消息类型 %s: %s", msg_type, str(data)[:200])

    def _launch_websocket(self):
        """启动 WebSocket 服务器"""
        async def run(port: int = 8765):
            try:
                server = await websockets.serve(self._messenger, "localhost", port)
            except OSError as e:
                # 绑定失败(端口占用等)必须复位标志并上报，否则 WS 功能静默失效直到重启
                self._ws_started = False
                msg = f"WebSocket 端口 {port} 绑定失败，答题功能不可用: {e}"
                logging.error(msg)
                if self._on_error:
                    self._on_error(msg)
                return
            logging.info("WebSocket服务器已启动 ws://localhost:%d", port)
            try:
                await asyncio.Future()
            finally:
                server.close()
                await server.wait_closed()
        asyncio.run(run())

    def _init_driver(
        self,
        headless: bool = True,
        browser: str = "Firefox"
    ) -> webdriver.Firefox | webdriver.Edge | webdriver.Chrome:
        """初始化浏览器驱动"""
        driver_map: dict = {
            "Chrome": (webdriver.Chrome, ChromeOptions),
            "Firefox": (webdriver.Firefox, FirefoxOptions),
            "Edge": (webdriver.Edge, EdgeOptions),
        }

        driver_cls, options_cls = driver_map.get(browser, driver_map["Firefox"])
        options: FirefoxOptions | EdgeOptions | ChromeOptions = options_cls()

        if isinstance(options, FirefoxOptions):
            options.set_preference("intl.accept_languages", "zh-CN")
        else:
            options.add_argument("--lang=zh-CN")
        if headless:
            options.add_argument("--headless")

        logging.info("正在通过 Selenium Manager 查找 %s 驱动并启动浏览器...", browser)
        t0: float = time.time()
        driver = driver_cls(options=options)
        logging.info("%s 驱动初始化完成（耗时 %.1f 秒）", browser, time.time() - t0)
        return driver

    def _parse_cookies(self, cookie_str: str) -> list:
        """将标准 cookie 字符串解析为 selenium cookies 列表"""
        cookies = []
        for item in cookie_str.split(';'):
            if '=' in item:
                name, value = item.strip().split('=', 1)
                cookies.append({'name': name, 'value': value})
        return cookies

    def _inject_cookies(self) -> None:
        if self._settings.user_cookies.strip() == "":
            logging.info("用户 Cookie 为空, 跳过注入")
            return

        cookies = self._parse_cookies(self._settings.user_cookies)
        injected = 0
        for cookie in cookies:
            try:
                self._driver.add_cookie(cookie)
                injected += 1
            except Exception as e:
                logging.warning("Cookie 注入失败: %s → %s", cookie.get("name", "?"), e)
        logging.info("已成功设置 %d / %d 个 Cookie", injected, len(cookies))

    def _init_script(self) -> str:
        """初始化 JS 脚本"""
        script_path: Path = get_path_config(True, "js_script")
        logging.info("正在加载脚本: %s", script_path)
        with Path(script_path).open(encoding="utf-8") as f:
            main_script: str = f.read()

        logging.info("脚本已加载, 长度: %d", len(main_script))

        behavior = ConfigProvider.get_behavior()
        options: str = f"""
            globalThis.LAUNCH_OPTION = 1;
            globalThis.FORCE_SPEED = {str(self._settings.force_speed).lower()};
            globalThis.SPEED = {self._settings.speed};
            globalThis.POLL_INTERVAL_MS = {behavior.poll_interval_ms};
            globalThis.POLL_MAX_RETRY = {behavior.poll_max_retry};
            globalThis.CONTINUE_AFTER_COMPLETION = {str(behavior.continue_after_completion).lower()};
        """
        return "\n".join([options, main_script])

    def _start_script_monitor(self) -> None:
        """启动 JS 存活监控线程（双速检测 + 代际计数防新旧线程并存）"""
        current = self._monitor_thread
        if (
            current is not None
            and current.is_alive()
            and getattr(current, "generation", -1) == self._monitor_generation
        ):
            logging.info("[uX] 存活监控已在运行中，跳过重复启动")
            return
        # 代际 +1：旧线程（可能仍在最长 30s 的 sleep 中）唤醒后检测到代际不符即自行退出
        self._monitor_generation += 1
        gen = self._monitor_generation

        def monitor_loop():
            fast_mode = True
            fast_count = 0
            consecutive_failures = 0
            MAX_FAILURES = 3
            while self._monitor_active and self._monitor_generation == gen:
                if self._ws_client_count > 0:
                    fast_mode = False
                    fast_count = 0
                else:
                    if not fast_mode:
                        fast_mode = True
                    fast_count += 1

                if fast_mode and fast_count >= 3:
                    if self._driver is None:
                        # 驱动已退出（程序关闭中），无需继续探测
                        break
                    try:
                        alive = self._driver.execute_script(
                            "return !!window._uxAlive"
                        )
                        if alive:
                            fast_count = 0
                            consecutive_failures = 0
                        else:
                            logging.warning("[uX] JS 存活检测失败，重新注入...")
                            self._inject_script()
                            fast_count = 0
                    except Exception as e:
                        consecutive_failures += 1
                        if consecutive_failures >= MAX_FAILURES:
                            msg = (
                                f"[uX] 监控连续 {MAX_FAILURES} 次失败，"
                                f"浏览器可能已断开: {e}"
                            )
                            logging.error(msg)
                            if self._on_error:
                                self._on_error(msg)
                            break
                        fast_count = 0

                interval = 3 if fast_mode else 30
                time.sleep(interval)

            # 仅当代际仍有效时清除标志，避免被重启流程的新线程误清
            if self._monitor_generation == gen:
                self._monitor_active = False

        thread = threading.Thread(target=monitor_loop, daemon=True)
        thread.generation = gen
        self._monitor_thread = thread
        self._monitor_active = True
        thread.start()
        logging.info("[uX] 存活监控已启动 (generation=%d)", gen)

    def _switch_to_last_window(self, *, raise_on_error: bool = False) -> bool:
        """切换到最后一个标签页；无可用窗口时返回 False

        :param raise_on_error: 区分「主动退出」与「异常断连」。
            浏览器崩溃时 window_handles 抛 WebDriverException——若在此吞掉，
            调用方（如 pretend_active）就无法感知断连，on_error 也就不会触发。
            故需要上报断连的调用方应传 True，让异常继续向上抛。
            driver_quit 场景传 False，保持原有的静默容错。
        """
        if self._driver is None:
            return False
        try:
            handles = self._driver.window_handles
            if not handles:
                logging.warning("当前无可用标签页")
                return False
            self._driver.switch_to.window(handles[-1])
            return True
        except WebDriverException as e:
            logging.warning("切换到最新标签页失败: %s", e)
            if raise_on_error:
                raise
            return False

    def _inject_script(self) -> None:
        """重新注入 JS 脚本"""
        if not self._switch_to_last_window(raise_on_error=True):
            logging.error("[uX] 无可用标签页，跳过脚本注入")
            return
        try:
            self._script_code = self._init_script()
            self._driver.execute_script(self._script_code)
            logging.info("[uX] JS 脚本重新注入成功")
        except Exception as e:
            logging.error("[uX] JS 脚本重新注入失败: %s", e)

    def _launch_ws_server(self) -> None:
        if self._ws_started:
            logging.warning("WebSocket 服务器已在运行中，跳过重复启动")
            return
        self._ws_started = True
        self._ws_thread = threading.Thread(target=self._launch_websocket, daemon=True)
        self._ws_thread.start()

    def _cookies_to_str(self, cookies: list) -> str:
        """将 selenium cookies 列表转为标准 cookie 字符串"""
        return "; ".join([f"{c['name']}={c['value']}" for c in cookies])

    def _verify_browser(self, browser: str) -> None:
        """测试浏览器是否正常工作"""
        t_start: float = time.time()
        self._driver = self._init_driver(headless=False, browser=browser)
        t_driver: float = time.time()
        logging.info("%s 进程已启动（%.1f 秒），正在验证...", browser, t_driver - t_start)

        self._driver.get("about:blank")
        logging.info("%s about:blank 加载完成（%.1f 秒）", browser, time.time() - t_driver)

        self._settings.browser = browser
        # 用 setdefault 避免配置异常时抛 KeyError 中断启动
        global_config.setdefault("auto_course", {})["browser"] = browser
        save_config()

    def _safe_get(self, url: str, label: str) -> bool:
        """访问页面，空URL 直接拒绝

        driver.get("") 在 EdgeDriver/ChromeDriver 上会触发原生崩溃
        （GetHandleVerifier 堆栈，invalid argument），而非抛 Python 异常。
        配置缺失时必须先拦下来，否则浏览器直接挂掉。
        """
        target: str = (url or "").strip()
        if not target:
            logging.warning("%s URL 为空，已跳过访问（请在设置页填写）", label)
            return False
        if not target.lower().startswith(("http://", "https://", "about:", "file:", "data:")):
            logging.warning("%s URL 格式可疑（缺少协议头）: %r，已跳过访问", label, target)
            return False
        self._driver.get(target)
        logging.info("已打开%s: %s", label, target)
        return True

    def _open_website(self) -> None:
        try:
            if not self._safe_get(self._settings.url["home"], "主页面"):
                logging.error("主页面 URL 无效, 已在空白页停留, 请到「设置」页填写 URL")
                return
            if self._settings.restore_cookies and self._settings.user_cookies.strip() != "":
                self._inject_cookies()
                time.sleep(0.5)
                if len(self._settings.url["history"].strip()) > 0:
                    self._safe_get(self._settings.url["history"], "历史页面")
                else:
                    logging.warning("历史页面 URL 为空, 无法打开历史页面")
            else:
                logging.info("历史为空或记忆功能未开启, 进入默认登录界面")
                self._safe_get(self._settings.url["login"], "登录页面")
        except WebDriverException as e:
            logging.error("访问页面失败: %s, 请检查网络连接并重启应用", e)

    def refresh_settings(self) -> None:
        """刷新配置"""
        self._settings = load_settings()

    def launch_driver(self) -> bool:
        if self._driver is not None:
            logging.warning("浏览器驱动已存在，请先执行 driver_quit")
            return True
        if self._settings.browser == "":
            logging.info("未指定浏览器内核, 尝试依次启动 Firefox、Edge、Chrome")
        else:
            logging.info("尝试启动指定的 %s 浏览器", self._settings.browser)

        for browser in (
            ["Firefox", "Edge", "Chrome"] if self._settings.browser == ""
            else [self._settings.browser]
        ):
            t_attempt: float = time.time()
            try:
                self._verify_browser(browser)
                logging.info("%s 启动成功（总计 %.1f 秒）", browser, time.time() - t_attempt)
                break
            except (NoSuchDriverException, WebDriverException) as e:
                logging.warning("%s 启动失败（%.1f 秒）: %s", browser, time.time() - t_attempt, e)

        if self._driver is None:
            logging.error("所有浏览器内核均启动失败, 请检查浏览器是否已安装")
            return False
        self._open_website()
        return True

    def launch_script(self) -> bool:
        if self._driver is None:
            logging.error("浏览器驱动未启动，无法注入脚本")
            return False
        if not self._switch_to_last_window():
            logging.error("无可用标签页，无法注入脚本")
            return False
        self.refresh_settings()
        self._script_code = self._init_script()
        self._launch_ws_server()

        time.sleep(2)
        try:
            self._driver.execute_script(self._script_code)
        except WebDriverException as e:
            logging.error("脚本注入失败: %s", e)
            return False
        logging.info("js脚本注入成功")

        self._start_script_monitor()
        return True

    def pretend_active(self) -> None:
        if self._mouse_thread is not None and self._mouse_thread.is_alive():
            logging.warning("鼠标模拟已在运行中，跳过重复启动")
            return

        def mouse_action():
            try:
                while True:
                    if self._driver is None:
                        break
                    # 断连交由 except 统一上报；仅「无标签页」等正常情况静默退出
                    if not self._switch_to_last_window(raise_on_error=True):
                        logging.info("无可用标签页，鼠标模拟线程退出")
                        break
                    scroll_value = secrets.randbelow(101) - 50
                    self._driver.execute_script(
                        "window.scrollBy(0, arguments[0]);",
                        scroll_value
                    )
                    time.sleep(secrets.randbelow(31) + 30)
            except (WebDriverException, AttributeError) as e:
                msg = f"浏览器连接已断开，鼠标模拟线程退出: {e}"
                logging.error(msg)
                if self._on_error:
                    self._on_error(msg)
        self._mouse_thread = threading.Thread(target=mouse_action, daemon=True)
        self._mouse_thread.start()

    def restart_browser(self) -> None:
        logging.info("===== 开始重启浏览器 =====")
        # 用代际失效旧监控线程：仅置标志会让重启后的监控被「已在运行」守卫跳过
        self._monitor_generation += 1
        self._monitor_active = False
        self.driver_quit()
        time.sleep(2)
        self.refresh_settings()
        if not self.launch_driver() or self._driver is None:
            msg = "浏览器重启失败：无法启动浏览器驱动"
            logging.error(msg)
            if self._on_error:
                self._on_error(msg)
            return
        time.sleep(1)
        if not self.launch_script():
            logging.error("浏览器重启失败：脚本注入失败")
            return
        time.sleep(1)
        self.pretend_active()
        logging.info("===== 浏览器重启完成 =====")

    def driver_quit(self) -> None:
        """关闭浏览器驱动（线程安全、可重入调用）

        关闭流程中本方法可能被两个线程同时触发：工作线程经信号执行一次，
        主线程在预算耗尽后还会同步兜底一次。原先无保护，存在 check-then-act
        竞态——两线程都通过 `if self._driver is not None`，后到者在
        `driver, self._driver = self._driver, None` 处取到 None，
        `driver.quit()` 抛 AttributeError（而 except 只捕获 WebDriverException），
        异常还会打断 cookie 落盘。故用锁 + 二次判空保证只执行一次。
        """
        with self._driver_quit_lock:
            if self._driver is None:
                logging.info("浏览器驱动未启动或已关闭")
                return
            try:
                if self._switch_to_last_window() and self._settings.restore_cookies:
                    # 用 setdefault 避免缺少 auto_course 段时抛错，导致 cookie 无法落盘
                    ac: dict = global_config.setdefault("auto_course", {})
                    ac["user_cookies"] = self._cookies_to_str(
                        self._driver.get_cookies()
                    )
                    ac["history_url"] = self._driver.current_url
                    logging.info("已保存最新的 cookies 和 history_url 至配置文件")
                    save_config()

            except WebDriverException:
                logging.error("驱动被人为关闭, 保存 cookies 和 history_url 失败")
            finally:
                # 先解除引用再退出，避免 quit() 对已死驱动抛异常导致残留非 None
                driver, self._driver = self._driver, None
                try:
                    driver.quit()
                except WebDriverException as e:
                    logging.warning("驱动 quit() 异常(已忽略): %s", e)
                except AttributeError:
                    logging.warning("驱动引用已失效, 跳过 quit()")
                logging.info("浏览器驱动已关闭")
