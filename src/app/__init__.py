"""主程序模块"""

__all__: list[str] = [
    "TaskManager",
]

import inspect
import itertools
import logging
import time
from collections.abc import Callable
from typing import Any

from PyQt5.QtCore import (
    QCoreApplication,
    QEventLoop,
    QObject,
    QThread,
    pyqtSignal,
    pyqtSlot,
)

from ._config_manager import Configuration
from ._driver_manager import CourseHandler


class TaskExecutor(QObject):
    """业务执行器类, 运行在独立线程中, 负责业务的注册和执行。"""

    def __init__(self, parent=None, finish: Callable[[int, object], Any] = lambda _, __: None,
                 error_signal: pyqtSignal | None = None):
        super().__init__(parent)
        self._task_registry: dict[str, object] = {}
        self._finish: Callable[[int, object], Any] | None = finish
        self._error_signal: pyqtSignal | None = error_signal

        self._register_tasks()
        logging.info("已注册业务列表: %s", list(self._task_registry.keys()))

    def _register_tasks(self) -> None:
        """注册所有业务类的方法到任务列表"""
        handlers: list[object] = [
            Configuration(),
            CourseHandler(
                on_error=lambda msg: self._error_signal.emit(msg)
                if self._error_signal else None
            ),
        ]
        for handler in handlers:
            for name, _ in inspect.getmembers(handler, predicate=inspect.ismethod):
                if not name.startswith('_'):
                    if name in self._task_registry:
                        logging.warning("业务%s已存在, 原有业务将被覆盖", name)
                    self._task_registry[name] = handler

    @pyqtSlot(int, str, list)
    def exec(self, job_id: int, task_name: str, args: list) -> None:
        """执行指定业务"""
        handler = self._task_registry.get(task_name)
        result: Any = None
        if handler is None:
            logging.error("未找到业务%s", task_name)
        else:
            try:
                task_method = getattr(handler, task_name)
                result = task_method(*args)
            except Exception:
                logging.exception("执行业务 '%s' 时发生异常", task_name)

        if self._finish:
            self._finish(job_id, result)

    def shutdown(self) -> None:
        """释放业务执行器持有的资源（不负责关闭驱动）

        驱动关闭由 :meth:`TaskManager.close` 统一编排，此处只做清理，
        避免与调用方的关闭流程重复触发 driver_quit。
        """
        self._task_registry.clear()
        self._finish = None
        logging.info("业务执行器已关闭, 业务列表已清空。")



