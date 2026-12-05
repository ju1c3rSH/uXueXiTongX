## v1.17.206 (2026-12-05)

### 新功能
- llm: 引入 provider 适配层，统一 OpenAI Chat Completions / OpenAI Responses / Anthropic Messages 三种协议的调用、思考强度与流式输出
- search: 双通道联网检索，支持 off / engine / ai_native / both 四种模式，并可按厂商方言下发原生搜索工具
- search: 检索结果清洗、去重、排序与字符预算控制
- feat: continue_after_completion 模式，课程完成后自动循环下一章节

### 修复
- quiz: 校验字体数据，并以 iframe HTML 作为兜底
- quiz: 选项选择更稳健，跳过会提交空白答案的提交
- gui: 先连接 finished 信号再派发任务，重置时销毁旧控件树
- 启动崩溃、脚本重复注入与答题管线稳定性问题

### 构建与工程
- build: 切换到 PyInstaller 6 one-folder 布局，包体积减半
- build: 打包时收集 LLM 模块与 OCR 模型，且不加载原生库
- build: 移除打包脚本中已无意义的 PySide6 排除项（项目全程使用 PyQt5）
- chore: 删除旧 QML GUI（src/gui/）及相关文档引用
- chore: 停止跟踪 qfluentwidgets 运行时生成的 config/config.json
- chore: 新增 Linux 启动脚本 launch.sh
- chore: 清理源码中冗余注释
- ci: 新增 GitHub Actions 工作流，推送 tag 后自动构建并发布 Release

### 文档
- README 与 README_EN 更新；新增英文 README、推广素材与 GitHub issue 模板

---

**完整变更历史:** [v1.13.178...v1.17.206](https://github.com/ju1c3rSH/uXueXiTongX/compare/v1.13.178...v1.17.206)
