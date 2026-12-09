import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(path):
        if not path or not Path(path).exists():
            return
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

DB_PATH = BASE_DIR / "perfume_workbench.db"
STATIC_DIR = BASE_DIR / "static"

DEFAULT_ACCOUNTS = {
    "TikTok": {
        "account_id": "@royal.oud.factory (ID: TK-88492015)",
        "account_name": "Royal Oud Perfume Factory 🇦🇪",
    },
    "Instagram": {
        "account_id": "@arabian_luxury_scents (ID: IG-59301842)",
        "account_name": "Arabian Velvet Perfume Gift Box",
    },
    "Facebook": {
        "account_id": "@GCCPerfumeWholesale (ID: FB-100089452310)",
        "account_name": "Dubai & KSA Perfume OEM Wholesale Hub",
    },
}

DEFAULT_CONFIG = {
    "llm_api_key": os.getenv("LLM_API_KEY", ""),
    "llm_base_url": os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"),
    "llm_model": os.getenv("LLM_MODEL", "deepseek-chat"),
    "chrome_debug_host": os.getenv("CHROME_DEBUG_HOST", "127.0.0.1"),
    "chrome_debug_port": int(os.getenv("CHROME_DEBUG_PORT", "9222")),
    "chrome_fallback_simulation": os.getenv("CHROME_FALLBACK_SIMULATION", "true").lower() in ("true", "1", "yes"),
    "scheduler_timezone": os.getenv("SCHEDULER_TIMEZONE", "Asia/Shanghai"),
    "schedule_hour": int(os.getenv("SCHEDULE_HOUR", "16")),
    "schedule_minute": int(os.getenv("SCHEDULE_MINUTE", "0")),
    "business_profile": "主营中东阿拉伯香水（Oud沉香、浓香精EDP、皇家天鹅绒定制礼盒、Bakhoor熏香、OEM/ODM贴牌批发），目标市场：阿联酋迪拜、沙特阿拉伯、科威特、卡塔尔等海湾六国（GCC），核心转化漏斗：短视频/图文引流 -> 评论区/Bio链接 -> WhatsApp私信留资与样品单成交。",
    "monitored_accounts": DEFAULT_ACCOUNTS,
}

SUPPORTED_PLATFORMS = ["TikTok", "Instagram", "Facebook"]

PERFUME_CATEGORIES = [
    "乌木沉香系列 (Oud & Agarwood)",
    "迪拜皇家礼盒定制 (Luxury Gift Set)",
    "72h长效浓香精 (Extrait de Parfum)",
    "大马士革玫瑰×琥珀 (Rose & Amber)",
    "OEM/ODM批发样品包 (B2B Sample Kit)",
    "传统阿拉伯熏香 (Bakhoor & Incense)",
]


def get_beijing_now() -> datetime:
    """获取当前北京时间 (Asia/Shanghai)"""
    tz = ZoneInfo(DEFAULT_CONFIG["scheduler_timezone"])
    return datetime.now(tz)
