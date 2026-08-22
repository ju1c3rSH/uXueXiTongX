# 知乎/CSDN 技术长文大纲

> 标题候选：
> - 《一个学习通自动化工具的完整架构：Selenium + WebSocket + 注入式 JS 的三方协作》
> - 《字体反混淆实战：当题库文字变成"乱码"，我用 OCR 重建了字形映射》

技术向内容既能引流又不易被当成广告，还能吸引贡献者。以下是大纲，成文时每节配代码片段（直接引用仓库文件）。

## 一、问题域与总体架构（引言）

- 目标平台特点：三层 iframe 嵌套、动态渲染、反后台检测
- 三层架构图：GUI(PyQt5) → Python(Selenium + WS Server) → JS(注入脚本)
- 为什么选 WebSocket 而不是轮询 `execute_script`：双向推送、低延迟、断线重连语义清晰
- 配图：`README.md` AI 答题流程图

## 二、注入式 JS 的工程化

- **重注入问题**：`execute_script` 反复注入同一上下文 → 顶层必须用 `var`
- **反检测三板斧**：覆写 `visibilityState`/`hidden`（记得 `configurable: true`！）、拦截 `visibilitychange`、代理 `addEventListener`
- **锁与冷却**：`nextLock` / `videoLock` / `handleIframeLock` 的职责划分；async 函数里"锁提前释放"的经典陷阱（贴 video.js 修复前后的 diff）
- **MutationObserver 取消链**：代际计数 vs 局部 cancel token

## 三、Python 侧的稳定性设计

- 双速看门狗：WS 在线 30s 慢巡、离线 3s 快巡 + `_uxAlive` 探活自动重注入
- 代际计数解决"重启浏览器后监控线程丢失"竞态（贴 _driver_manager.py 片段）
- asyncio 事件循环被同步重活阻塞 → keepalive 超时断连的排查过程；`asyncio.to_thread` + 锁串行化方案
- 配置原子写：临时文件 + `os.replace`，损坏自愈回退默认

## 四、AI 答题管线（核心章节）

### 4.1 字体反混淆
- 学习通 `font-cxsecret` 机制：常用汉字码位重映射
- 老方案哈希表的局限 → ddddocr 字形识别重建映射表
- 流程：CSSOM 提取 base64 TTF → 渲染单字 → OCR → 映射 JSON
- 引用：`_create_map.py`

### 4.2 题目结构化与图片处理
- DOM 提取为 JSON；`[图片#N]` 占位符索引对齐问题（JS 端与 Python 端索引约定）
- aiohttp 并发下载 + 信号量限流 + 公式图片走 LaTeX OCR
- 引用：`quiz.js extractQuizData`、`_image_processor.py`

### 4.3 Prompt 工程
- 批量作答的题号对齐坑：批内序号 vs 全局题号（真实事故案例，修复 diff 很有说服力）
- JSON Mode 强制结构化输出 + 兜底默认答案
- 可选联网搜索上下文、可选视觉模式的消息构造

## 五、踩坑合集（流量密码章节）

1. `Object.defineProperty` 不加 `configurable` 导致二次注入必崩
2. PyQt5 里 `QButtonGroup.buttonClicked` 的 `sender()` 是按钮组不是按钮
3. PyInstaller 打包后 `__file__` 相对的资源全部失效
4. websockets 默认 ping_timeout=20s 与慢任务处理的冲突
5. tomlkit 半截写入导致的启动崩溃循环

## 六、结尾

- 开源地址、协议（CC BY-NC）、免责声明
- "仅供学习交流"定位声明
- 欢迎提 PR/Issue

---

### 发布建议

- 知乎发全文，CSDN/博客园同文或拆成两篇（架构篇 + 字体反混淆篇）
- 文末互链 B站演示视频
- 首图用架构图，别用软件截图（避免秒被判为广告）
