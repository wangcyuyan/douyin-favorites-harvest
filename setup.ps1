param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw "找不到 Python（$Python）。请先安装 Python 3.10+，或用 -Python 指定解释器路径。"
}

Write-Host "[1/4] 创建虚拟环境 .venv ..."
& $Python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败" }

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
Write-Host "[2/4] 升级 pip ..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "升级 pip 失败" }

Write-Host "[3/4] 安装 Python 依赖 ..."
& $VenvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "安装 requirements.txt 失败" }

Write-Host "[4/4] 下载 Playwright Firefox 浏览器 ..."
& $VenvPython -m playwright install firefox
if ($LASTEXITCODE -ne 0) { throw "安装 Playwright Firefox 失败" }

Write-Host ""
Write-Host "[OK] 安装完成。下一步运行："
Write-Host "  .\.venv\Scripts\python.exe scripts\login_douyin.py"
Write-Host "首次运行会在弹出窗口显示二维码，请用抖音 App 扫码。"
