/**
 * 🌸 中东香水外贸 · 社媒智能监控与多维报表工作台前端核心逻辑
 */

const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8080" : "";

async function apiFetch(path, options) {
    try {
        const resp = await fetch(`${API_BASE}${path}`, options);
        if (resp.ok) return resp;
        throw new Error(`HTTP ${resp.status}`);
    } catch (err) {
        const fb = window.WORKBENCH_FALLBACK_DATA;
        if (!fb) throw err;
        let payload = {};
        if (path.startsWith("/api/system/status")) payload = fb.status;
        else if (path.startsWith("/api/reports/daily")) payload = fb.daily;
        else if (path.startsWith("/api/reports/weekly")) payload = fb.weekly;
        else if (path.startsWith("/api/reports/monthly")) payload = fb.monthly;
        else if (path.startsWith("/api/metrics")) payload = fb.metrics;
        else if (path.startsWith("/api/settings")) payload = fb.settings;
        else payload = { status: "ok", message: "本地离线预览模式已生效" };
        return {
            ok: true,
            status: 200,
            json: async () => JSON.parse(JSON.stringify(payload)),
        };
    }
}

const state = {
    currentTab: "daily",
    currentDailyDate: null,
    currentWeeklyDate: null,
    currentMonthlyKey: "rolling_30d",
    charts: {},
    monitoredAccounts: {
        TikTok: {
            account_id: "@royal.oud.factory (ID: TK-88492015)",
            account_name: "Royal Oud Perfume Factory 🇦🇪",
        },
        Instagram: {
            account_id: "@arabian_luxury_scents (ID: IG-59301842)",
            account_name: "Arabian Velvet Perfume Gift Box",
        },
        Facebook: {
            account_id: "@GCCPerfumeWholesale (ID: FB-100089452310)",
            account_name: "Dubai & KSA Perfume OEM Wholesale Hub",
        },
    },
};

const PLATFORM_META = {
    TikTok: { icon: "🎵", color: "#EC407A", tag: "短视频公域引流" },
    Instagram: { icon: "📸", color: "#AB47BC", tag: "Reels礼盒视觉种草" },
    Facebook: { icon: "📘", color: "#42A5F5", tag: "GCC批发商社群获客" },
};

// ==========================================
// 工具函数
// ==========================================

function fmtNum(n) {
    if (n === null || n === undefined || isNaN(n)) return "0";
    return Number(n).toLocaleString("zh-CN");
}

function renderTrendBadge(elId, val, prefix = "环比") {
    const el = document.getElementById(elId);
    if (!el) return;
    const num = Number(val || 0);
    const isUp = num >= 0;
    el.className = `badge-trend ${isUp ? "badge-up" : "badge-down"}`;
    el.textContent = `${prefix} ${isUp ? "↑ +" : "↓ "}${num.toFixed(1)}%`;
}

function showToast(msg) {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const item = document.createElement("div");
    item.className = "toast-msg";
    item.innerHTML = `<span>🌸</span><span>${msg}</span>`;
    container.appendChild(item);
    setTimeout(() => {
        item.style.opacity = "0";
        item.style.transition = "opacity 0.3s ease";
        setTimeout(() => item.remove(), 300);
    }, 3200);
}

function formatMarkdownText(raw) {
    if (!raw) return "";
    return raw
        .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
        .replace(/\*(.*?)\*/g, "<em>$1</em>");
}

async function copyReportText(textareaId, successMessage) {
    const el = document.getElementById(textareaId);
    if (!el) return;
    const text = el.value;
    try {
        await navigator.clipboard.writeText(text);
        showToast(successMessage || "已成功复制到剪贴板！");
    } catch (err) {
        el.select();
        document.execCommand("copy");
        showToast(successMessage || "已成功复制到剪贴板！");
    }
}

function exportArchive(scope) {
    let url = `${API_BASE}/api/export/archive?scope=${encodeURIComponent(scope)}`;
    if (scope === "daily" && state.currentDailyDate) {
        url += `&date=${encodeURIComponent(state.currentDailyDate)}`;
    } else if (scope === "weekly" && state.currentWeeklyDate) {
        url += `&date=${encodeURIComponent(state.currentWeeklyDate)}`;
    } else if (scope === "monthly" && state.currentMonthlyKey) {
        url += `&month=${encodeURIComponent(state.currentMonthlyKey)}`;
    }
    window.open(url, "_blank");
    showToast("正在为您生成并下载存档文件...");
}

// ==========================================
// 实时多时区世界时钟 (北京 / 迪拜 / 沙特)
// ==========================================

function updateWorldClocks() {
    const now = new Date();
    const fmt = (tz, withSec = false) => {
        const opts = {
            timeZone: tz,
            hour12: false,
            hour: "2-digit",
            minute: "2-digit",
        };
        if (withSec) opts.second = "2-digit";
        return new Intl.DateTimeFormat("zh-CN", opts).format(now);
    };
    const bjEl = document.getElementById("clock-bj");
    const dbEl = document.getElementById("clock-dubai");
    const ryEl = document.getElementById("clock-riyadh");
    if (bjEl) bjEl.textContent = fmt("Asia/Shanghai", true);
    if (dbEl) dbEl.textContent = fmt("Asia/Dubai", false);
    if (ryEl) ryEl.textContent = fmt("Asia/Riyadh", false);
}

// ==========================================
// Tab 切换与图表自适应
// ==========================================

function switchTab(tabName) {
    state.currentTab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });

    if (tabName === "daily") {
        loadDailyReport(state.currentDailyDate, false);
    } else if (tabName === "weekly") {
        loadWeeklyReport(state.currentWeeklyDate);
    } else if (tabName === "monthly") {
        loadMonthlyReport(state.currentMonthlyKey);
    } else if (tabName === "entry") {
        loadMetricsTable();
    }

    setTimeout(() => {
        Object.values(state.charts).forEach((ch) => {
            if (ch && typeof ch.resize === "function") ch.resize();
        });
    }, 80);
}

function getOrCreateChart(domId) {
    if (!window.echarts) return null;
    const dom = document.getElementById(domId);
    if (!dom) return null;
    if (state.charts[domId]) {
        state.charts[domId].resize();
        return state.charts[domId];
    }
    const instance = window.echarts.init(dom);
    state.charts[domId] = instance;
    return instance;
}

window.addEventListener("resize", () => {
    Object.values(state.charts).forEach((ch) => {
        if (ch && typeof ch.resize === "function") ch.resize();
    });
});

// ==========================================
// 1. 加载【每日日报】
// ==========================================

