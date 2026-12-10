# 发布流程

本项目用 **推送 tag** 触发 GitHub Actions 自动构建并发布 Release。

## 版本号规则

版本号由提交历史推导，不存在需要手工维护的版本文件：

```
1.<以 feat 开头的提交数>.<提交总数>
```

唯一实现位于 `.github/scripts/compute_version.py`，CI 与 `build.ps1` 共用它。
查看当前版本：

```bash
python .github/scripts/compute_version.py
```

构建时该版本号会写入 `src/resources/version.txt`（该文件不入库）。

## 发布步骤

1. **确认工作区干净**，所有改动已提交并推送到 `master`：

   ```bash
   git status -sb
   git push origin master
   ```

2. **确认版本号**（记下这个值，tag 要与它一致）：

   ```bash
   python .github/scripts/compute_version.py    # 例如 1.18.209
   ```

3. **（可选）撰写 Release Notes**。文件名必须是 `RELEASE_NOTES_<tag>.md`，
   例如 `RELEASE_NOTES_v1.18.209.md`。不写也能发布，
   工作流会按「自上一个 tag 起的提交记录」自动生成。

   ```bash
   python .github/scripts/gen_release_notes.py --tag v1.18.209 --output RELEASE_NOTES_v1.18.209.md
   ```

   > 注意：新增这个文件本身会产生一次提交，版本号随之变化。
   > **先提交 Release Notes，再重新执行第 2 步取最终版本号**，否则 tag 会与版本对不上。

4. **打 tag 并推送**（这一步会真正触发发布）：

   ```bash
   git tag -a v1.18.209 -m "v1.18.209"
   git push origin v1.18.209
   ```

5. 在仓库的 **Actions → Build and Release** 里查看进度。
   构建约需 10 分钟，产物为 `uXueXiTongX-v1.18.209.zip`（附 `.sha256` 校验文件）。

## 工作流做了什么

| 步骤 | 说明 |
|---|---|
| 校验 tag | 必须形如 `vX.Y.Z`；手动触发时要求 tag 已存在于远端 |
| 计算版本 | 与 tag 不一致时给出警告（不阻断发布） |
| 构建 | `windows-latest` + Python 3.12，`build.ps1` 调用 PyInstaller 6 |
| 校验产物 | 确认 `dist/uXueXiTongX/uXueXiTongX.exe` 存在 |
| 打包 | 生成 zip 与 SHA256 校验文件 |
| 生成说明 | 仓库内 `RELEASE_NOTES_<tag>.md` 优先，其次按提交记录生成 |
| 发布 | 创建 GitHub Release；若已存在则更新附件与说明 |

## 失败重跑

Release 已存在时，工作流不会重复创建，而是覆盖附件（`--clobber`）并更新说明。
也可以在 Actions 页面手动触发 **Build and Release**，填入已存在的 tag 重跑。

### 补跑历史版本

手动触发时有两个输入：

| 输入 | 说明 |
|---|---|
| `tag` | 要发布的 tag，必须已经推送到远端 |
| `latest` | 是否标记为 Latest。**补跑历史版本时填 `false`**，否则旧版本会抢占 Latest 徽章 |

命令形式：

```bash
gh workflow run release.yml -f tag=v1.18.220 -f latest=false
```

补跑历史版本时，被 checkout 的是那个 tag 的代码，但 **CI 辅助脚本
（`compute_version.py` / `gen_release_notes.py` / `fix_pyqt_crt.py`）会从默认分支刷新**——
它们只服务于构建环境，与被打包的产品代码无关。这样即使那个 tag 的代码树里
还没有这些脚本，或者带着已修复的旧版本，也能正常构建。

## 本地自检

```bash
python -m py_compile .github/scripts/compute_version.py .github/scripts/gen_release_notes.py
python .github/scripts/compute_version.py
python .github/scripts/gen_release_notes.py --tag v1.18.209
```
