param(
    [switch]$Clean,
    [switch]$Debug
)

$ErrorActionPreference = "Stop"

if ($Clean -and (Test-Path "dist")) {
    Write-Host "Cleaning old build..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force "dist", "build" -ErrorAction SilentlyContinue
    Get-Item "*.spec" -Exclude "build.spec" -ErrorAction SilentlyContinue | Remove-Item -Force
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
if (-not (Test-Path "data\log")) {
    New-Item -ItemType Directory -Path "data\log" -Force | Out-Null
}
$logFile = (Resolve-Path "data\log").Path + "\build_$timestamp.log"

# 计算版本号——优先用仓库内的统一实现 .github/scripts/compute_version.py，
# 保证与 CI（ci.yml / release.yml）算出的版本完全一致；
# 脚本缺失或执行失败时回退到内联的 git 计数逻辑。
$savedEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"

$version = $null
$versionScript = ".github\scripts\compute_version.py"
if (Test-Path $versionScript) {
    $rawVersion = python $versionScript 2>$null
    if ($rawVersion) {
        $candidate = ($rawVersion | Select-Object -First 1).Trim()
        if ($candidate -match '^\d+\.\d+\.\d+$') {
            $version = $candidate
        } else {
            Write-Host "Warning: compute_version.py returned '$candidate', fallback to inline git counting" -ForegroundColor Yellow
        }
    }
}

if (-not $version) {
    $rawTotal = git rev-list --count HEAD 2>$null
    $total = ($rawTotal | Select-Object -First 1).Trim()
    if ($total -notmatch '^\d+$') {
        Write-Host "Warning: git rev-list --count HEAD returned '$rawTotal', fallback to git log" -ForegroundColor Yellow
        $total = (git log --oneline 2>$null | Measure-Object | Select-Object -ExpandProperty Count)
        if (-not $total) { $total = "0" }
    }

    $rawFeats = git rev-list --count --grep "^feat" HEAD 2>$null
    $feats = ($rawFeats | Select-Object -First 1).Trim()
    if ($feats -notmatch '^\d+$') {
        Write-Host "Warning: git rev-list --count --grep returned '$rawFeats', fallback to git log" -ForegroundColor Yellow
        $feats = (git log --oneline --grep "^feat" 2>$null | Measure-Object | Select-Object -ExpandProperty Count)
        if (-not $feats) { $feats = "0" }
    }
    $version = "1.$feats.$total"
}

$ErrorActionPreference = $savedEAP
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$versionFile = Join-Path (Resolve-Path "src/resources") "version.txt"
if (-not (Test-Path $versionFile)) {
    New-Item -ItemType File -Path $versionFile -Force | Out-Null
}
[System.IO.File]::WriteAllText($versionFile, $version, $utf8NoBom)

Write-Host "Building uXueXiTongX v$version ..." -ForegroundColor Cyan
Write-Host "Log: $logFile" -ForegroundColor DarkGray

$pyArgs = "--noconfirm build.spec"
if ($Debug) { $pyArgs += " --debug all" }

cmd /c "python -m PyInstaller $pyArgs > `"$logFile`" 2>&1"
Get-Content $logFile

if ($LASTEXITCODE -eq 0) {
    Write-Host "Build succeeded!" -ForegroundColor Green
    Write-Host "Output: $([System.IO.Path]::GetFullPath('dist/uXueXiTongX/'))" -ForegroundColor Green
    Write-Host "Run: .\dist\uXueXiTongX\uXueXiTongX.exe" -ForegroundColor Green
} else {
    Write-Host "Build failed, see log: $logFile" -ForegroundColor Red
    exit 1
}
