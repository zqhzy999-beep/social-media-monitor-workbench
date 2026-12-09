#!/usr/bin/env bash
# ============================================================
# 🌸 中东香水外贸社媒智能工作台 - Mac 双击一键全自动启动器
# ============================================================
cd "$(dirname "$0")"

echo "🌸 正在启动「中东香水外贸 · 社媒智能监控与多维报表工作台」..."

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    cp .env.example .env
fi

if [ ! -d ".venv" ]; then
    echo "📦 正在初始化 Python 虚拟环境..."
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt -q
fi

# 1. 自动检查并启动 Chrome 9222 远程调试端口
if ! lsof -i :9222 >/dev/null 2>&1; then
    echo "🌐 正在开启 Chrome 远程调试模式 (Port: 9222)..."
    ./launch_chrome_debug.sh 9222 >/dev/null 2>&1
fi

# 2. 延迟 1.5 秒后自动在浏览器中打开工作台页面
(sleep 1.5 && open "http://127.0.0.1:8080") &

# 3. 启动 FastAPI 后端与 16:00 APScheduler 定时引擎
echo "✅ 服务已启动！浏览器将自动打开 http://127.0.0.1:8080"
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080
