import asyncio
import csv
import io
import os
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import STATIC_DIR, PERFUME_CATEGORIES, SUPPORTED_PLATFORMS, DEFAULT_ACCOUNTS, get_beijing_now
from app.database import (
    init_db,
    upsert_metric,
    get_metrics_by_date,
    get_metrics_in_range,
    get_all_metrics,
    delete_metric,
    get_latest_available_date,
    get_available_dates,
    get_available_months,
    get_settings,
    update_settings,
    get_task_logs,
    log_task,
    get_account_info_for_platform,
)
from app.models import DailyMetricInput, SettingsUpdateInput, TriggerJobRequest
from app.scraper import check_chrome_debug_status
from app.ai_advisor import generate_daily_ai_report
from app.scheduler import (
    start_scheduler,
    reschedule_daily_job,
    get_scheduler_status,
    execute_daily_pipeline,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. 初始化 SQLite 数据库与 35 天中东香水样本数据
    init_db()
    # 2. 为最新一天预热生成一次 AI 日报（若尚不存在）
    latest_date = get_latest_available_date()
    await generate_daily_ai_report(latest_date, force_refresh=False)
    # 3. 启动每日北京时间 16:00 APScheduler 定时引擎
    start_scheduler()
    yield


app = FastAPI(
    title="🌸 中东香水外贸 · 社媒智能监控与多维报表工作台",
    description="专为跨境中东香水 B2B 获客与 WhatsApp 私信引流打造的全栈智能工作台",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/css", StaticFiles(directory=str(STATIC_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(STATIC_DIR / "js")), name="js")


def _calc_growth(curr: float, prev: float) -> float:
    if prev <= 0:
        return 100.0 if curr > 0 else 0.0
    return round(((curr - prev) / prev) * 100, 1)


@app.get("/", include_in_schema=False)
async def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


# ==========================================
# 1. 系统状态、Chrome检测、配置与立即执行接口
# ==========================================

@app.get("/api/system/status")
async def api_system_status():
    sched = get_scheduler_status()
    chrome = await check_chrome_debug_status()
    settings = get_settings()
    logs = get_task_logs(limit=12)

    # 隐藏部分 API Key 用于前端展示
    raw_key = settings.get("llm_api_key") or ""
    masked_key = f"{raw_key[:6]}...{raw_key[-4:]}" if len(raw_key) > 10 else ("已配置" if raw_key else "")

    latest_scrape_time = logs[0]["run_time"] if logs else get_beijing_now().strftime("%Y-%m-%d 16:00:00")

    return {
        "scheduler": sched,
        "chrome": chrome,
        "ai_configured": bool(raw_key.strip()),
        "ai_model": settings.get("llm_model", "deepseek-chat"),
        "ai_base_url": settings.get("llm_base_url", "https://api.deepseek.com/v1"),
        "masked_api_key": masked_key,
        "monitored_accounts": settings.get("monitored_accounts", DEFAULT_ACCOUNTS),
        "latest_scrape_time": latest_scrape_time,
        "perfume_categories": PERFUME_CATEGORIES,
        "supported_platforms": SUPPORTED_PLATFORMS,
        "recent_logs": logs,
    }


@app.get("/api/settings")
async def api_get_settings():
    s = get_settings()
    return s


@app.post("/api/settings")
async def api_update_settings(payload: SettingsUpdateInput):
    updates = {k: v for k, v in payload.dict().items() if v is not None}
    new_settings = update_settings(updates)
    if "schedule_hour" in updates or "schedule_minute" in updates:
        reschedule_daily_job(
            hour=int(new_settings.get("schedule_hour", 16)),
            minute=int(new_settings.get("schedule_minute", 0)),
        )
    return {"status": "ok", "settings": new_settings}


@app.post("/api/system/trigger")
async def api_trigger_pipeline(req: TriggerJobRequest):
    target_date = req.target_date or get_latest_available_date()
    result = await execute_daily_pipeline(
        target_date=target_date,
        trigger_type="manual_trigger",
        run_scraper=req.run_scraper,
        run_ai=req.run_ai,
    )
    return result


@app.post("/api/system/launch-chrome")
async def api_launch_chrome():
    """在网页端一键拉起本地 Chrome 远程调试模式 (--remote-debugging-port=9222)"""
    settings = get_settings()
    port = int(settings.get("chrome_debug_port", 9222))
    chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    profile_dir = os.path.expanduser("~/.chrome-perfume-workbench")

    if not os.path.exists(chrome_bin):
        return {"status": "error", "message": f"未找到 Chrome 路径: {chrome_bin}"}

    subprocess.Popen(
        [
            chrome_bin,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "https://www.tiktok.com/tiktokstudio/analytics",
            "https://www.instagram.com/",
            "https://business.facebook.com/latest/insights",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    await asyncio.sleep(2.2)
    status = await check_chrome_debug_status()
    return {"status": "ok", "chrome": status}


# ==========================================
# 2. 【每日日报】接口
# ==========================================

@app.get("/api/reports/daily")
async def api_daily_report(
    date: Optional[str] = Query(default=None, description="日报日期 YYYY-MM-DD"),
    refresh_ai: bool = Query(default=False, description="是否强制重新生成 AI 报告"),
):
    target_date = date or get_latest_available_date()
    rows = get_metrics_by_date(target_date)
    available_dates = get_available_dates(limit=60)

    dt = datetime.strptime(target_date, "%Y-%m-%d")
    prev_date = (dt - timedelta(days=1)).strftime("%Y-%m-%d")
    prev_rows = get_metrics_by_date(prev_date)

    total_views = sum(r["views"] for r in rows)
    total_likes = sum(r["likes"] for r in rows)
    total_comments = sum(r["comments"] for r in rows)
    total_shares = sum(r["shares"] for r in rows)
    total_interactions = total_likes + total_comments + total_shares
    total_profile_visits = sum(r["profile_visits"] for r in rows)
    total_inquiries = sum(r["whatsapp_inquiries"] for r in rows)
    total_posts = sum(r["posts_count"] for r in rows)

    prev_views = sum(r["views"] for r in prev_rows)
    prev_interactions = sum(r["likes"] + r["comments"] + r["shares"] for r in prev_rows)
    prev_profile_visits = sum(r["profile_visits"] for r in prev_rows)
    prev_inquiries = sum(r["whatsapp_inquiries"] for r in prev_rows)

    platform_breakdown = []
    for r in rows:
        p_inter = r["likes"] + r["comments"] + r["shares"]
        p_eng_rate = round((p_inter / r["views"]) * 100, 2) if r["views"] > 0 else 0.0
        p_inq_rate = (
            round((r["whatsapp_inquiries"] / r["profile_visits"]) * 100, 2)
            if r["profile_visits"] > 0
            else 0.0
        )
        view_share = round((r["views"] / total_views) * 100, 1) if total_views > 0 else 0.0
        inq_share = (
            round((r["whatsapp_inquiries"] / total_inquiries) * 100, 1) if total_inquiries > 0 else 0.0
        )
        platform_breakdown.append(
            {
                **r,
                "interactions": p_inter,
                "engagement_rate": p_eng_rate,
                "inquiry_conv_rate": p_inq_rate,
                "view_share_pct": view_share,
                "inquiry_share_pct": inq_share,
            }
        )

    ai_report = await generate_daily_ai_report(target_date, force_refresh=refresh_ai)
    recent_logs = get_task_logs(limit=8)
    latest_scrape_time = (
        max((r.get("updated_at") or "" for r in rows), default="")
        or (recent_logs[0]["run_time"] if recent_logs else "")
    )

    return {
        "report_date": target_date,
        "prev_date": prev_date,
        "available_dates": available_dates,
        "latest_scrape_time": latest_scrape_time,
        "recent_scrape_logs": recent_logs,
        "kpis": {
            "total_views": total_views,
            "views_dod": _calc_growth(total_views, prev_views),
            "total_interactions": total_interactions,
            "interactions_dod": _calc_growth(total_interactions, prev_interactions),
            "total_profile_visits": total_profile_visits,
            "profile_visits_dod": _calc_growth(total_profile_visits, prev_profile_visits),
            "total_inquiries": total_inquiries,
            "inquiries_dod": _calc_growth(total_inquiries, prev_inquiries),
            "total_posts": total_posts,
            "engagement_rate": round((total_interactions / total_views) * 100, 2) if total_views > 0 else 0.0,
            "whatsapp_conv_rate": (
                round((total_inquiries / total_profile_visits) * 100, 2)
                if total_profile_visits > 0
                else 0.0
            ),
        },
        "platform_breakdown": platform_breakdown,
        "funnel": [
            {"stage": "1. 内容总曝光 (Views)", "value": total_views},
            {"stage": "2. 社媒总互动 (赞/评/转)", "value": total_interactions},
            {"stage": "3. 主页/Bio链接点击", "value": total_profile_visits},
            {"stage": "4. WhatsApp私信询盘留资", "value": total_inquiries},
        ],
        "ai_report": ai_report,
    }


# ==========================================
# 3. 【每周周报】接口（7天聚合 + 周度环比增长）
# ==========================================

@app.get("/api/reports/weekly")
async def api_weekly_report(
    end_date: Optional[str] = Query(default=None, description="周报截止日期 YYYY-MM-DD"),
):
    target_end = end_date or get_latest_available_date()
    end_dt = datetime.strptime(target_end, "%Y-%m-%d")
    start_dt = end_dt - timedelta(days=6)
    prev_end_dt = start_dt - timedelta(days=1)
    prev_start_dt = prev_end_dt - timedelta(days=6)

    start_str = start_dt.strftime("%Y-%m-%d")
    prev_start_str = prev_start_dt.strftime("%Y-%m-%d")
    prev_end_str = prev_end_dt.strftime("%Y-%m-%d")

    curr_rows = get_metrics_in_range(start_str, target_end)
    prev_rows = get_metrics_in_range(prev_start_str, prev_end_str)

    # 汇总本周 vs 上周核心指标
    curr_views = sum(r["views"] for r in curr_rows)
    prev_views = sum(r["views"] for r in prev_rows)
    curr_inquiries = sum(r["whatsapp_inquiries"] for r in curr_rows)
    prev_inquiries = sum(r["whatsapp_inquiries"] for r in prev_rows)
    curr_interactions = sum(r["likes"] + r["comments"] + r["shares"] for r in curr_rows)
    prev_interactions = sum(r["likes"] + r["comments"] + r["shares"] for r in prev_rows)
    curr_pv = sum(r["profile_visits"] for r in curr_rows)
    prev_pv = sum(r["profile_visits"] for r in prev_rows)

    views_wow = _calc_growth(curr_views, prev_views)
    inquiries_wow = _calc_growth(curr_inquiries, prev_inquiries)
    interactions_wow = _calc_growth(curr_interactions, prev_interactions)
    pv_wow = _calc_growth(curr_pv, prev_pv)

    # 构建 7 天每日趋势序列
    date_list = [(start_dt + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    daily_map: Dict[str, Dict[str, Any]] = {
        d: {
            "date": d,
            "short_date": d[5:],
            "total_views": 0,
            "total_inquiries": 0,
            "total_interactions": 0,
            "TikTok_views": 0,
            "Instagram_views": 0,
            "Facebook_views": 0,
            "TikTok_inquiries": 0,
            "Instagram_inquiries": 0,
            "Facebook_inquiries": 0,
        }
        for d in date_list
    }

    for r in curr_rows:
        d = r["report_date"]
        if d in daily_map:
            p = r["platform"]
            daily_map[d]["total_views"] += r["views"]
            daily_map[d]["total_inquiries"] += r["whatsapp_inquiries"]
            daily_map[d]["total_interactions"] += r["likes"] + r["comments"] + r["shares"]
            daily_map[d][f"{p}_views"] = r["views"]
            daily_map[d][f"{p}_inquiries"] = r["whatsapp_inquiries"]

    daily_trend = [daily_map[d] for d in date_list]

    # 分平台本周 vs 上周对比（带出对应的抓取账号名称、账号ID、最近抓取时间、本次抓取反馈）
    platform_wow = []
    for p in SUPPORTED_PLATFORMS:
        p_rows = [r for r in curr_rows if r["platform"] == p]
        latest_p = p_rows[-1] if p_rows else {}
        acc_info = get_account_info_for_platform(p)
        acc_name = latest_p.get("account_name") or acc_info["account_name"]
        acc_id = latest_p.get("account_id") or acc_info["account_id"]
        last_scraped = latest_p.get("updated_at") or get_beijing_now().strftime("%Y-%m-%d 16:00:00")
        fb_msg = latest_p.get("scrape_feedback") or f"✅ 账号 {acc_name} ({acc_id}) 抓取正常"

        c_p_views = sum(r["views"] for r in p_rows)
        p_p_views = sum(r["views"] for r in prev_rows if r["platform"] == p)
        c_p_inq = sum(r["whatsapp_inquiries"] for r in p_rows)
        p_p_inq = sum(r["whatsapp_inquiries"] for r in prev_rows if r["platform"] == p)
        c_p_pv = sum(r["profile_visits"] for r in p_rows)
        platform_wow.append(
            {
                "platform": p,
                "account_name": acc_name,
                "account_id": acc_id,
                "last_scraped_at": last_scraped,
                "scrape_feedback": fb_msg,
                "curr_views": c_p_views,
                "prev_views": p_p_views,
                "views_wow": _calc_growth(c_p_views, p_p_views),
                "curr_inquiries": c_p_inq,
                "prev_inquiries": p_p_inq,
                "inquiries_wow": _calc_growth(c_p_inq, p_p_inq),
                "conv_rate": round((c_p_inq / c_p_pv) * 100, 2) if c_p_pv > 0 else 0.0,
            }
        )

    # 香水品类询盘贡献排行
    cat_stats: Dict[str, Dict[str, int]] = {}
    for r in curr_rows:
        cat = r.get("perfume_category") or "乌木沉香系列 (Oud & Agarwood)"
        if cat not in cat_stats:
            cat_stats[cat] = {"views": 0, "inquiries": 0, "posts": 0}
        cat_stats[cat]["views"] += r["views"]
        cat_stats[cat]["inquiries"] += r["whatsapp_inquiries"]
        cat_stats[cat]["posts"] += r["posts_count"]

    category_ranking = sorted(
        [{"category": k, **v} for k, v in cat_stats.items()],
        key=lambda x: x["inquiries"],
        reverse=True,
    )

    best_plat = max(platform_wow, key=lambda x: x["curr_inquiries"])["platform"] if platform_wow else "TikTok"
    best_cat = category_ranking[0]["category"] if category_ranking else "乌木沉香系列"

    v_sign = "+" if views_wow >= 0 else ""
    i_sign = "+" if inquiries_wow >= 0 else ""
    weekly_summary = (
        f"本周期（{start_str} 至 {target_end}）全平台累计曝光 {curr_views:,} 次（周度环比 {v_sign}{views_wow}%），"
        f"累计斩获 WhatsApp 精准询盘 {curr_inquiries} 条（周度环比 {i_sign}{inquiries_wow}%）。"
        f"其中【{best_plat}】为本周询盘贡献核心引擎，【{best_cat}】是最受海湾买家青睐的拿样品类。"
        f"周四至周五（中东主麻日周末）流量与留资出现明显波峰，建议下周继续在周三晚提前铺设高客单礼盒与 72h 留香实测内容。"
    )

    copyable_weekly = f"""🌸【中东香水外贸 · 社媒智能周报】🌸
📅 统计周期：{start_str} ~ {target_end}（对比上周：{prev_start_str} ~ {prev_end_str}）
━━━━━━━━━━━━━━━━━━━━━━
📈 一、7天全矩阵周度环比战报
• 周总播放/曝光：{curr_views:,} 次（上周 {prev_views:,}｜周环比 {v_sign}{views_wow}%）
• 周总社媒互动：{curr_interactions:,} 次（上周 {prev_interactions:,}｜周环比 {'+' if interactions_wow >= 0 else ''}{interactions_wow}%）
• 周主页点击量：{curr_pv:,} 次（上周 {prev_pv:,}｜周环比 {'+' if pv_wow >= 0 else ''}{pv_wow}%）
• 🔥 周核心询盘量（WhatsApp留资）：{curr_inquiries} 条（上周 {prev_inquiries} 条｜周环比 {i_sign}{inquiries_wow}%）

📱 二、各平台周环比明细
""" + "\n".join(
        [
            f"  • 【{p['platform']}】本周播放 {p['curr_views']:,} (环比 {'+' if p['views_wow']>=0 else ''}{p['views_wow']}%) | "
            f"本周WhatsApp询盘 {p['curr_inquiries']} 条 (上周 {p['prev_inquiries']} 条, 环比 {'+' if p['inquiries_wow']>=0 else ''}{p['inquiries_wow']}%)"
            for p in platform_wow
        ]
    ) + f"""

🏆 三、本周爆款香水垂类 TOP 榜
""" + "\n".join(
        [
            f"  {idx+1}. {c['category']} — 贡献询盘 {c['inquiries']} 条 / 曝光 {c['views']:,} 次"
            for idx, c in enumerate(category_ranking[:4])
        ]
    ) + f"""

💡 四、周度复盘与下周排期策略
{weekly_summary}
━━━━━━━━━━━━━━━━━━━━━━"""

    return {
        "start_date": start_str,
        "end_date": target_end,
        "prev_start_date": prev_start_str,
        "prev_end_date": prev_end_str,
        "kpis": {
            "curr_views": curr_views,
            "prev_views": prev_views,
            "views_wow": views_wow,
            "curr_inquiries": curr_inquiries,
            "prev_inquiries": prev_inquiries,
            "inquiries_wow": inquiries_wow,
            "curr_interactions": curr_interactions,
            "prev_interactions": prev_interactions,
            "interactions_wow": interactions_wow,
            "curr_profile_visits": curr_pv,
            "prev_profile_visits": prev_pv,
            "profile_visits_wow": pv_wow,
            "avg_conv_rate": round((curr_inquiries / curr_pv) * 100, 2) if curr_pv > 0 else 0.0,
            "best_platform": best_plat,
            "best_category": best_cat,
        },
        "daily_trend": daily_trend,
        "platform_wow": platform_wow,
        "category_ranking": category_ranking,
        "weekly_summary": weekly_summary,
        "copyable_weekly": copyable_weekly,
    }


# ==========================================
# 4. 【每月月报】接口（整月复盘与全平台增长曲线）
# ==========================================

@app.get("/api/reports/monthly")
async def api_monthly_report(
    month: Optional[str] = Query(
        default="rolling_30d",
        description="月份标识：'rolling_30d' (近30天整月视图) 或 'YYYY-MM' 自然月",
    )
):
    available_months = get_available_months()
    latest_date = get_latest_available_date()
    latest_dt = datetime.strptime(latest_date, "%Y-%m-%d")

    if not month or month == "rolling_30d":
        start_dt = latest_dt - timedelta(days=29)
        start_str = start_dt.strftime("%Y-%m-%d")
        end_str = latest_date
        period_label = f"近30天整月复盘 ({start_str} ~ {end_str})"
    else:
        start_str = f"{month}-01"
        end_str = f"{month}-31"
        period_label = f"{month} 自然月度复盘"

    rows = get_metrics_in_range(start_str, end_str)

    total_views = sum(r["views"] for r in rows)
    total_likes = sum(r["likes"] for r in rows)
    total_comments = sum(r["comments"] for r in rows)
    total_shares = sum(r["shares"] for r in rows)
    total_interactions = total_likes + total_comments + total_shares
    total_pv = sum(r["profile_visits"] for r in rows)
    total_inquiries = sum(r["whatsapp_inquiries"] for r in rows)
    total_posts = sum(r["posts_count"] for r in rows)

    # 按日期聚合全平台增长曲线
    dates_sorted = sorted(list({r["report_date"] for r in rows}))
    curve_map: Dict[str, Dict[str, Any]] = {
        d: {
            "date": d,
            "short_date": d[5:],
            "total_views": 0,
            "total_inquiries": 0,
            "TikTok_views": 0,
            "Instagram_views": 0,
            "Facebook_views": 0,
            "TikTok_inquiries": 0,
            "Instagram_inquiries": 0,
            "Facebook_inquiries": 0,
        }
        for d in dates_sorted
    }

    for r in rows:
        d = r["report_date"]
        p = r["platform"]
        curve_map[d]["total_views"] += r["views"]
        curve_map[d]["total_inquiries"] += r["whatsapp_inquiries"]
        curve_map[d][f"{p}_views"] = r["views"]
        curve_map[d][f"{p}_inquiries"] = r["whatsapp_inquiries"]

    daily_curve = [curve_map[d] for d in dates_sorted]

    # 对比上半月 vs 下半月增长率（衡量整月增长势能）
    mid_idx = max(1, len(daily_curve) // 2)
    first_half_views = sum(x["total_views"] for x in daily_curve[:mid_idx])
    second_half_views = sum(x["total_views"] for x in daily_curve[mid_idx:])
    first_half_inq = sum(x["total_inquiries"] for x in daily_curve[:mid_idx])
    second_half_inq = sum(x["total_inquiries"] for x in daily_curve[mid_idx:])

    views_momentum = _calc_growth(second_half_views, first_half_views)
    inquiries_momentum = _calc_growth(second_half_inq, first_half_inq)

    # 各平台月度矩阵汇总（带出对应的抓取账号名称、账号ID、最近抓取时间、本次抓取反馈）
    platform_matrix = []
    for p in SUPPORTED_PLATFORMS:
        p_rows = [r for r in rows if r["platform"] == p]
        latest_p = p_rows[-1] if p_rows else {}
        acc_info = get_account_info_for_platform(p)
        acc_name = latest_p.get("account_name") or acc_info["account_name"]
        acc_id = latest_p.get("account_id") or acc_info["account_id"]
        last_scraped = latest_p.get("updated_at") or get_beijing_now().strftime("%Y-%m-%d 16:00:00")
        fb_msg = latest_p.get("scrape_feedback") or f"✅ 账号 {acc_name} ({acc_id}) 抓取正常"

        p_views = sum(r["views"] for r in p_rows)
        p_inter = sum(r["likes"] + r["comments"] + r["shares"] for r in p_rows)
        p_pv = sum(r["profile_visits"] for r in p_rows)
        p_inq = sum(r["whatsapp_inquiries"] for r in p_rows)
        p_posts = sum(r["posts_count"] for r in p_rows)
        platform_matrix.append(
            {
                "platform": p,
                "account_name": acc_name,
                "account_id": acc_id,
                "last_scraped_at": last_scraped,
                "scrape_feedback": fb_msg,
                "views": p_views,
                "interactions": p_inter,
                "profile_visits": p_pv,
                "whatsapp_inquiries": p_inq,
                "posts_count": p_posts,
                "engagement_rate": round((p_inter / p_views) * 100, 2) if p_views > 0 else 0.0,
                "inquiry_conv_rate": round((p_inq / p_pv) * 100, 2) if p_pv > 0 else 0.0,
                "view_share": round((p_views / total_views) * 100, 1) if total_views > 0 else 0.0,
                "inquiry_share": round((p_inq / total_inquiries) * 100, 1) if total_inquiries > 0 else 0.0,
            }
        )

    # 品类分布
    cat_map: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        cat = r.get("perfume_category") or "乌木沉香系列 (Oud & Agarwood)"
        if cat not in cat_map:
            cat_map[cat] = {"name": cat, "views": 0, "inquiries": 0}
        cat_map[cat]["views"] += r["views"]
        cat_map[cat]["inquiries"] += r["whatsapp_inquiries"]

    category_distribution = sorted(cat_map.values(), key=lambda x: x["inquiries"], reverse=True)

    best_platform = (
        max(platform_matrix, key=lambda x: x["whatsapp_inquiries"])["platform"]
        if platform_matrix
        else "TikTok"
    )
    best_category = category_distribution[0]["name"] if category_distribution else "乌木沉香系列"

    monthly_review = (
        f"在【{period_label}】内，中东香水外贸社媒矩阵共发布作品 {total_posts} 条，累计获得全球及海湾六国曝光 {total_views:,} 次，"
        f"总互动 {total_interactions:,} 次，主页访问 {total_pv:,} 次，累计沉淀高意向 WhatsApp 批发询盘 {total_inquiries} 条"
        f"（综合主页留资转化率 {round((total_inquiries / total_pv) * 100, 2) if total_pv > 0 else 0.0}%）。\n"
        f"• 增长势能：下半程相比上半程曝光增长 {'+' if views_momentum >= 0 else ''}{views_momentum}%，"
        f"WhatsApp 询盘留资增长 {'+' if inquiries_momentum >= 0 else ''}{inquiries_momentum}%，账号权重已进入稳定放量期。\n"
        f"• 渠道结构：【{best_platform}】以 {max((p['inquiry_share'] for p in platform_matrix), default=0)}% 的询盘占比领跑全渠道；"
        f"TikTok 承担公域破圈拉新，Instagram Reels 与 Facebook 批发商社群承担高客单礼盒与 OEM 样品盒深度种草。\n"
        f"• 下月战略规划：重点围绕【{best_category}】与即将到来的中东礼赠旺季，扩充『阿语配音+工厂实景+迪拜双清包税DDP』三位一体内容模版，目标月度 WhatsApp 留资突破 {int(total_inquiries * 1.25)} 条。"
    )

    copyable_monthly = f"""🌸【中东香水外贸 · 社媒智能月报】🌸
📅 统计范围：{period_label}（共 {len(dates_sorted)} 个活跃统计日）
━━━━━━━━━━━━━━━━━━━━━━
📊 一、整月全平台核心汇总
• 月度总曝光量：{total_views:,} 次（下半程环比势能 {'+' if views_momentum >= 0 else ''}{views_momentum}%）
• 月度总互动量：{total_interactions:,} 次（综合互动率 {round((total_interactions / total_views) * 100, 2) if total_views > 0 else 0.0}%）
• 月度主页点击：{total_pv:,} 次
• 🔥 月度累计 WhatsApp 询盘留资：{total_inquiries} 条（下半程环比势能 {'+' if inquiries_momentum >= 0 else ''}{inquiries_momentum}%）
• 月度累计发帖：{total_posts} 条 ｜ 最佳获客渠道：{best_platform}

📱 二、全平台月度表现矩阵
""" + "\n".join(
        [
            f"  • 【{p['platform']}】曝光 {p['views']:,} ({p['view_share']}%) | 互动 {p['interactions']:,} | "
            f"主页点击 {p['profile_visits']:,} | 💬 WhatsApp询盘 {p['whatsapp_inquiries']} 条 (占比 {p['inquiry_share']}%, 转化率 {p['inquiry_conv_rate']}%)"
            for p in platform_matrix
        ]
    ) + f"""

🧴 三、中东香水热门垂类询盘贡献榜
""" + "\n".join(
        [
            f"  {idx+1}. {c['name']} — 累计询盘 {c['inquiries']} 条｜累计曝光 {c['views']:,} 次"
            for idx, c in enumerate(category_distribution)
        ]
    ) + f"""

🎯 四、整月深度复盘与下月增长策略
{monthly_review}
━━━━━━━━━━━━━━━━━━━━━━"""

    return {
        "month": month or "rolling_30d",
        "period_label": period_label,
        "available_months": ["rolling_30d"] + available_months,
        "active_days": len(dates_sorted),
        "kpis": {
            "total_views": total_views,
            "views_momentum": views_momentum,
            "total_interactions": total_interactions,
            "total_profile_visits": total_pv,
            "total_inquiries": total_inquiries,
            "inquiries_momentum": inquiries_momentum,
            "total_posts": total_posts,
            "avg_conv_rate": round((total_inquiries / total_pv) * 100, 2) if total_pv > 0 else 0.0,
            "best_platform": best_platform,
            "best_category": best_category,
        },
        "daily_curve": daily_curve,
        "platform_matrix": platform_matrix,
        "category_distribution": category_distribution,
        "monthly_review": monthly_review,
        "copyable_monthly": copyable_monthly,
    }


# ==========================================
# 5. 【数据录入 / 批量导入管理】接口
# ==========================================

@app.get("/api/metrics")
async def api_list_metrics(
    limit: int = Query(default=90, ge=1, le=500),
    platform: Optional[str] = Query(default="ALL"),
):
    rows = get_all_metrics(limit=limit, platform=platform)
    return {"items": rows, "total": len(rows)}


@app.post("/api/metrics")
async def api_create_or_update_metric(item: DailyMetricInput):
    if item.platform not in SUPPORTED_PLATFORMS:
        raise HTTPException(status_code=400, detail=f"平台必须为 {SUPPORTED_PLATFORMS} 之一")
    saved = upsert_metric(item.dict())
    log_task(
        trigger_type="manual_entry",
        status="success",
        details=(
            f"✍️ 手动录入/校准反馈｜日期 {saved['report_date']}｜"
            f"平台 {saved['platform']}｜账号 {saved['account_name']} ({saved['account_id']})｜"
            f"播放 {saved['views']:,}、WhatsApp询盘 {saved['whatsapp_inquiries']} 条"
        ),
        platform_feedback=[
            {
                "platform": saved["platform"],
                "account_id": saved["account_id"],
                "account_name": saved["account_name"],
                "scraped_at": saved["updated_at"],
                "status": "manual_entry",
                "mode_label": "✍️ 手动录入/校准",
                "views": saved["views"],
                "whatsapp_inquiries": saved["whatsapp_inquiries"],
                "duration_ms": 95,
                "feedback_msg": saved["scrape_feedback"],
            }
        ],
    )
    # 同步刷新该日期的 AI 诊断报告，确保切回日报即刻看到最新分析
    await generate_daily_ai_report(item.report_date, force_refresh=True)
    return {"status": "ok", "item": saved}


@app.delete("/api/metrics/{metric_id}")
async def api_delete_metric(metric_id: int):
    ok = delete_metric(metric_id)
    if not ok:
        raise HTTPException(status_code=404, detail="未找到该条记录")
    return {"status": "ok", "deleted_id": metric_id}


def _normalize_row_dict(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """兼容中英文表头的 CSV / Excel 行解析器"""
    cleaned = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}

    def pick(keys: List[str], default: Any = "") -> Any:
        for k in keys:
            if k in cleaned and cleaned[k] is not None and str(cleaned[k]).strip() != "":
                return cleaned[k]
        return default

    report_date = str(pick(["report_date", "date", "日期", "统计日期", "数据日期"])).strip()
    platform_raw = str(pick(["platform", "平台", "社媒平台", "渠道"])).strip()

    if not report_date or not platform_raw:
        return None

    # 规范化日期格式 (支持 YYYY/MM/DD 或 YYYY-MM-DD HH:MM:SS)
    report_date = report_date.split(" ")[0].replace("/", "-")
    try:
        dt = datetime.strptime(report_date, "%Y-%m-%d")
        report_date = dt.strftime("%Y-%m-%d")
    except ValueError:
        return None

    # 规范化平台名称
    p_low = platform_raw.lower()
    if "tiktok" in p_low or "抖音" in p_low or "tk" == p_low:
        platform = "TikTok"
    elif "insta" in p_low or "ig" == p_low or "ins" in p_low:
        platform = "Instagram"
    elif "face" in p_low or "fb" == p_low:
        platform = "Facebook"
    else:
        platform = "TikTok"

    def to_int(val: Any, default: int = 0) -> int:
        try:
            return int(float(str(val).replace(",", "").strip()))
        except Exception:
            return default

    default_acc = get_account_info_for_platform(platform)

    return {
        "report_date": report_date,
        "platform": platform,
        "account_id": str(pick(["account_id", "账号id", "账号handle", "handle"], default_acc["account_id"])).strip(),
        "account_name": str(pick(["account_name", "账号名称", "账号名字", "账号名"], default_acc["account_name"])).strip(),
        "views": to_int(pick(["views", "播放量", "曝光量", "播放/曝光量", "浏览量"]), 0),
        "likes": to_int(pick(["likes", "点赞数", "点赞量", "点赞"]), 0),
        "comments": to_int(pick(["comments", "评论数", "评论量", "评论"]), 0),
        "shares": to_int(pick(["shares", "分享数", "转发数", "分享"]), 0),
        "profile_visits": to_int(pick(["profile_visits", "主页访问", "主页点击", "主页访问数"]), 0),
        "whatsapp_inquiries": to_int(
            pick(["whatsapp_inquiries", "inquiries", "询盘量", "whatsapp私信留资数", "whatsapp留资", "私信留资", "留资数"]),
            0,
        ),
        "posts_count": to_int(pick(["posts_count", "发布作品数", "发帖数", "作品数"]), 1),
        "top_post_title": str(
            pick(["top_post_title", "主推作品", "爆款标题", "代表作标题", "备注"], "中东香水实拍引流")
        ).strip(),
        "perfume_category": str(
            pick(["perfume_category", "香水品类", "主打品类", "品类"], PERFUME_CATEGORIES[0])
        ).strip(),
        "source": "csv_import",
        "scrape_status": "csv_import",
    }


@app.post("/api/metrics/import")
async def api_import_metrics_file(file: UploadFile = File(...)):
    filename = (file.filename or "").lower()
    content = await file.read()
    parsed_rows: List[Dict[str, Any]] = []

    if filename.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            norm = _normalize_row_dict(r)
            if norm:
                parsed_rows.append(norm)
    elif filename.endswith(".xlsx"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
            sheet = wb.active
            rows_iter = list(sheet.iter_rows(values_only=True))
            if len(rows_iter) >= 2:
                headers = [str(h or "").strip() for h in rows_iter[0]]
                for row_vals in rows_iter[1:]:
                    raw_dict = dict(zip(headers, row_vals))
                    norm = _normalize_row_dict(raw_dict)
                    if norm:
                        parsed_rows.append(norm)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Excel 解析失败: {str(exc)}")
    else:
        raise HTTPException(status_code=400, detail="请上传 .csv 或 .xlsx 格式的文件")

    if not parsed_rows:
        raise HTTPException(status_code=400, detail="未在文件中识别到有效数据行，请检查表头格式（可先下载标准模板）")

    touched_dates = set()
    import_feedback_list = []
    for item in parsed_rows:
        saved = upsert_metric(item)
        touched_dates.add(item["report_date"])
        import_feedback_list.append(
            {
                "platform": saved["platform"],
                "account_id": saved["account_id"],
                "account_name": saved["account_name"],
                "scraped_at": saved["updated_at"],
                "status": "csv_import",
                "mode_label": "📂 表格批量导入",
                "views": saved["views"],
                "whatsapp_inquiries": saved["whatsapp_inquiries"],
                "duration_ms": 60,
                "feedback_msg": saved["scrape_feedback"],
            }
        )

    log_task(
        trigger_type="csv_import",
        status="success",
        details=f"📂 批量表格导入反馈：成功导入/更新 {len(parsed_rows)} 条账号数据（涉及日期：{', '.join(sorted(list(touched_dates)))}）",
        platform_feedback=import_feedback_list[:6],
    )

    # 为最近一个导入日期刷新 AI 报告
    latest_imported = max(touched_dates)
    await generate_daily_ai_report(latest_imported, force_refresh=True)

    return {
        "status": "ok",
        "imported_count": len(parsed_rows),
        "dates_affected": sorted(list(touched_dates)),
        "message": f"成功批量导入/更新 {len(parsed_rows)} 条社媒账号数据！",
    }


@app.get("/api/metrics/template")
async def api_download_import_template():
    """下载带示例数据的 CSV 批量导入模板（UTF-8-SIG 编码，Excel 直接打开不乱码）"""
    yesterday = (get_beijing_now() - timedelta(days=1)).strftime("%Y-%m-%d")
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(
        [
            "日期",
            "平台",
            "账号ID",
            "账号名称",
            "播放量",
            "点赞数",
            "评论数",
            "分享数",
            "主页访问",
            "WhatsApp私信留资数",
            "发布作品数",
            "香水品类",
            "主推作品",
        ]
    )
    writer.writerow(
        [
            yesterday,
            "TikTok",
            DEFAULT_ACCOUNTS["TikTok"]["account_id"],
            DEFAULT_ACCOUNTS["TikTok"]["account_name"],
            28600,
            1950,
            280,
            390,
            920,
            58,
            3,
            "72h长效浓香精 (Extrait de Parfum)",
            "Royal Oud 72h 迪拜街头留香实测",
        ]
    )
    writer.writerow(
        [
            yesterday,
            "Instagram",
            DEFAULT_ACCOUNTS["Instagram"]["account_id"],
            DEFAULT_ACCOUNTS["Instagram"]["account_name"],
            16200,
            1340,
            195,
            240,
            610,
            44,
            2,
            "迪拜皇家礼盒定制 (Luxury Gift Set)",
            "Luxury Velvet Gold Foil Perfume Gift Box Reels",
        ]
    )
    writer.writerow(
        [
            yesterday,
            "Facebook",
            DEFAULT_ACCOUNTS["Facebook"]["account_id"],
            DEFAULT_ACCOUNTS["Facebook"]["account_name"],
            9800,
            510,
            145,
            110,
            360,
            29,
            2,
            "OEM/ODM批发样品包 (B2B Sample Kit)",
            "GCC Perfume Wholesalers MOQ 50 Catalog",
        ]
    )

    encoded = output.getvalue().encode("utf-8")
    return StreamingResponse(
        io.BytesIO(encoded),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="perfume_social_template_{yesterday}.csv"'},
    )


# ==========================================
# 6. 各板块一键导出存档接口 (CSV / Markdown)
# ==========================================

@app.get("/api/export/archive")
async def api_export_archive(
    scope: str = Query(default="daily", description="daily / weekly / monthly / all_csv"),
    date: Optional[str] = Query(default=None),
    month: Optional[str] = Query(default="rolling_30d"),
):
    if scope == "daily":
        report = await api_daily_report(date=date, refresh_ai=False)
        content = report["ai_report"]["copyable_report"]
        return StreamingResponse(
            io.BytesIO(content.encode("utf-8")),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="daily_report_{report["report_date"]}.md"'},
        )
    elif scope == "weekly":
        report = await api_weekly_report(end_date=date)
        content = report["copyable_weekly"]
        return StreamingResponse(
            io.BytesIO(content.encode("utf-8")),
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="weekly_report_{report["start_date"]}_to_{report["end_date"]}.md"'
            },
        )
    elif scope == "monthly":
        report = await api_monthly_report(month=month)
        content = report["copyable_monthly"]
        safe_m = (month or "rolling_30d").replace("-", "_")
        return StreamingResponse(
            io.BytesIO(content.encode("utf-8")),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="monthly_report_{safe_m}.md"'},
        )
    else:
        # 导出全量历史原始数据 CSV 存档（包含抓取账号ID、账号名称、最近抓取时间与抓取反馈）
        rows = get_all_metrics(limit=1000, platform="ALL")
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow(
            [
                "ID",
                "日期",
                "平台",
                "抓取账号ID",
                "抓取账号名称",
                "播放/曝光量",
                "点赞数",
                "评论数",
                "分享数",
                "主页访问数",
                "WhatsApp私信留资数",
                "发布作品数",
                "主打香水品类",
                "代表作标题",
                "数据来源",
                "最近抓取/更新时间",
                "本次抓取情况反馈",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r["id"],
                    r["report_date"],
                    r["platform"],
                    r.get("account_id", ""),
                    r.get("account_name", ""),
                    r["views"],
                    r["likes"],
                    r["comments"],
                    r["shares"],
                    r["profile_visits"],
                    r["whatsapp_inquiries"],
                    r["posts_count"],
                    r["perfume_category"],
                    r["top_post_title"],
                    r["source"],
                    r["updated_at"],
                    r.get("scrape_feedback", ""),
                ]
            )
        now_tag = get_beijing_now().strftime("%Y%m%d")
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8")),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="perfume_metrics_archive_{now_tag}.csv"'
            },
        )