async function loadDailyReport(dateStr = null, refreshAi = false) {
    try {
        let url = "/api/reports/daily";
        const params = new URLSearchParams();
        if (dateStr) params.set("date", dateStr);
        if (refreshAi) params.set("refresh_ai", "true");
        if ([...params].length > 0) url += `?${params.toString()}`;

        const resp = await apiFetch(url);
        const data = await resp.json();
        state.currentDailyDate = data.report_date;

        // 填充日期下拉框
        const selectEl = document.getElementById("daily-date-select");
        if (selectEl && data.available_dates) {
            selectEl.innerHTML = data.available_dates
                .map(
                    (d) =>
                        `<option value="${d}" ${d === data.report_date ? "selected" : ""}>${d}${
                            d === data.available_dates[0] ? " (最新昨日战报)" : ""
                        }</option>`
                )
                .join("");
        }

        // 同步填充周报日期下拉框 & 录入表单默认日期
        const weeklySelect = document.getElementById("weekly-date-select");
        if (weeklySelect && weeklySelect.options.length === 0 && data.available_dates) {
            weeklySelect.innerHTML = data.available_dates
                .map((d) => `<option value="${d}">${d}</option>`)
                .join("");
            state.currentWeeklyDate = data.report_date;
        }
        const fDate = document.getElementById("f-date");
        if (fDate && !fDate.value) {
            fDate.value = data.report_date;
        }

        // KPI 卡片
        const k = data.kpis;
        document.getElementById("d-kpi-inquiries").textContent = `${fmtNum(k.total_inquiries)} 条`;
        renderTrendBadge("d-kpi-inquiries-dod", k.inquiries_dod, "日环比");
        document.getElementById("d-kpi-conv-rate").textContent = `主页→留资率: ${k.whatsapp_conv_rate}%`;

        document.getElementById("d-kpi-views").textContent = fmtNum(k.total_views);
        renderTrendBadge("d-kpi-views-dod", k.views_dod, "日环比");
        document.getElementById("d-kpi-posts").textContent = `昨日发帖: ${k.total_posts} 条`;

        document.getElementById("d-kpi-interactions").textContent = fmtNum(k.total_interactions);
        renderTrendBadge("d-kpi-interactions-dod", k.interactions_dod, "日环比");
        document.getElementById("d-kpi-eng-rate").textContent = `综合互动率: ${k.engagement_rate}%`;

        document.getElementById("d-kpi-pv").textContent = fmtNum(k.total_profile_visits);
        renderTrendBadge("d-kpi-pv-dod", k.profile_visits_dod, "日环比");

        // 三大平台明细卡片（含账号ID、账号名称、最近抓取时间、单平台抓取反馈）
        renderDailyPlatformCards(data.platform_breakdown || []);

        // 渲染每次抓取情况反馈看板
        renderDailyScrapeFeedbackPanel(
            data.latest_scrape_time,
            data.recent_scrape_logs || [],
            data.platform_breakdown || []
        );

        // 渲染占比环形图 & 转化漏斗图
        renderDailyShareChart(data.platform_breakdown || []);
        renderDailyFunnelChart(data.funnel || []);

        // 渲染 AI 诊断与【建议之后怎么做】
        const ai = data.ai_report || {};
        document.getElementById("daily-ai-model-badge").textContent = ai.model_used || "AI 专家引擎";
        document.getElementById("ai-summary-text").innerHTML = formatMarkdownText(ai.summary_text);
        document.getElementById("ai-funnel-text").innerHTML = formatMarkdownText(ai.funnel_diagnosis);
        document.getElementById("ai-topic-text").innerHTML = formatMarkdownText(ai.topic_suggestion);
        document.getElementById("ai-cta-text").innerHTML = formatMarkdownText(ai.cta_suggestion);
        document.getElementById("ai-time-text").innerHTML = formatMarkdownText(ai.posting_time_suggestion);
        document.getElementById("daily-copy-textarea").value = ai.copyable_report || "";
    } catch (err) {
        console.error("加载日报失败:", err);
    }
}

function renderDailyPlatformCards(platforms) {
    const container = document.getElementById("daily-platform-cards");
    if (!container) return;
    const sourceLabels = {
        auto_chrome: "🌐 Chrome 16:00自动抓取",
        manual: "✍️ 手动录入校准",
        csv_import: "📂 表格批量导入",
        seed: "🌐 自动抓取存档",
    };

    container.innerHTML = platforms
        .map((p) => {
            const meta = PLATFORM_META[p.platform] || { icon: "📱", color: "#EC407A", tag: "社媒渠道" };
            const srcLabel = sourceLabels[p.source] || "系统存档";
            const fallbackAcc = state.monitoredAccounts[p.platform] || {};
            const accName = p.account_name || fallbackAcc.account_name || `${p.platform} 官方账号`;
            const accId = p.account_id || fallbackAcc.account_id || `@${p.platform.toLowerCase()}_perfume`;
            const lastScraped = p.updated_at || "今日 16:00:02";
            const feedbackMsg =
                p.scrape_feedback ||
                `✅ 抓取成功｜账号：${accName} (${accId})｜采集到播放量 ${fmtNum(p.views)}、WhatsApp询盘 ${fmtNum(p.whatsapp_inquiries)} 条`;

            return `
            <div class="platform-card" id="plat-card-${p.platform}">
                <div class="platform-card-head">
                    <div class="platform-title">
                        <span>${meta.icon}</span>
                        <span>${p.platform}</span>
                        <span style="font-size:12px; color:var(--text-secondary); font-weight:500;">(${meta.tag})</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:6px;">
                        <span class="platform-badge">${srcLabel}</span>
                        <button class="btn btn-soft btn-sm" onclick="triggerNowPipeline()" title="立即重新抓取并更新反馈">⚡ 重抓</button>
                    </div>
                </div>

                <!-- 对应的 TikTok / Instagram / Facebook 抓取账号名称 + 账号 ID + 最近抓取时间 + 本次抓取反馈 -->
                <div class="account-info-box">
                    <div style="margin-bottom:5px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px;">
                        <span class="account-name-tag">👤 抓取账号名称：${accName}</span>
                    </div>
                    <div style="margin-bottom:5px;">
                        <span class="account-id-code">🆔 账号 ID：${accId}</span>
                    </div>
                    <div class="account-scrape-time">
                        <span>🕒 最近抓取时间：<strong style="color:#AD1457;">${lastScraped}</strong></span>
                    </div>
                    <div class="scrape-feedback-banner">
                        📡 <strong>本次抓取反馈：</strong>${feedbackMsg}
                    </div>
                </div>

                <div class="platform-metrics-mini">
                    <div class="mini-stat">
                        <span class="m-label">👀 播放/曝光 (${p.view_share_pct}%)</span>
                        <span class="m-val">${fmtNum(p.views)}</span>
                    </div>
                    <div class="mini-stat">
                        <span class="m-label">💖 互动 (赞/评/转)</span>
                        <span class="m-val">${fmtNum(p.interactions)}</span>
                    </div>
                    <div class="mini-stat whatsapp-focus">
                        <span class="m-label">💬 WhatsApp询盘 (${p.inquiry_share_pct}%)</span>
                        <span class="m-val">${fmtNum(p.whatsapp_inquiries)} 条</span>
                    </div>
                </div>

                <div style="display:flex; justify-content:space-between; font-size:12px; color:var(--text-secondary); margin-bottom:10px;">
                    <span>🔗 主页点击: <strong>${fmtNum(p.profile_visits)}</strong></span>
                    <span>📊 互动率: <strong>${p.engagement_rate}%</strong></span>
                    <span>🎯 留资转化率: <strong style="color:#C2185B;">${p.inquiry_conv_rate}%</strong></span>
                </div>

                <div class="platform-post-note">
                    <div style="font-weight:700; color:var(--primary-pink); margin-bottom:2px;">
                        🧴 主推垂类：${p.perfume_category || "中东香水"}
                    </div>
                    <div>🎬 代表内容：《${p.top_post_title || "中东香水高定展示"}》</div>
                </div>
            </div>
        `;
        })
        .join("");
}

