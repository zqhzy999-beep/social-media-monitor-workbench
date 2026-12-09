from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from zoneinfo import ZoneInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_beijing_now
from app.database import get_settings, log_task
from app.scraper import run_chrome_scrape_for_date
from app.ai_advisor import generate_daily_ai_report

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
scheduler = AsyncIOScheduler(timezone=SHANGHAI_TZ)
JOB_ID = "middle_east_perfume_daily_1600_job"


async def execute_daily_pipeline(
    target_date: Optional[str] = None,
    trigger_type: str = "scheduled_1600",
    run_scraper: bool = True,
    run_ai: bool = True,
) -> Dict[str, Any]:
    """
    核心自动化流水线（每日北京时间 16:00 自动触发，也可在界面一键手动触发）：
    Step 1: 连接 Chrome 远程调试端口 (--remote-debugging-port) 抓取昨日 Facebook / TikTok / Instagram 数据并入库 SQLite
    Step 2: 触发 AI 中东香水垂类分析引擎，生成转化漏斗诊断与【建议之后怎么做】并存档
    """
    if not target_date:
        target_date = (get_beijing_now() - timedelta(days=1)).strftime("%Y-%m-%d")

    scrape_info = {}
    ai_info = {}
    try:
        if run_scraper:
            scrape_info = await run_chrome_scrape_for_date(target_date)
        if run_ai:
            ai_info = await generate_daily_ai_report(target_date, force_refresh=True)

        detail_msg = (
            f"目标日期 {target_date} 执行完毕｜"
            f"数据采集：{scrape_info.get('summary', '已跳过抓取，使用现有库内数据')}｜"
            f"AI引擎：{ai_info.get('model_used', '已生成')}"
        )
        log_entry = log_task(
            trigger_type=trigger_type,
            status="success",
            details=detail_msg,
            platform_feedback=scrape_info.get("platform_feedback", []),
        )
        return {
            "status": "success",
            "target_date": target_date,
            "scrape_result": scrape_info,
            "ai_report": ai_info,
            "log_entry": log_entry,
            "message": detail_msg,
        }
    except Exception as exc:
        err_msg = f"目标日期 {target_date} 任务异常：{str(exc)}"
        log_task(trigger_type=trigger_type, status="failed", details=err_msg)
        return {
            "status": "failed",
            "target_date": target_date,
            "error": str(exc),
            "message": err_msg,
        }


def start_scheduler() -> None:
    """启动 APScheduler，固定设定在每天北京时间 16:00 自动触发"""
    settings = get_settings()
    hour = int(settings.get("schedule_hour", 16))
    minute = int(settings.get("schedule_minute", 0))

    if scheduler.get_job(JOB_ID):
        scheduler.remove_job(JOB_ID)

    scheduler.add_job(
        execute_daily_pipeline,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=SHANGHAI_TZ),
        id=JOB_ID,
        name="每日16:00中东香水社媒抓取与AI诊断",
        replace_existing=True,
        kwargs={"trigger_type": "scheduled_1600", "run_scraper": True, "run_ai": True},
    )

    if not scheduler.running:
        scheduler.start()


def reschedule_daily_job(hour: int = 16, minute: int = 0) -> None:
    if scheduler.get_job(JOB_ID):
        scheduler.reschedule_job(
            JOB_ID,
            trigger=CronTrigger(hour=hour, minute=minute, timezone=SHANGHAI_TZ),
        )


def get_scheduler_status() -> Dict[str, Any]:
    now_bj = get_beijing_now()
    now_dubai = datetime.now(ZoneInfo("Asia/Dubai"))
    now_riyadh = datetime.now(ZoneInfo("Asia/Riyadh"))

    job = scheduler.get_job(JOB_ID)
    next_run_str = "每日 16:00 (Asia/Shanghai)"
    if job and job.next_run_time:
        next_run_str = job.next_run_time.astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")

    settings = get_settings()
    return {
        "running": scheduler.running,
        "job_id": JOB_ID,
        "schedule_rule": f"每天北京时间 {int(settings.get('schedule_hour', 16)):02d}:{int(settings.get('schedule_minute', 0)):02d}",
        "next_run_beijing": next_run_str,
        "clocks": {
            "beijing": now_bj.strftime("%Y-%m-%d %H:%M:%S"),
            "dubai": now_dubai.strftime("%H:%M (%m-%d)"),
            "riyadh": now_riyadh.strftime("%H:%M (%m-%d)"),
        },
    }
