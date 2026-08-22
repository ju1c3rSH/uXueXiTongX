## v1.13.178 (2026-06-16)

### 新功能
- versioning: 支持从资源文件读取版本号，打包后的 exe 不再依赖 .git 目录

### 修复
- build.ps1: 增强版本号捕获健壮性（ErrorAction + 2>$null + fallback）
- 补充打包缺失依赖：base64 显式引入 + onnxruntime 打包 hook
- script_page.py: 修正 retranslate 控件属性访问

### 文档
- README 添加界面预览截图

---

**完整变更历史:** [1.12.173...HEAD](https://github.com/anomalyco/XuexitongJS-Next/compare/1.12.173...HEAD)
