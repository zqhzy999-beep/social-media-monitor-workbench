# 🌸 社媒监控工作台（中东香水外贸 · 多维报表与智能分析）

专为跨境 **“中东香水外贸（Oud 乌木沉香、高浓 Extrait 香精、迪拜皇家天鹅绒礼盒定制、B2B 批发拿样、WhatsApp 引流）”** 业务量身定制的社媒数据监控、自动化抓取与 AI 实战复盘工作台。

---

## ✨ 核心功能亮点

1. **🎀 可爱清新马卡龙粉色系 UI**：
   - 采用柔和樱花粉（Pastel Pink）与圆角毛玻璃卡片设计，内置 **北京 (UTC+8) / 迪拜 (UTC+4) / 沙特利雅得 (UTC+3)** 实时三地世界时钟。
   - 独立四大板块切换：**【每日日报】**、**【每周周报】**、**【每月月报】**、**【数据录入/导入管理】**。
   - 支持 **【📋 一键复制日报/周报/月报文本】**（带排版 Emoji，可直接发微信/飞书/企微群）与 **【📥 一键导出存档 (.md / .csv)】**。

2. **⏰ 每天北京时间 16:00 定时调度 + Chrome 远程调试抓取**：
   - 基于 `APScheduler` 固定设定在每天 **`Asia/Shanghai` 16:00** 自动触发。
   - 通过 `--remote-debugging-port=9222` 挂载并复用本地已登录好后台的 Google Chrome，自动抓取 **TikTok、Instagram、Facebook** 创作者中心数据。
   - 采用 **“自动抓取 + 手动表单/CSV/Excel 批量导入”双轨制**，所有数据统一持久化保存在本地 SQLite 数据库（`perfume_workbench.db`）。

3. **🧠 中东香水垂类定制 AI 诊断与实战建议**：
   - 预留大模型接口（支持 **DeepSeek / OpenAI** 及所有兼容 OpenAI 格式接口），也可在未填 Key 时无缝启用内置的 **中东香水外贸专家规则引擎**。
   - 每日自动生成：**昨日数据与四阶转化漏斗诊断** + **【建议之后怎么做】**（① 选题与钩子微调、② 私信与 WhatsApp 引导动作、③ 结合沙特/迪拜时差与礼拜作息的最佳发帖时段）。

---

## 🚀 一键启动与运行步骤

### 第一步：启动工作台服务

在项目根目录下打开终端（Terminal），执行一键启动脚本：

```bash
chmod +x start.sh launch_chrome_debug.sh
./start.sh
```

> 或手动使用虚拟环境运行：
> ```bash
> python3 -m venv .venv
> source .venv/bin/activate
> pip install -r requirements.txt
> uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
> ```

启动后在浏览器访问：**http://127.0.0.1:8080**

---

### 第二步：开启 Chrome 远程调试模式（复用日常登录态）

为了让后台在每天下午 16:00 安全挂载并读取您已登录的 Facebook / TikTok / Instagram 创作者中心数据，请使用远程调试端口启动 Chrome：

**方式 A（推荐，直接运行辅助脚本）：**
```bash
./launch_chrome_debug.sh
```

**方式 B（手动命令行启动）：**
- **macOS**：
  ```bash
  /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.chrome-perfume-workbench"
  ```
- **Windows (PowerShell)**：
  ```powershell
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:USERPROFILE\.chrome-perfume-workbench"
  ```

首次打开该 Chrome 窗口后，登录好您的 **TikTok Studio / Instagram / Meta Business Suite** 账号并保持窗口不关闭即可。您可以在网页右上角点击 **【🌐 Chrome 调试 & AI 设置】** 实时查看 9222 端口连接状态。

---

### 第三步：配置大模型 API Key（DeepSeek / OpenAI）

支持两种配置方式（任选其一）：

1. **网页可视化配置（最方便）**：
   - 打开工作台网页 `http://127.0.0.1:8080`，点击右上角 **【⚙️ API Key / 调试端口配置】**。
   - 点击 **【⚡ 一键填入 DeepSeek 官方配置】** 或 **【⚡ 一键填入 OpenAI 配置】**，粘贴您的 `API Key` 并点击保存，即刻生效并写入本地 SQLite！
2. **环境变量 `.env` 配置**：
   - 编辑项目根目录下的 `.env` 文件：
     ```env
     LLM_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
     LLM_BASE_URL=https://api.deepseek.com/v1
     LLM_MODEL=deepseek-chat
     ```

---

### 第四步：时区设置说明

- **定时触发时区**：后端 `APScheduler` 强制绑定北京时间 `pytz.timezone("Asia/Shanghai")`，即使您的电脑或云服务器处于海外时区，也会严格按照 **北京时间每天 16:00** 准时触发。
- **中东目标市场时差换算**：
  - 🇦🇪 **阿联酋迪拜 (UTC+4)**：比北京时间慢 4 小时（北京时间 16:00 = 迪拜时间 12:00）。
  - 🇸🇦 **沙特阿拉伯利雅得 (UTC+3)**：比北京时间慢 5 小时（北京时间 16:00 = 沙特时间 11:00）。
  - 工作台顶部导航栏内置了 **北京 / 迪拜 / 沙特** 三地实时时钟，方便随时对齐海湾六国客户作息。
