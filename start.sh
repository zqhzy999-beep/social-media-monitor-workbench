#!/usr/bin/env bash
# ============================================================
# 🌸 中东香水外贸 · 社媒智能监控与多维报表工作台 - 一键启动脚本
# ============================================================
set -e

cd "$(dirname "$0")"

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    cp .env.example .env
    echo "✨ 已自动从 .env.example 生成默认 .env 配置文件"
fi

if [ ! -d ".venv" ]; then
    echo "📦 正在创建 Python 虚拟环境 (.venv)..."
    python3 -m venv .venv
fi

source .venv/bin/activate

echo "🔧 正在检查并安装依赖包..."
pip install --upgrade pip -q
pip install -r requirements.txt -q

HOST=${APP_HOST:-127.0.0.1}
PORT=${APP_PORT:-8080}

echo "============================================================"
echo "🌸 中东香水外贸社媒智能工作台已就绪！"
echo "👉 请在浏览器打开: http://${HOST}:${PORT}"
echo "⏰ 定时抓取任务: 每天北京时间 (Asia/Shanghai) 16:00 自动执行"
echo "============================================================"

exec uvicorn app.main:app --host "$HOST" --port "$PORT" --reload
