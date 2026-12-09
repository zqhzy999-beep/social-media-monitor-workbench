from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class DailyMetricInput(BaseModel):
    report_date: str = Field(..., description="数据日期 YYYY-MM-DD")
    platform: str = Field(..., description="社媒平台: TikTok / Instagram / Facebook")
    account_id: Optional[str] = Field(default="", description="抓取/绑定账号ID (如 @royal.oud.factory)")
    account_name: Optional[str] = Field(default="", description="抓取/绑定账号名称 (如 Royal Oud Perfume Factory)")
    views: int = Field(default=0, ge=0, description="播放量/曝光量")
    likes: int = Field(default=0, ge=0, description="点赞互动数")
    comments: int = Field(default=0, ge=0, description="评论咨询数")
    shares: int = Field(default=0, ge=0, description="转发分享数")
    profile_visits: int = Field(default=0, ge=0, description="主页访问/Bio点击数")
    whatsapp_inquiries: int = Field(default=0, ge=0, description="核心指标：询盘量/WhatsApp私信留资数")
    posts_count: int = Field(default=1, ge=0, description="发布作品数")
    top_post_title: Optional[str] = Field(default="", description="主推视频/帖文标题或卖点备注")
    perfume_category: Optional[str] = Field(default="乌木沉香系列 (Oud & Agarwood)", description="主打香水垂类")
    source: Optional[str] = Field(default="manual", description="数据来源: manual / auto_chrome / csv_import")
    scrape_status: Optional[str] = Field(default="manual_entry", description="采集状态标识")
    scrape_feedback: Optional[str] = Field(default="", description="本次抓取/录入详细反馈说明")


class BatchMetricInput(BaseModel):
    items: List[DailyMetricInput]


class SettingsUpdateInput(BaseModel):
    llm_api_key: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    chrome_debug_host: Optional[str] = None
    chrome_debug_port: Optional[int] = None
    chrome_fallback_simulation: Optional[bool] = None
    schedule_hour: Optional[int] = None
    schedule_minute: Optional[int] = None
    business_profile: Optional[str] = None
    monitored_accounts: Optional[Dict[str, Dict[str, str]]] = None


class TriggerJobRequest(BaseModel):
    target_date: Optional[str] = Field(default=None, description="指定日期 YYYY-MM-DD，为空则默认取昨日日期")
    run_scraper: bool = Field(default=True, description="是否执行 Chrome 调试端口抓取")
    run_ai: bool = Field(default=True, description="是否执行 AI 诊断与建议生成")
