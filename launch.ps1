$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Windows 启动脚本（对应 Linux 侧的 launch.sh）
# 用法: .\launch.ps1
#
# 启动流程：准备虚拟环境 -> 用国内镜像源检查并补齐依赖 -> 启动主程序。
# 镜像源可通过环境变量 PYPI_MIRROR_URL 覆盖，默认清华源。

$VenvDir = Join-Path $PSScriptRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

# 1) 准备虚拟环境
if (-not (Test-Path $VenvPython)) {
    Write-Host "[launch] 未找到虚拟环境 .venv，正在创建..." -ForegroundColor Cyan
    $BasePython = $null
    foreach ($cmd in @("py", "python", "python3")) {
        if (Get-Command $cmd -ErrorAction SilentlyContinue) {
            $BasePython = $cmd
            break
        }
    }
    if (-not $BasePython) {
        Write-Error "未找到 Python，请先安装 Python 3.11+ 并勾选 Add to PATH"
        exit 1
    }
    if ($BasePython -eq "py") {
        & py -3 -m venv $VenvDir
    } else {
        & $BasePython -m venv $VenvDir
    }
    if (-not (Test-Path $VenvPython)) {
        Write-Error "虚拟环境创建失败: $VenvDir"
        exit 1
    }
}

# 2) 依赖自检：缺失的包从国内镜像源安装（详见 src\tools\check_deps.py）
& $VenvPython "src\tools\check_deps.py" -r "requirements.txt"
if ($LASTEXITCODE -ne 0) {
    Write-Error "依赖检查或安装失败（退出码 $LASTEXITCODE）"
    exit $LASTEXITCODE
}

# 3) 启动主程序
& $VenvPython "src\main.py"
exit $LASTEXITCODE
