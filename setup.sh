#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"

echo "[1/4] 创建虚拟环境 .venv ..."
"$PYTHON" -m venv .venv
VENV_PY=".venv/bin/python"

echo "[2/4] 升级 pip ..."
"$VENV_PY" -m pip install --upgrade pip

echo "[3/4] 安装 Python 依赖 ..."
"$VENV_PY" -m pip install -r requirements.txt

echo "[4/4] 下载 Playwright Firefox 浏览器 ..."
"$VENV_PY" -m playwright install firefox

echo
echo "[OK] 安装完成。下一步运行："
echo "  .venv/bin/python scripts/login_douyin.py"
echo "首次运行会在弹出窗口显示二维码，请用抖音 App 扫码。"