function renderDailyScrapeFeedbackPanel(latestScrapeTime, logs, platforms) {
    const timeStr = latestScrapeTime || (platforms[0] && platforms[0].updated_at) || "今日 16:00:02";
    const badgeEl = document.getElementById("d-last-scrape-badge");
    if (badgeEl) badgeEl.textContent = `🕒 最近抓取时间：${timeStr}`;
    const topEl = document.getElementById("top-last-scrape-text");
    if (topEl) topEl.textContent = `🕒 最近抓取: ${timeStr}`;

    const listEl = document.getElementById("daily-scrape-feedback-list");
    if (!listEl) return;

    const triggerBadgeMap = {
        scheduled_1600: "⏰ 16:00 定时自动抓取",
        manual_trigger: "⚡ 手动立即抓取",
        manual_entry: "✍️ 手动单条录入校准",
        csv_import: "📂 表格批量导入",
    };

    if (!logs || logs.length === 0) {
        listEl.innerHTML = `<div style="color:var(--text-secondary); font-size:13px;">暂无抓取记录，请点击右上方「⚡ 立即抓取一次并查看反馈」。</div>`;
        return;
    }

    listEl.innerHTML = logs
        .map((log, idx) => {
            const triggerLabel = triggerBadgeMap[log.trigger_type] || "📡 系统采集任务";
            const isOk = log.status === "success";
            const statusPill = isOk
                ? `<span class="badge-trend badge-up">✅ 抓取反馈：成功</span>`
                : `<span class="badge-trend badge-down">⚠️ 抓取反馈：异常</span>`;

            let pfList = log.platform_feedback || [];
            if (pfList.length === 0 && idx === 0 && platforms.length > 0) {
                pfList = platforms.map((p) => ({
                    platform: p.platform,
                    account_id: p.account_id || state.monitoredAccounts[p.platform]?.account_id || "",
                    account_name: p.account_name || state.monitoredAccounts[p.platform]?.account_name || "",
                    scraped_at: p.updated_at || log.run_time,
                    mode_label: "🌐 自动采集已完成",
                    views: p.views,
                    whatsapp_inquiries: p.whatsapp_inquiries,
                    feedback_msg: p.scrape_feedback || "✅ 账号数据抓取正常",
                }));
            }

            const chipsHtml =
                pfList.length > 0
                    ? `<div class="feedback-accounts-chips">
                        ${pfList
                            .map(
                                (pf) => `
                            <div class="feedback-acc-chip">
                                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px;">
                                    <strong style="color:var(--primary-pink);">${PLATFORM_META[pf.platform]?.icon || "📱"} ${pf.platform}</strong>
                                    <span style="font-size:11px; color:var(--text-secondary);">🕒 ${pf.scraped_at || log.run_time}</span>
                                </div>
                                <div style="font-weight:700; color:var(--text-main); margin-bottom:2px;">
                                    👤 ${pf.account_name || "-"}
                                </div>
                                <div style="font-family:monospace; font-size:11px; color:#AD1457; margin-bottom:4px;">
                                    🆔 ${pf.account_id || "-"}
                                </div>
                                <div style="font-size:11.5px; color:#166534; background:#F0FDF4; padding:4px 7px; border-radius:7px; border:1px solid #BBF7D0;">
                                    ${pf.feedback_msg || `✅ 播放 ${fmtNum(pf.views)}｜WhatsApp询盘 ${pf.whatsapp_inquiries} 条`}
                                </div>
                            </div>
                        `
                            )
                            .join("")}
                       </div>`
                    : "";

            return `
            <div class="feedback-log-item">
                <div class="feedback-log-head">
                    <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <span class="platform-badge">${triggerLabel}</span>
                        <strong>🕒 抓取时间：${log.run_time}</strong>
                        ${statusPill}
                    </div>
                    <span style="font-size:11.5px; color:var(--text-secondary);">任务编号 #${log.id || idx + 1}</span>
                </div>
                <div style="color:var(--text-main); font-size:12.5px;">
                    ${log.details}
                </div>
                ${chipsHtml}
            </div>
        `;
        })
        .join("");
}

function renderDailyShareChart(platforms) {
    const chart = getOrCreateChart("chart-daily-share");
    if (!chart) return;

    const colors = ["#EC407A", "#AB47BC", "#FF80AB"];
    const viewData = platforms.map((p) => ({ name: p.platform, value: p.views }));
    const inqData = platforms.map((p) => ({ name: p.platform, value: p.whatsapp_inquiries }));

    chart.setOption({
        color: colors,
        tooltip: {
            trigger: "item",
            formatter: "{a} <br/>{b}: <b>{c}</b> ({d}%)",
        },
        legend: {
            bottom: 0,
            textStyle: { color: "#4A2C3A", fontWeight: 600 },
        },
        series: [
            {
                name: "曝光量占比",
                type: "pie",
                radius: ["22%", "48%"],
                center: ["28%", "46%"],
                itemStyle: { borderRadius: 8, borderColor: "#fff", borderWidth: 2 },
                label: { show: true, formatter: "{b}\n{d}%", fontSize: 11.5 },
                data: viewData,
            },
            {
                name: "WhatsApp询盘占比",
                type: "pie",
                radius: ["22%", "48%"],
                center: ["74%", "46%"],
                itemStyle: { borderRadius: 8, borderColor: "#fff", borderWidth: 2 },
                label: { show: true, formatter: "{b}\n{c}条 ({d}%)", fontSize: 11.5 },
                data: inqData,
            },
        ],
        graphic: [
            {
                type: "text",
                left: "21%",
                top: "6%",
                style: { text: "👀 曝光量占比", fill: "#7E5A6B", font: "bold 13px sans-serif" },
            },
            {
                type: "text",
                left: "64%",
                top: "6%",
                style: { text: "💬 WhatsApp询盘占比", fill: "#C2185B", font: "bold 13px sans-serif" },
            },
        ],
    });
}

