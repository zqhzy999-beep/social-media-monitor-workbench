#!/usr/bin/env bash
# ============================================================
# 🌐 一键开启 Chrome 远程调试模式 (端口 9222)
# 用于复用已登录的 Facebook / TikTok / Instagram 创作者中心后台
# ============================================================

PORT=${1:-9222}
PROFILE_DIR="$HOME/.chrome-perfume-workbench"

echo "🌸 正在启动 Chrome 远程调试模式 (Port: $PORT)..."
echo "📂 独立登录配置目录: $PROFILE_DIR"
echo "💡 首次打开后，请在此浏览器中登录您的 TikTok Studio / Instagram / Facebook 后台，之后每天 16:00 将自动复用该登录态抓取数据！"

"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port="$PORT" \
  --user-data-dir="$PROFILE_DIR" \
  --no-first-run \
  --no-default-browser-check \
  "https://www.tiktok.com/tiktokstudio/analytics" \
  "https://www.instagram.com/" \
  "https://business.facebook.com/latest/insights" &

echo "✅ Chrome 远程调试窗口已启动！调试接口: http://127.0.0.1:$PORT/json/version"