class TaskManager(QObject):
    """业务管理器, 负责管理工作线程和业务分发"""
    finished: pyqtSignal = pyqtSignal(int, object)
    _execute: pyqtSignal = pyqtSignal(int, str, list)  # jobId, taskName, args
    error_emitted: pyqtSignal = pyqtSignal(str)  # async error from handlers

    def __init__(self, parent=None):
        super().__init__(parent)
        self._job_id_counter = itertools.count(1)
        self._thread = QThread()
        self._executor = TaskExecutor(finish=self.on_finished,
                                      error_signal=self.error_emitted)

        self._executor.moveToThread(self._thread)
        self._execute.connect(self._executor.exec)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()
        self._results: dict[int, object] = {}
        # 关闭流程中用于判断 driver_quit 是否已被工作线程处理完毕
        self._driver_quit_done: bool = False

    @pyqtSlot(str, list, result=int)
    def dispatch(self, task_name: str, args: list) -> int:
        """分发业务到工作线程并返回业务ID（线程不可用时返回 -1）"""
        job_id = next(self._job_id_counter)
        logging.info("执行业务 '%s' (ID: %d)", task_name, job_id)
        if self._thread.isRunning():
            self._execute.emit(job_id, task_name, args)
        else:
            logging.error("工作线程未启动, 任务 '%s' 未派发", task_name)
            return -1
        return job_id

    @pyqtSlot(int, object)
    def on_finished(self, job_id: int, result: object) -> None:
        """业务完成回调"""
        logging.info("业务(ID: %d)完成, 返回值: %s", job_id, result)
        self._results[job_id] = result
        if job_id == 0:
            # 关闭流程的哨兵任务：标记 driver_quit 已落盘
            self._driver_quit_done = True
        self.finished.emit(job_id, result)

    @pyqtSlot(int, result=str)
    def get_result(self, job_id: int) -> str:
        """获取指定ID的业务结果"""
        result = self._results.pop(job_id, "")
        logging.info("获取业务(ID: %d)结果: %s",
            job_id,
            str(result)
        )
        return str(result)

    #: 关闭流程的总预算（秒）。含「等待 driver_quit 落盘」与「等待线程退出」两段，
    #: 二者共享此预算 —— 否则两段各自计时会让实际冻结时长远超此值。
    #: 工作线程可能正忙于启动浏览器 / 下载驱动，单次任务可达数十秒；
    #: 这里必须有界，否则主线程会被无限期冻结（Qt 的 BlockingQueuedConnection
    #: 本身不带超时，wait 根本轮不到执行）。
    SHUTDOWN_GRACE_SECONDS: int = 8

    def close(self) -> None:
        """清理工作线程和业务执行器

        driver_quit 负责在退出前落盘cookies 与 history_url。原先用普通
        queued emit，紧随其后的 thread.quit() 会让事件循环停止处理待投递
        事件，导致这段逻辑被静默跳过、用户下次启动需重新登录。

        但 BlockingQueuedConnection 没有超时：若工作线程正卡在长任务
        （Selenium Manager 下载驱动、driver.get 加载页面）上，主线程会被
        无限期冻结，只能杀进程。因此改为「尽力保存 + 有界放弃」：
        在总预算内轮询等待；预算耗尽后同步兜底一次（避免浏览器残留成
        孤儿进程），再继续退出流程。

        已知取舍：同步兜底本身无法被预算打断——driver_quit 内含
        get_cookies()/quit() 网络 IO，浏览器假死时该调用会一直阻塞。
        这是有意的选择：登录态丢失只是下次多扫一次码，而界面永久
        无响应只能杀进程。若确需硬上界，应改为记录 PID 并在进程外
        终止浏览器进程树，而非在此同步等待。
        """
        deadline = time.monotonic() + self.SHUTDOWN_GRACE_SECONDS

        if self._thread.isRunning():
            self._request_driver_quit(deadline)

        self._thread.quit()
        remaining = max(0.0, deadline - time.monotonic())
        exited = self._thread.wait(int(remaining * 1000))

        # 兜底：预算耗尽时 driver_quit 很可能还没被工作线程执行，
        # 此处同步补一次——否则浏览器进程会残留成孤儿进程。
        # driver_quit 自身已加锁幂等，与工作线程并发调用不会重复执行。
        if not self._driver_quit_done:
            logging.warning("预算耗尽，同步兜底关闭浏览器（可能略微超出预算）")
            self._quit_driver_sync()

        if not exited:
            # 工作线程仍在收尾。额外给一小段宽限期让它自然结束——
            # QThread 的析构本身是延迟安全的（实测残留线程不会导致
            # abort），但让线程干净收尾可避免解释器退出时仍在跑 Selenium IO。
            # 这里刻意不再无限等待：那正是本方法要避免的界面冻结。
            logging.warning("工作线程未在预算内退出，给予宽限期收尾")
            if self._thread.wait(2000):
                logging.info("工作线程已在宽限期内退出")
            else:
                logging.error("工作线程仍在运行，将随进程退出一并回收")
        else:
            logging.info("工作线程已正常退出")

        self._executor.shutdown()
        logging.info("程序已退出")

    def _quit_driver_sync(self) -> None:
        """在工作线程之外同步关闭驱动

        CourseHandler.driver_quit 已用锁保证幂等与线程安全，
        与工作线程的并发调用只会有一方真正执行。
        """
        try:
            self._executor.exec(0, "driver_quit", [])
        except Exception:
            logging.exception("退出时关闭驱动失败")

    def _request_driver_quit(self, deadline: float) -> None:
        """投递 driver_quit 并在给定截止时间前等待其落盘完成

        使用 queued 连接而非 BlockingQueuedConnection：后者会阻塞主线程
        直到工作线程空闲，在长任务场景下没有上限。改为在预算内反复
        processEvents，让已投递的事件有机会被取出执行；工作线程一旦处理完
        就会经 finished 信号回传 job_id=0，据此提前结束等待。
        """
        try:
            self._execute.emit(0, "driver_quit", [])
        except Exception:
            logging.exception("退出前投递 driver_quit 失败，配置可能未保存")
            return

        while time.monotonic() < deadline:
            app = QCoreApplication.instance()
            if app is not None:
                # 排空主线程队列，让 finished(0) 有机会被处理
                app.processEvents(QEventLoop.AllEvents, 50)
            if self._driver_quit_done or not self._thread.isRunning():
                break
            time.sleep(0.02)

        if not self._driver_quit_done:
            logging.warning(
                "driver_quit 未在 %.0f 秒预算内完成（工作线程繁忙），"
                "将同步兜底关闭驱动；登录态可能未保存，下次需重新登录",
                self.SHUTDOWN_GRACE_SECONDS,
            )