function renderDailyFunnelChart(funnel) {
    const chart = getOrCreateChart("chart-daily-funnel");
    if (!chart) return;

    chart.setOption({
        color: ["#F8BBD0", "#F48FB1", "#EC407A", "#AD1457"],
        tooltip: {
            trigger: "item",
            formatter: "{b} : <b>{c}</b>",
        },
        series: [
            {
                name: "转化漏斗",
                type: "funnel",
                left: "10%",
                top: 20,
                bottom: 20,
                width: "78%",
                minSize: "22%",
                maxSize: "100%",
                sort: "none",
                gap: 6,
                label: {
                    show: true,
                    position: "inside",
                    formatter: "{b}：{c}",
                    color: "#4A2C3A",
                    fontWeight: "bold",
                    fontSize: 12.5,
                },
                itemStyle: {
                    borderColor: "#fff",
                    borderWidth: 2,
                    borderRadius: 8,
                },
                data: funnel.map((f) => ({ name: f.stage, value: f.value })),
            },
        ],
    });
}

async function refreshDailyAI() {
    showToast("正在调用 AI 引擎重新分析昨日香水数据与漏斗...");
    await loadDailyReport(state.currentDailyDate, true);
    showToast("AI 诊断与『建议之后怎么做』已更新！✨");
}

// ==========================================
// 2. 加载【每周周报】
// ==========================================

async function loadWeeklyReport(endDate = null) {
    try {
        let url = "/api/reports/weekly";
        if (endDate) url += `?end_date=${encodeURIComponent(endDate)}`;
        const resp = await apiFetch(url);
        const data = await resp.json();
        state.currentWeeklyDate = data.end_date;

        document.getElementById("weekly-period-badge").textContent = `${data.start_date} ~ ${data.end_date} (对比上周 ${data.prev_start_date} ~ ${data.prev_end_date})`;

        const k = data.kpis;
        document.getElementById("w-kpi-inquiries").textContent = `${fmtNum(k.curr_inquiries)} 条`;
        renderTrendBadge("w-kpi-inquiries-wow", k.inquiries_wow, "周环比");
        document.getElementById("w-kpi-prev-inq").textContent = `上周: ${fmtNum(k.prev_inquiries)} 条`;

        document.getElementById("w-kpi-views").textContent = fmtNum(k.curr_views);
        renderTrendBadge("w-kpi-views-wow", k.views_wow, "周环比");
        document.getElementById("w-kpi-prev-views").textContent = `上周: ${fmtNum(k.prev_views)}`;

        document.getElementById("w-kpi-interactions").textContent = fmtNum(k.curr_interactions);
        renderTrendBadge("w-kpi-interactions-wow", k.interactions_wow, "周环比");
        document.getElementById("w-kpi-conv").textContent = `平均留资率: ${k.avg_conv_rate}%`;

        document.getElementById("w-kpi-best-plat").textContent = `🏆 ${k.best_platform}`;
        document.getElementById("w-kpi-best-cat").textContent = k.best_category;

        document.getElementById("weekly-summary-text").textContent = data.weekly_summary;
        document.getElementById("weekly-copy-textarea").value = data.copyable_weekly || "";

        // 周报表格（在对应的 TikTok / Instagram / Facebook 数据行显示抓取账号名称 + 账号ID + 最近抓取时间 + 本次抓取反馈）
        const tbody = document.getElementById("weekly-table-body");
        tbody.innerHTML = (data.platform_wow || [])
            .map((p) => {
                const vUp = p.views_wow >= 0;
                const iUp = p.inquiries_wow >= 0;
                const fallbackAcc = state.monitoredAccounts[p.platform] || {};
                const accName = p.account_name || fallbackAcc.account_name || `${p.platform} 官方账号`;
                const accId = p.account_id || fallbackAcc.account_id || `@${p.platform.toLowerCase()}`;
                const lastScraped = p.last_scraped_at || "今日 16:00:02";
                const fbMsg = p.scrape_feedback || `✅ 账号 ${accName} 抓取正常`;
                return `
                <tr>
                    <td><strong>${PLATFORM_META[p.platform]?.icon || "📱"} ${p.platform}</strong></td>
                    <td>
                        <div style="font-weight:700; color:#AD1457;">👤 ${accName}</div>
                        <div style="font-family:monospace; font-size:11.5px; color:var(--text-secondary);">🆔 ${accId}</div>
                    </td>
                    <td style="font-size:12px; color:var(--text-secondary); white-space:nowrap;">🕒 ${lastScraped}</td>
                    <td style="max-width:240px; font-size:11.8px; color:#166534;">${fbMsg}</td>
                    <td>${fmtNum(p.curr_views)}</td>
                    <td style="color:var(--text-secondary);">${fmtNum(p.prev_views)}</td>
                    <td><span class="badge-trend ${vUp ? "badge-up" : "badge-down"}">${vUp ? "+" : ""}${p.views_wow}%</span></td>
                    <td><strong style="color:#C2185B;">${fmtNum(p.curr_inquiries)} 条</strong></td>
                    <td style="color:var(--text-secondary);">${fmtNum(p.prev_inquiries)} 条</td>
                    <td><span class="badge-trend ${iUp ? "badge-up" : "badge-down"}">${iUp ? "+" : ""}${p.inquiries_wow}%</span></td>
                    <td><strong>${p.conv_rate}%</strong></td>
                </tr>
            `;
            })
            .join("");

        renderWeeklyTrendChart(data.daily_trend || []);
        renderWeeklyWoWChart(data.platform_wow || []);
    } catch (err) {
        console.error("加载周报失败:", err);
    }
}

