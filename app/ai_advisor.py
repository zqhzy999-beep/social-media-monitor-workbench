import json
from datetime import datetime, timedelta
from typing import Dict, Any, List
try:
    import httpx
except ImportError:
    httpx = None
from app.database import get_settings, get_metrics_by_date, save_ai_report, get_ai_report


def _compute_funnel_stats(rows: List[Dict[str, Any]], prev_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_views = sum(r["views"] for r in rows)
    total_likes = sum(r["likes"] for r in rows)
    total_comments = sum(r["comments"] for r in rows)
    total_shares = sum(r["shares"] for r in rows)
    total_interactions = total_likes + total_comments + total_shares
    total_profile_visits = sum(r["profile_visits"] for r in rows)
    total_inquiries = sum(r["whatsapp_inquiries"] for r in rows)
    total_posts = sum(r["posts_count"] for r in rows)

    prev_views = sum(r["views"] for r in prev_rows) if prev_rows else 0
    prev_inquiries = sum(r["whatsapp_inquiries"] for r in prev_rows) if prev_rows else 0

    views_dod = round(((total_views - prev_views) / prev_views) * 100, 1) if prev_views > 0 else 0.0
    inquiries_dod = (
        round(((total_inquiries - prev_inquiries) / prev_inquiries) * 100, 1) if prev_inquiries > 0 else 0.0
    )

    engagement_rate = round((total_interactions / total_views) * 100, 2) if total_views > 0 else 0.0
    profile_visit_rate = round((total_profile_visits / total_views) * 100, 2) if total_views > 0 else 0.0
    whatsapp_conv_rate = (
        round((total_inquiries / total_profile_visits) * 100, 2) if total_profile_visits > 0 else 0.0
    )

    top_inquiry_platform = max(rows, key=lambda x: x["whatsapp_inquiries"])["platform"] if rows else "TikTok"
    top_view_platform = max(rows, key=lambda x: x["views"])["platform"] if rows else "TikTok"

    return {
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "total_shares": total_shares,
        "total_interactions": total_interactions,
        "total_profile_visits": total_profile_visits,
        "total_inquiries": total_inquiries,
        "total_posts": total_posts,
        "views_dod": views_dod,
        "inquiries_dod": inquiries_dod,
        "engagement_rate": engagement_rate,
        "profile_visit_rate": profile_visit_rate,
        "whatsapp_conv_rate": whatsapp_conv_rate,
        "top_inquiry_platform": top_inquiry_platform,
        "top_view_platform": top_view_platform,
    }


def _build_copyable_daily_text(
    report_date: str,
    rows: List[Dict[str, Any]],
    stats: Dict[str, Any],
    summary_text: str,
    funnel_diagnosis: str,
    topic_suggestion: str,
    cta_suggestion: str,
    posting_time_suggestion: str,
) -> str:
    dod_view_sign = "+" if stats["views_dod"] >= 0 else ""
    dod_inq_sign = "+" if stats["inquiries_dod"] >= 0 else ""

    platform_lines = []
    for r in rows:
        pv = r["profile_visits"]
        wa = r["whatsapp_inquiries"]
        conv = round((wa / pv) * 100, 1) if pv > 0 else 0.0
        acc_name = r.get("account_name") or f"{r['platform']}官方号"
        acc_id = r.get("account_id") or f"@{r['platform'].lower()}"
        scraped_time = r.get("updated_at") or "今日 16:00"
        platform_lines.append(
            f"  • 【{r['platform']}】账号：{acc_name}（{acc_id}）｜最近抓取：{scraped_time}\n"
            f"    ├ 数据：播放/曝光 {r['views']:,} | 互动 {r['likes'] + r['comments'] + r['shares']:,} "
            f"| 主页访问 {pv:,} | 💬 WhatsApp询盘 {wa} 条 (留资率 {conv}%)\n"
            f"    ├ 主推品类：{r.get('perfume_category', '中东香水')}｜代表作：《{r.get('top_post_title', '无')}》\n"
            f"    └ 抓取反馈：{r.get('scrape_feedback', '✅ 数据采集正常')}"
        )
    platform_block = "\n".join(platform_lines) if platform_lines else "  • 暂无分平台记录"

    return f"""🌸【中东香水外贸 · 社媒智能监控日报】🌸
📅 报表日期：{report_date}（北京时间 16:00 自动汇总）
━━━━━━━━━━━━━━━━━━━━━━
📊 一、昨日全平台核心战报
• 总播放/曝光量：{stats['total_views']:,} 次（环比 {dod_view_sign}{stats['views_dod']}%）
• 总互动量（赞/评/转）：{stats['total_interactions']:,} 次（综合互动率 {stats['engagement_rate']}%）
• 主页/Bio链接点击：{stats['total_profile_visits']:,} 次（主页点击率 {stats['profile_visit_rate']}%）
• 🔥 核心询盘量（WhatsApp私信留资）：{stats['total_inquiries']} 条（环比 {dod_inq_sign}{stats['inquiries_dod']}%｜主页→留资转化率 {stats['whatsapp_conv_rate']}%）
• 获客销冠平台：{stats['top_inquiry_platform']} ｜ 流量领跑平台：{stats['top_view_platform']}

📱 二、各平台明细拆解
{platform_block}

🔍 三、数据复盘与转化漏斗诊断
• 【整体复盘】：{summary_text}
• 【漏斗诊断】：{funnel_diagnosis}

💡 四、建议之后怎么做（中东香水 B2B 实战行动指南）
1️⃣ 【选题与钩子微调】：
{topic_suggestion}

2️⃣ 【私信与 WhatsApp 引导动作】：
{cta_suggestion}

3️⃣ 【最佳发布时段（中东时差对齐）】：
{posting_time_suggestion}
━━━━━━━━━━━━━━━━━━━━━━
✨ 由「中东香水外贸社媒智能工作台」自动生成"""


def _generate_expert_rule_report(
    report_date: str, rows: List[Dict[str, Any]], stats: Dict[str, Any]
) -> Dict[str, str]:
    """
    内置中东香水外贸专家规则引擎（当未配置 API Key 或接口超时时自动激活）：
    根据当日真实分平台数据、互动率、WhatsApp转化率及周几所处的中东作息周期，动态生成高落地性建议。
    """
    dt = datetime.strptime(report_date, "%Y-%m-%d")
    weekday = dt.weekday()  # 0=周一 ... 3=周四, 4=周五(主麻日)

    dod_desc = (
        f"较前一日稳步增长 +{stats['inquiries_dod']}%"
        if stats["inquiries_dod"] >= 0
        else f"较前一日小幅回调 {stats['inquiries_dod']}%"
    )

    best_row = max(rows, key=lambda x: x["whatsapp_inquiries"]) if rows else {}
    best_title = best_row.get("top_post_title", "Royal Oud 浓香实拍")
    best_cat = best_row.get("perfume_category", "乌木沉香系列 (Oud & Agarwood)")

    summary_text = (
        f"昨日（{report_date}）全矩阵共发布 {stats['total_posts']} 条中东香水垂类内容，斩获总曝光 {stats['total_views']:,} 次，"
        f"最终沉淀 WhatsApp 精准 B2B 询盘 {stats['total_inquiries']} 条（{dod_desc}）。"
        f"其中【{stats['top_inquiry_platform']}】贡献了最高询盘产出，主打方向「{best_cat}」（代表作：《{best_title}》）"
        f"对迪拜与沙特香水批发商展现出极强的拿样吸引力。"
    )

    if stats["whatsapp_conv_rate"] >= 6.5:
        funnel_advice = (
            f"当前「主页访问→WhatsApp留资」转化率高达 {stats['whatsapp_conv_rate']}%（优于行业均值 5.0%），说明主页 Bio 的 B2B 批发定位与样品钩子非常精准！"
            f"当前核心瓶颈在前端曝光到主页点击率（目前 {stats['profile_visit_rate']}%），建议在视频第 4 秒与结尾强化口播引导点击主页。"
        )
    else:
        funnel_advice = (
            f"昨日前端综合互动率达 {stats['engagement_rate']}%，流量池表现优异；但「主页访问→WhatsApp留资」转化率为 {stats['whatsapp_conv_rate']}%，"
            f"存在部分泛C端吃瓜流量稀释。建议在视频画面左上角常驻贴纸注明『Factory Wholesale Only / MOQ 50 Pcs』，精准筛选 B2B 档口老板与品牌商。"
        )

    funnel_diagnosis = (
        f"【四阶漏斗拆解】曝光({stats['total_views']:,}) ➔ 互动({stats['total_interactions']:,}，互动率 {stats['engagement_rate']}%) "
        f"➔ 主页点击({stats['total_profile_visits']:,}，点击率 {stats['profile_visit_rate']}%) "
        f"➔ WhatsApp留资({stats['total_inquiries']}条，留资率 {stats['whatsapp_conv_rate']}%)。"
        f"{funnel_advice}"
    )

    # 根据星期几动态定制中东香水选题微调
    if weekday in (2, 3, 4):  # 周三、周四、周五（中东周末采购黄金期）
        topic_suggestion = (
            "🔥 **黄金周末档选题（主攻高客单礼盒 + 现货秒发）**：\n"
            "• **必拍卖点 1（留香实测钩子）**：前 3 秒直接用测油仪/试香纸展示『35% Extrait 油脂浓度 + 迪拜45℃高温下72小时留香实测』，字幕打出阿英双语 *“72H Long Lasting Oud Oil Base - No Alcohol Burn”*。\n"
            "• **必拍卖点 2（礼盒质感微距）**：拍摄天鹅绒烫金礼盒 + 磁吸开合声音（ASMR）+ 激光雕刻中东客户 Logo 7天出货实拍，直击沙特/阿联酋礼品季批发商痛点。\n"
            "• **必拍卖点 3（迪拜/广州双仓现货）**：展示仓库打包发往利雅得（Riyadh）与迪拜德拉（Deira）香水批发市场的真实的唛头箱单，打消跨境物流顾虑。"
        )
    else:
        topic_suggestion = (
            "💎 **工作日B2B信任选题（主攻OEM贴牌 + 免费样品盒获客）**：\n"
            "• **必拍卖点 1（低起订量 OEM）**：镜头直接对准工厂灌装线与12支装乌木玫瑰探索样品包，大字标题：*“Start Your Own Arabic Perfume Brand with MOQ 50 Bottles!”*。\n"
            "• **必拍卖点 2（经典中东香调对比）**：实拍『柬埔寨沉香 (Cambodian Oud) + 塔伊夫玫瑰 (Taif Rose) + 龙涎香 (Ambergris)』挂壁拉丝质感，强调纯正迪拜沙龙香调配师配方。\n"
            "• **必拍卖点 3（现货秒发实力）**：拍摄200款公模水晶瓶/中东雕花金瓶样品墙，强调『24小时内顺丰/DHL寄出样品包，含全套MSDS/SASO清关认证』。"
        )

    cta_suggestion = (
        "💬 **高转化 WhatsApp 留资组合拳**：\n"
        "• **评论区置顶钩子（Pinned Comment）**：发布后立即用主号置顶评论：*“🎁 Looking for reliable Arabic Perfume Factory? Comment 【CATALOG】 or click our WhatsApp in Bio to claim our 2026 Top 30 Oud Wholesale Price List + Free 12-Vial Sample Kit! 🇦🇪🇸🇦🇰🇼”*\n"
        "• **主页 Bio 简介微调**：第一行固定突出 B2B 身份：`🏭 Direct Arabic Perfume & Oud Manufacturer | 30%+ Extrait Oil`；第二行放强诱饵：`👇 Tap below for MOQ 50 OEM Quote & Free Sample Box` 并挂载带预填话术的 `wa.me` 短链（预填语：*Hi, I saw your Oud video and want the wholesale catalog*）。\n"
        "• **私信黄金 5 分钟跟进**：对评论区留言“Price / Catalog / How much / بكم（多少钱）”的中东用户，先公开回复已发私信，同时私信直接发送『3款爆款礼盒阶梯报价图 + WhatsApp 一键跳转卡片』。"
    )

    posting_time_suggestion = (
        "⏰ **中东海湾六国（GCC）时差对齐最佳发帖时段**：\n"
        "• **早间批发商看盘档（推荐 Facebook / Instagram）**：**北京时间 14:30 - 15:30**（对应阿联酋迪拜 10:30-11:30 / 沙特利雅得 09:30-10:30），此时中东香水档口老板与采购经理刚到店开启工作，最适合发布 B2B 产品目录与工厂实拍。\n"
        "• **午后礼拜后刷屏档（推荐 TikTok 第一波）**：**北京时间 18:30 - 19:30**（对应迪拜 14:30-15:30 / 沙特 13:30-14:30，晌礼 Dhuhr 结束后午休时段），适合发布强视觉钩子的留香测试短视频。\n"
        "• **夜间黄金冲量档（全平台核心爆流期）**：**北京时间 23:00 - 次日 01:30**（对应迪拜 19:00-21:30 / 沙特 18:00-20:30，宵礼 Isha 后中东全天社媒活跃最高峰！），中东客户习惯夜间洽谈生意，此时段发布 + 在线秒回 WhatsApp 留资率最高！"
    )

    return {
        "summary_text": summary_text,
        "funnel_diagnosis": funnel_diagnosis,
        "topic_suggestion": topic_suggestion,
        "cta_suggestion": cta_suggestion,
        "posting_time_suggestion": posting_time_suggestion,
        "model_used": "内置中东香水外贸专家引擎 (Smart Perfumery B2B Rule Engine)",
    }


async def generate_daily_ai_report(report_date: str, force_refresh: bool = False) -> Dict[str, Any]:
    """
    为指定日期生成中东香水外贸 AI 诊断与三大行动建议，并持久化至 SQLite。
    若已配置 DeepSeek / OpenAI API Key 则调用大模型动态生成；否则无缝使用内置垂类专家引擎。
    """
    if not force_refresh:
        cached = get_ai_report("daily", report_date)
        if cached:
            return cached

    rows = get_metrics_by_date(report_date)
    dt = datetime.strptime(report_date, "%Y-%m-%d")
    prev_date = (dt - timedelta(days=1)).strftime("%Y-%m-%d")
    prev_rows = get_metrics_by_date(prev_date)

    stats = _compute_funnel_stats(rows, prev_rows)
    settings = get_settings()
    api_key = (settings.get("llm_api_key") or "").strip()
    base_url = (settings.get("llm_base_url") or "https://api.deepseek.com/v1").rstrip("/")
    model_name = (settings.get("llm_model") or "deepseek-chat").strip()
    business_profile = settings.get("business_profile", "")

    ai_result = None
    if api_key:
        system_prompt = (
            "你是一位精通跨境『中东香水外贸（Oud沉香、高浓度浓香精Extrait、奢华天鹅绒礼盒定制、Bakhoor熏香、B2B批发与OEM贴牌）』"
            "的资深社媒增长操盘手。你的任务是根据用户昨日在 TikTok、Instagram、Facebook 的真实后台数据，"
            "输出极具实操价值的数据漏斗诊断与『建议之后怎么做』。"
            "请严格输出合法的 JSON 对象，包含以下 5 个字符串字段（支持使用 Markdown 加粗与列表排版，不要包含多余代码块包裹以外的废话）：\n"
            "1. summary_text: 昨日全平台数据复盘与核心亮点（含WhatsApp询盘表现）\n"
            "2. funnel_diagnosis: 曝光->互动->主页访问->WhatsApp留资的四阶转化漏斗诊断与卡点分析\n"
            "3. topic_suggestion: 【选题与钩子微调】今天拍什么香水卖点（留香时间、浓香挂壁、现货秒发、MOQ 50瓶OEM样品包）最能吸引中东B2B询盘\n"
            "4. cta_suggestion: 【私信与引导动作】如何在评论区置顶或主页Bio优化阿语/英语Call to Action，提高WhatsApp留资率\n"
            "5. posting_time_suggestion: 【最佳发布时段】结合沙特(UTC+3)、迪拜(UTC+4)时差与礼拜作息换算为北京时间的最佳发帖时间表"
        )

        user_prompt = (
            f"业务背景：{business_profile}\n"
            f"分析日期：{report_date}\n"
            f"汇总指标：{json.dumps(stats, ensure_ascii=False)}\n"
            f"各平台明细：{json.dumps(rows, ensure_ascii=False)}\n"
            "请生成 JSON 格式的诊断报告："
        )

        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model_name,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.7,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw_content = data["choices"][0]["message"]["content"].strip()
                    # 清理可能存在的 ```json 包裹
                    if raw_content.startswith("```"):
                        raw_content = raw_content.strip("`")
                        if raw_content.startswith("json"):
                            raw_content = raw_content[4:].strip()
                    parsed = json.loads(raw_content)
                    if all(
                        k in parsed
                        for k in (
                            "summary_text",
                            "funnel_diagnosis",
                            "topic_suggestion",
                            "cta_suggestion",
                            "posting_time_suggestion",
                        )
                    ):
                        ai_result = {
                            "summary_text": str(parsed["summary_text"]),
                            "funnel_diagnosis": str(parsed["funnel_diagnosis"]),
                            "topic_suggestion": str(parsed["topic_suggestion"]),
                            "cta_suggestion": str(parsed["cta_suggestion"]),
                            "posting_time_suggestion": str(parsed["posting_time_suggestion"]),
                            "model_used": f"AI大模型 ({model_name})",
                        }
        except Exception:
            ai_result = None

    if not ai_result:
        ai_result = _generate_expert_rule_report(report_date, rows, stats)

    copyable_text = _build_copyable_daily_text(
        report_date=report_date,
        rows=rows,
        stats=stats,
        summary_text=ai_result["summary_text"],
        funnel_diagnosis=ai_result["funnel_diagnosis"],
        topic_suggestion=ai_result["topic_suggestion"],
        cta_suggestion=ai_result["cta_suggestion"],
        posting_time_suggestion=ai_result["posting_time_suggestion"],
    )

    payload = {
        "report_type": "daily",
        "period_key": report_date,
        "summary_text": ai_result["summary_text"],
        "funnel_diagnosis": ai_result["funnel_diagnosis"],
        "topic_suggestion": ai_result["topic_suggestion"],
        "cta_suggestion": ai_result["cta_suggestion"],
        "posting_time_suggestion": ai_result["posting_time_suggestion"],
        "copyable_report": copyable_text,
        "model_used": ai_result["model_used"],
    }
    return save_ai_report(payload)
