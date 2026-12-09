## v1.18.215 (2026-12-09)

### 修复
- isolate smoke test imports in subprocesses to survive native crashes
- force UTF-8 output so Chinese logs survive the Windows runner console

### 构建与工程
- harden the release pipeline and add release notes for v1.18.215
- add probe output to the smoke test step for diagnosis
- apply ruff fixes to the CI helper scripts
- replace inline import check with a diagnostic smoke test script

---

**完整变更历史:** [v1.18.209...v1.18.215](https://github.com/ju1c3rSH/uXueXiTongX/compare/v1.18.209...v1.18.215)