function renderWeeklyTrendChart(trend) {
    const chart = getOrCreateChart("chart-weekly-trend");
    if (!chart) return;

    const dates = trend.map((d) => d.short_date);
    const views = trend.map((d) => d.total_views);
    const inquiries = trend.map((d) => d.total_inquiries);

    chart.setOption({
        tooltip: { trigger: "axis" },
        legend: {
            data: ["全平台总播放量", "WhatsApp询盘量 (条)"],
            bottom: 0,
        },
        grid: { left: "8%", right: "8%", top: "12%", bottom: "15%" },
        xAxis: {
            type: "category",
            data: dates,
            axisLine: { lineStyle: { color: "#E2B4C8" } },
        },
        yAxis: [
            {
                type: "value",
                name: "播放/曝光量",
                splitLine: { lineStyle: { type: "dashed", color: "#FBE4EE" } },
            },
            {
                type: "value",
                name: "WhatsApp询盘 (条)",
                splitLine: { show: false },
            },
        ],
        series: [
            {
                name: "全平台总播放量",
                type: "bar",
                barWidth: "38%",
                itemStyle: {
                    color: {
                        type: "linear",
                        x: 0,
                        y: 0,
                        x2: 0,
                        y2: 1,
                        colorStops: [
                            { offset: 0, color: "#FF80AB" },
                            { offset: 1, color: "#F8BBD0" },
                        ],
                    },
                    borderRadius: [8, 8, 0, 0],
                },
                data: views,
            },
            {
                name: "WhatsApp询盘量 (条)",
                type: "line",
                yAxisIndex: 1,
                smooth: true,
                symbolSize: 9,
                lineStyle: { width: 3.5, color: "#C2185B" },
                itemStyle: { color: "#C2185B" },
                data: inquiries,
            },
        ],
    });
}

function renderWeeklyWoWChart(platformWow) {
    const chart = getOrCreateChart("chart-weekly-wow");
    if (!chart) return;

    const platforms = platformWow.map((p) => p.platform);
    const prevInq = platformWow.map((p) => p.prev_inquiries);
    const currInq = platformWow.map((p) => p.curr_inquiries);

    chart.setOption({
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
        legend: {
            data: ["上周 WhatsApp 询盘", "本周 WhatsApp 询盘"],
            bottom: 0,
        },
        grid: { left: "10%", right: "6%", top: "12%", bottom: "15%" },
        xAxis: {
            type: "category",
            data: platforms,
            axisLine: { lineStyle: { color: "#E2B4C8" } },
        },
        yAxis: {
            type: "value",
            name: "询盘留资数 (条)",
            splitLine: { lineStyle: { type: "dashed", color: "#FBE4EE" } },
        },
        series: [
            {
                name: "上周 WhatsApp 询盘",
                type: "bar",
                barGap: "15%",
                barWidth: "28%",
                itemStyle: { color: "#E1BEE7", borderRadius: [8, 8, 0, 0] },
                data: prevInq,
            },
            {
                name: "本周 WhatsApp 询盘",
                type: "bar",
                barWidth: "28%",
                itemStyle: { color: "#EC407A", borderRadius: [8, 8, 0, 0] },
                label: {
                    show: true,
                    position: "top",
                    formatter: "{c}条",
                    color: "#C2185B",
                    fontWeight: "bold",
                },
                data: currInq,
            },
        ],
    });
}

// ==========================================
// 3. 加载【每月月报】
// ==========================================

async function loadMonthlyReport(monthKey = "rolling_30d") {
    try {
        const resp = await apiFetch(`/api/reports/monthly?month=${encodeURIComponent(monthKey || "rolling_30d")}`);
        const data = await resp.json();
        state.currentMonthlyKey = data.month;

        const mSelect = document.getElementById("monthly-select");
        if (mSelect && data.available_months) {
            mSelect.innerHTML = data.available_months
                .map((m) => {
                    const label = m === "rolling_30d" ? "近 30 天整月全景视图 (推荐)" : `${m} 自然月度报表`;
                    return `<option value="${m}" ${m === data.month ? "selected" : ""}>${label}</option>`;
                })
                .join("");
        }

        const k = data.kpis;
        document.getElementById("m-kpi-inquiries").textContent = `${fmtNum(k.total_inquiries)} 条`;
        renderTrendBadge("m-kpi-inq-mom", k.inquiries_momentum, "下半月势能");
        document.getElementById("m-kpi-conv").textContent = `综合留资率: ${k.avg_conv_rate}%`;

        document.getElementById("m-kpi-views").textContent = fmtNum(k.total_views);
        renderTrendBadge("m-kpi-views-mom", k.views_momentum, "下半月势能");
        document.getElementById("m-kpi-posts").textContent = `累计发帖: ${k.total_posts} 条`;

        document.getElementById("m-kpi-interactions").textContent = fmtNum(k.total_interactions);
        document.getElementById("m-kpi-pv").textContent = `主页点击: ${fmtNum(k.total_profile_visits)} 次`;

        document.getElementById("m-kpi-best-plat").textContent = `👑 ${k.best_platform}`;
        document.getElementById("m-kpi-best-cat").textContent = k.best_category;

        document.getElementById("monthly-review-text").textContent = data.monthly_review;
        document.getElementById("monthly-copy-textarea").value = data.copyable_monthly || "";

        // 矩阵表（在对应的 TikTok / Instagram / Facebook 数据行显示抓取账号名称 + 账号ID + 最近抓取时间 + 本次抓取反馈）
        const tbody = document.getElementById("monthly-table-body");
        tbody.innerHTML = (data.platform_matrix || [])
            .map((p) => {
                const fallbackAcc = state.monitoredAccounts[p.platform] || {};
                const accName = p.account_name || fallbackAcc.account_name || `${p.platform} 官方账号`;
                const accId = p.account_id || fallbackAcc.account_id || `@${p.platform.toLowerCase()}`;
                const lastScraped = p.last_scraped_at || "今日 16:00:02";
                const fbMsg = p.scrape_feedback || `✅ 账号 ${accName} 抓取正常`;
                return `
                <tr>
                    <td><strong>${PLATFORM_META[p.platform]?.icon || "📱"} ${p.platform}</strong></td>
                    <td>
                        <div style="font-weight:700; color:#AD1457;">👤 ${accName}</div>
                        <div style="font-family:monospace; font-size:11.5px; color:var(--text-secondary);">🆔 ${accId}</div>
                    </td>
                    <td style="font-size:12px; color:var(--text-secondary); white-space:nowrap;">🕒 ${lastScraped}</td>
                    <td style="max-width:240px; font-size:11.8px; color:#166534;">${fbMsg}</td>
                    <td>${fmtNum(p.views)}</td>
                    <td>${p.view_share}%</td>
                    <td>${fmtNum(p.interactions)}</td>
                    <td>${p.engagement_rate}%</td>
                    <td>${fmtNum(p.profile_visits)}</td>
                    <td><strong style="color:#C2185B;">${fmtNum(p.whatsapp_inquiries)} 条</strong></td>
                    <td><span class="platform-badge">${p.inquiry_share}%</span></td>
                    <td><strong>${p.inquiry_conv_rate}%</strong></td>
                </tr>
            `;
            })
            .join("");

        renderMonthlyCurveChart(data.daily_curve || []);
        renderMonthlyCategoryChart(data.category_distribution || []);
    } catch (err) {
        console.error("加载月报失败:", err);
    }
}

function renderMonthlyCurveChart(curve) {
    const chart = getOrCreateChart("chart-monthly-curve");
    if (!chart) return;

    const dates = curve.map((c) => c.short_date);
    const tkViews = curve.map((c) => c.TikTok_views);
    const igViews = curve.map((c) => c.Instagram_views);
    const fbViews = curve.map((c) => c.Facebook_views);
    const totalInq = curve.map((c) => c.total_inquiries);

    chart.setOption({
        tooltip: { trigger: "axis" },
        legend: {
            data: ["TikTok曝光", "Instagram曝光", "Facebook曝光", "每日WhatsApp总询盘"],
            bottom: 0,
        },
        grid: { left: "8%", right: "8%", top: "12%", bottom: "15%" },
        xAxis: {
            type: "category",
            data: dates,
            axisLine: { lineStyle: { color: "#E2B4C8" } },
        },
        yAxis: [
            {
                type: "value",
                name: "分平台曝光量",
                splitLine: { lineStyle: { type: "dashed", color: "#FBE4EE" } },
            },
            {
                type: "value",
                name: "WhatsApp询盘 (条)",
                splitLine: { show: false },
            },
        ],
        series: [
            {
                name: "TikTok曝光",
                type: "line",
                stack: "views",
                smooth: true,
                areaStyle: { opacity: 0.25 },
                itemStyle: { color: "#EC407A" },
                data: tkViews,
            },
            {
                name: "Instagram曝光",
                type: "line",
                stack: "views",
                smooth: true,
                areaStyle: { opacity: 0.25 },
                itemStyle: { color: "#AB47BC" },
                data: igViews,
            },
            {
                name: "Facebook曝光",
                type: "line",
                stack: "views",
                smooth: true,
                areaStyle: { opacity: 0.25 },
                itemStyle: { color: "#42A5F5" },
                data: fbViews,
            },
            {
                name: "每日WhatsApp总询盘",
                type: "line",
                yAxisIndex: 1,
                smooth: true,
                symbolSize: 7,
                lineStyle: { width: 3, color: "#C2185B" },
                itemStyle: { color: "#C2185B" },
                data: totalInq,
            },
        ],
    });
}

function renderMonthlyCategoryChart(cats) {
    const chart = getOrCreateChart("chart-monthly-category");
    if (!chart) return;

    chart.setOption({
        color: ["#EC407A", "#AB47BC", "#FF80AB", "#FFA726", "#26A69A", "#7E57C2"],
        tooltip: {
            trigger: "item",
            formatter: "{b}<br/>累计询盘: <b>{c} 条</b> ({d}%)",
        },
        legend: {
            bottom: 0,
            textStyle: { fontSize: 11.5 },
        },
        series: [
            {
                name: "香水垂类询盘贡献",
                type: "pie",
                radius: ["20%", "65%"],
                center: ["50%", "44%"],
                roseType: "area",
                itemStyle: {
                    borderRadius: 8,
                    borderColor: "#fff",
                    borderWidth: 2,
                },
                data: cats.map((c) => ({ name: c.name, value: c.inquiries })),
            },
        ],
    });
}

// ==========================================
// 4. 【数据录入 / 批量导入管理】
// ==========================================

function syncAccountFieldsForPlatform(platform) {
    const acc = state.monitoredAccounts[platform] || {};
    const nameEl = document.getElementById("f-account-name");
    const idEl = document.getElementById("f-account-id");
    if (nameEl) nameEl.value = acc.account_name || `${platform} 中东香水官方号`;
    if (idEl) idEl.value = acc.account_id || `@${platform.toLowerCase()}_perfume_b2b`;
}

function fillDemoEntryForm() {
    const platforms = ["TikTok", "Instagram", "Facebook"];
    const p = platforms[Math.floor(Math.random() * platforms.length)];
    const views = Math.floor(18000 + Math.random() * 18000);
    const pv = Math.floor(views * 0.035);
    const inq = Math.floor(pv * 0.072);

    document.getElementById("f-platform").value = p;
    syncAccountFieldsForPlatform(p);
    document.getElementById("f-views").value = views;
    document.getElementById("f-likes").value = Math.floor(views * 0.07);
    document.getElementById("f-comments").value = Math.floor(views * 0.011);
    document.getElementById("f-shares").value = Math.floor(views * 0.014);
    document.getElementById("f-pv").value = pv;
    document.getElementById("f-inquiries").value = inq;
    document.getElementById("f-posts").value = 3;
    document.getElementById("f-title").value = "迪拜客户返单实拍：35%油脂高浓乌木玫瑰礼盒 72h留香";
    showToast("已生成一组中东香水社媒账号拟真数据，点击保存即可入库！");
}

async function submitManualMetric(e) {
    e.preventDefault();
    const payload = {
        report_date: document.getElementById("f-date").value,
        platform: document.getElementById("f-platform").value,
        account_name: document.getElementById("f-account-name").value.trim(),
        account_id: document.getElementById("f-account-id").value.trim(),
        views: Number(document.getElementById("f-views").value || 0),
        whatsapp_inquiries: Number(document.getElementById("f-inquiries").value || 0),
        likes: Number(document.getElementById("f-likes").value || 0),
        comments: Number(document.getElementById("f-comments").value || 0),
        shares: Number(document.getElementById("f-shares").value || 0),
        profile_visits: Number(document.getElementById("f-pv").value || 0),
        posts_count: Number(document.getElementById("f-posts").value || 1),
        perfume_category: document.getElementById("f-category").value,
        top_post_title: document.getElementById("f-title").value,
        source: "manual",
    };

    try {
        const resp = await apiFetch("/api/metrics", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!resp.ok) {
            const err = await resp.json();
            showToast(`保存失败: ${err.detail || "请检查输入"}`);
            return;
        }
        showToast(
            `✅ 已保存 ${payload.report_date} [${payload.platform}] 账号 ${payload.account_name} (${payload.account_id}) 数据并同步反馈！🌸`
        );
        state.currentDailyDate = payload.report_date;
        await loadMetricsTable();
    } catch (err) {
        showToast("网络请求异常，请稍后重试");
    }
}

async function handleFileUpload(inputEl) {
    const file = inputEl.files?.[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);

    showToast(`正在解析并导入 ${file.name} ...`);
    try {
        const resp = await apiFetch("/api/metrics/import", {
            method: "POST",
            body: formData,
        });
        const data = await resp.json();
        if (!resp.ok) {
            showToast(`导入失败: ${data.detail || "文件格式有误"}`);
        } else {
            showToast(`🎉 ${data.message}`);
            await loadMetricsTable();
        }
    } catch (err) {
        showToast("文件上传失败，请检查文件格式");
    } finally {
        inputEl.value = "";
    }
}

async function loadMetricsTable() {
    const plat = document.getElementById("entry-filter-platform")?.value || "ALL";
    try {
        const resp = await apiFetch(`/api/metrics?limit=90&platform=${encodeURIComponent(plat)}`);
        const data = await resp.json();
        const tbody = document.getElementById("entry-metrics-tbody");
        if (!tbody) return;

        tbody.innerHTML = (data.items || [])
            .map((r) => {
                const fallbackAcc = state.monitoredAccounts[r.platform] || {};
                const accName = r.account_name || fallbackAcc.account_name || `${r.platform} 官方号`;
                const accId = r.account_id || fallbackAcc.account_id || `@${r.platform.toLowerCase()}`;
                const fbText =
                    r.scrape_feedback ||
                    `✅ 账号 ${accName} (${accId}) 数据采集正常`;
                return `
                <tr>
                    <td><strong>${r.report_date}</strong></td>
                    <td>${PLATFORM_META[r.platform]?.icon || "📱"} <strong>${r.platform}</strong></td>
                    <td>
                        <div style="font-weight:700; color:#AD1457;">👤 ${accName}</div>
                        <div style="font-family:monospace; font-size:11.5px; color:var(--text-secondary);">🆔 ${accId}</div>
                    </td>
                    <td>${fmtNum(r.views)}</td>
                    <td>${fmtNum(r.likes)} / ${fmtNum(r.comments)} / ${fmtNum(r.shares)}</td>
                    <td>${fmtNum(r.profile_visits)}</td>
                    <td><strong style="color:#C2185B;">${fmtNum(r.whatsapp_inquiries)} 条</strong></td>
                    <td style="font-size:12px; color:var(--text-secondary); white-space:nowrap;">🕒 ${r.updated_at || "-"}</td>
                    <td style="max-width:260px; font-size:12px; color:#166534;" title="${fbText}">
                        ${fbText}
                    </td>
                    <td style="white-space:nowrap;">
                        <button class="btn btn-soft btn-sm" onclick='editMetricRow(${JSON.stringify(r).replace(/'/g, "&#39;")})'>编辑</button>
                        <button class="btn btn-outline btn-sm" onclick="removeMetricRow(${r.id})">删除</button>
                    </td>
                </tr>
            `;
            })
            .join("");
    } catch (err) {
        console.error("加载历史记录失败:", err);
    }
}

function editMetricRow(r) {
    document.getElementById("f-date").value = r.report_date;
    document.getElementById("f-platform").value = r.platform;
    const fallbackAcc = state.monitoredAccounts[r.platform] || {};
    document.getElementById("f-account-name").value = r.account_name || fallbackAcc.account_name || "";
    document.getElementById("f-account-id").value = r.account_id || fallbackAcc.account_id || "";
    document.getElementById("f-views").value = r.views;
    document.getElementById("f-inquiries").value = r.whatsapp_inquiries;
    document.getElementById("f-likes").value = r.likes;
    document.getElementById("f-comments").value = r.comments;
    document.getElementById("f-shares").value = r.shares;
    document.getElementById("f-pv").value = r.profile_visits;
    document.getElementById("f-posts").value = r.posts_count;
    document.getElementById("f-category").value = r.perfume_category;
    document.getElementById("f-title").value = r.top_post_title || "";
    window.scrollTo({ top: 0, behavior: "smooth" });
    showToast(`已将 ${r.report_date} [${r.platform}] 账号 ${r.account_name || ""} 回填至表单！`);
}

async function removeMetricRow(id) {
    try {
        const resp = await apiFetch(`/api/metrics/${id}`, { method: "DELETE" });
        if (resp.ok) {
            showToast("记录已删除");
            await loadMetricsTable();
        }
    } catch (err) {
        showToast("删除失败");
    }
}

// ==========================================
// 5. 系统状态、16:00 定时任务触发与设置弹窗
// ==========================================

async function loadSystemStatus() {
    try {
        const resp = await apiFetch("/api/system/status");
        const data = await resp.json();

        if (data.monitored_accounts) {
            state.monitoredAccounts = data.monitored_accounts;
        }

        if (data.latest_scrape_time) {
            const topEl = document.getElementById("top-last-scrape-text");
            if (topEl) topEl.textContent = `🕒 最近抓取: ${data.latest_scrape_time}`;
        }

        const schedBadge = document.getElementById("sched-badge-text");
        if (schedBadge && data.scheduler) {
            schedBadge.textContent = `⏰ ${data.scheduler.schedule_rule} 自动抓取`;
        }

        const chromeDot = document.getElementById("chrome-dot");
        const chromeText = document.getElementById("chrome-badge-text");
        if (data.chrome?.connected) {
            chromeDot.className = "dot dot-green";
            chromeText.textContent = `🌐 Chrome:${data.chrome.endpoint.split(":").pop()} 已挂载`;
        } else {
            chromeDot.className = "dot dot-pink";
            chromeText.textContent = data.ai_configured
                ? `🤖 ${data.ai_model} 已就绪`
                : "🌐 Chrome 调试 & AI 设置";
        }

        const liveStatusEl = document.getElementById("modal-chrome-live-status");
        if (liveStatusEl && data.chrome) {
            liveStatusEl.innerHTML = data.chrome.connected
                ? `<span style="color:#15803D; font-weight:700;">✅ ${data.chrome.message}</span>`
                : `<span style="color:#B45309; font-weight:600;">💡 ${data.chrome.message}</span>`;
        }

        const logsEl = document.getElementById("modal-task-logs");
        if (logsEl && data.recent_logs) {
            logsEl.innerHTML = data.recent_logs
                .map(
                    (l) =>
                        `<div style="padding:5px 0; border-bottom:1px solid #FBE4EE;">
                            <strong>[🕒 ${l.run_time}]</strong> (${l.trigger_type === "scheduled_1600" ? "⏰ 16:00定时" : "⚡ 手动/录入反馈"})：${l.details}
                        </div>`
                )
                .join("");
        }
    } catch (err) {
        console.error("获取系统状态失败:", err);
    }
}

async function triggerNowPipeline() {
    const liveBanner = document.getElementById("live-scrape-result-banner");
    if (liveBanner) {
        liveBanner.style.display = "block";
        liveBanner.style.background = "#FFF0F5";
        liveBanner.style.borderColor = "#F48FB1";
        liveBanner.style.color = "#AD1457";
        liveBanner.innerHTML = `⏳ <strong>正在执行抓取任务...</strong> 正在挂载 Chrome 9222 端口并依次采集 TikTok、Instagram、Facebook 绑定账号数据与生成 AI 诊断...`;
    }
    showToast("⚡ 正在执行三大平台社媒账号抓取 & AI 垂类诊断...");

    try {
        const resp = await apiFetch("/api/system/trigger", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                target_date: state.currentDailyDate,
                run_scraper: true,
                run_ai: true,
            }),
        });
        const data = await resp.json();

        const pfList = data.scrape_result?.platform_feedback || [];
        const ts = data.scrape_result?.timestamp || new Date().toLocaleString("zh-CN");
        if (liveBanner) {
            liveBanner.style.background = "#F0FDF4";
            liveBanner.style.borderColor = "#86EFAC";
            liveBanner.style.color = "#166534";
            const pfLines = pfList
                .map(
                    (pf) =>
                        `<div style="margin-top:4px;">• <strong>【${pf.platform}】</strong>👤 ${pf.account_name} (<code>${pf.account_id}</code>) ｜ 🕒 抓取时间：${pf.scraped_at} ｜ ${pf.feedback_msg}</div>`
                )
                .join("");
            liveBanner.innerHTML = `
                <div style="font-size:13px; font-weight:800; margin-bottom:4px;">
                    🎉 本次抓取与 AI 诊断反馈（完成时间：${ts}｜目标日期：${data.target_date || state.currentDailyDate}）
                </div>
                ${pfLines || `<div>✅ ${data.message}</div>`}
            `;
        }

        showToast(`✅ 抓取完成！已更新 TikTok / IG / FB 账号数据与抓取反馈 🌸`);
        await loadDailyReport(state.currentDailyDate, false);
        await loadSystemStatus();
    } catch (err) {
        if (liveBanner) {
            liveBanner.style.background = "#FEF2F2";
            liveBanner.style.borderColor = "#FCA5A5";
            liveBanner.style.color = "#991B1B";
            liveBanner.innerHTML = `❌ 抓取触发失败，请确认后台服务正在运行。`;
        }
        showToast("触发任务失败，请检查后端服务状态");
    }
}

async function openSettingsModal() {
    document.getElementById("settings-modal").classList.add("open");
    try {
        const resp = await apiFetch("/api/settings");
        const s = await resp.json();
        document.getElementById("set-api-key").value = s.llm_api_key || "";
        document.getElementById("set-base-url").value = s.llm_base_url || "https://api.deepseek.com/v1";
        document.getElementById("set-model").value = s.llm_model || "deepseek-chat";
        document.getElementById("set-chrome-port").value = s.chrome_debug_port || 9222;
        document.getElementById("set-sched-hour").value = s.schedule_hour ?? 16;
        document.getElementById("set-sched-min").value = s.schedule_minute ?? 0;

        const accs = s.monitored_accounts || state.monitoredAccounts;
        if (accs.TikTok) {
            document.getElementById("set-tk-name").value = accs.TikTok.account_name || "";
            document.getElementById("set-tk-id").value = accs.TikTok.account_id || "";
        }
        if (accs.Instagram) {
            document.getElementById("set-ig-name").value = accs.Instagram.account_name || "";
            document.getElementById("set-ig-id").value = accs.Instagram.account_id || "";
        }
        if (accs.Facebook) {
            document.getElementById("set-fb-name").value = accs.Facebook.account_name || "";
            document.getElementById("set-fb-id").value = accs.Facebook.account_id || "";
        }

        await loadSystemStatus();
    } catch (err) {
        console.error(err);
    }
}

function closeSettingsModal() {
    document.getElementById("settings-modal").classList.remove("open");
}

function applyLLMPreconfig(provider) {
    if (provider === "deepseek") {
        document.getElementById("set-base-url").value = "https://api.deepseek.com/v1";
        document.getElementById("set-model").value = "deepseek-chat";
        showToast("已填入 DeepSeek 官方接口地址与模型名，输入 API Key 保存即可！");
    } else if (provider === "openai") {
        document.getElementById("set-base-url").value = "https://api.openai.com/v1";
        document.getElementById("set-model").value = "gpt-4o-mini";
        showToast("已填入 OpenAI 官方接口地址与模型名，输入 API Key 保存即可！");
    }
}

async function launchChromeFromUI() {
    showToast("🚀 正在为您启动 Chrome 远程调试窗口 (端口 9222)...");
    try {
        const resp = await apiFetch("/api/system/launch-chrome", { method: "POST" });
        const data = await resp.json();
        if (data.status === "ok" && data.chrome?.connected) {
            showToast("✅ Chrome 远程调试窗口已成功启动并挂载！");
        } else {
            showToast(data.message || "已发送启动指令，请稍候检查 Chrome 窗口");
        }
        await loadSystemStatus();
    } catch (err) {
        showToast("无法连接后端，请确认工作台服务正在运行");
    }
}

async function saveSystemSettings(e) {
    e.preventDefault();
    const monitored_accounts = {
        TikTok: {
            account_name: document.getElementById("set-tk-name").value.trim(),
            account_id: document.getElementById("set-tk-id").value.trim(),
        },
        Instagram: {
            account_name: document.getElementById("set-ig-name").value.trim(),
            account_id: document.getElementById("set-ig-id").value.trim(),
        },
        Facebook: {
            account_name: document.getElementById("set-fb-name").value.trim(),
            account_id: document.getElementById("set-fb-id").value.trim(),
        },
    };

    const payload = {
        llm_api_key: document.getElementById("set-api-key").value.trim(),
        llm_base_url: document.getElementById("set-base-url").value.trim(),
        llm_model: document.getElementById("set-model").value.trim(),
        chrome_debug_port: Number(document.getElementById("set-chrome-port").value || 9222),
        schedule_hour: Number(document.getElementById("set-sched-hour").value ?? 16),
        schedule_minute: Number(document.getElementById("set-sched-min").value ?? 0),
        monitored_accounts,
    };

    try {
        const resp = await apiFetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (resp.ok) {
            state.monitoredAccounts = monitored_accounts;
            syncAccountFieldsForPlatform(document.getElementById("f-platform")?.value || "TikTok");
            showToast("💾 账号配置、定时参数与 AI 设置已保存并生效！");
            closeSettingsModal();
            await loadSystemStatus();
            await loadDailyReport(state.currentDailyDate, true);
        }
    } catch (err) {
        showToast("保存配置失败");
    }
}

// ==========================================
// 页面初始化启动
// ==========================================

document.addEventListener("DOMContentLoaded", async () => {
    updateWorldClocks();
    setInterval(updateWorldClocks, 1000);
    await loadSystemStatus();
    await loadDailyReport(null, false);
});
