from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "牙科经营者内参 · 内容中台"
    app_version: str = "V3.2.1"
    database_url: str = "sqlite:///./data/content_hub.db"
    ai_mode: str = "mock"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model: str = "gpt-4o-mini"
    ai_model_pro: str = ""
    default_writing_style: str = "industry_deep"
    default_layout_theme: str = "dental_teal"
    image_api_enabled: bool = False
    image_api_base_url: str = "https://api.openai.com/v1"
    image_api_key: str = ""
    image_model: str = "gpt-image-1"
    image_size: str = "1792x1024"
    search_mode: str = "mock"
    search_provider: str = "tavily"
    search_api_url: str = "https://api.tavily.com/search"
    search_api_key: str = ""
    search_timeout_seconds: int = 35
    search_max_results: int = 8
    search_max_queries_per_run: int = 4
    search_monthly_credit_limit: int = 200
    search_window_days: int = 30
    wechat_enabled: bool = False
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    wechat_author: str = "牙科经营者内参"
    wechat_default_thumb_media_id: str = ""
    wechat_api_base: str = "https://api.weixin.qq.com"
    # 热榜旁路（newsnow / DailyHotApi 自部署实例），用于向选题池灌热点候选
    hotlist_mode: str = "off"  # off | mock | api
    hotlist_provider: str = "dailyhot"  # dailyhot | newsnow
    hotlist_api_base_url: str = "http://127.0.0.1:6688"
    hotlist_sources: str = "36kr,thepaper"
    hotlist_sync_max_items: int = 10
    # 朱雀 AIGC 检测（腾讯 EdgeOne Makers @makers/zhuque-text）
    zhuque_api_url: str = "https://ai-gateway.edgeone.link/v1/providers/zhuque-text/classify"
    zhuque_api_key: str = ""
    zhuque_threshold: float = 0.7  # 交付线：最高片段 AIGC 值 ≤ 阈值视为通过
    zhuque_gate: bool = False  # 开启后「批准」要求最新朱雀体检通过
    viral_sync_max_items: int = 12  # 爆款雷达单次采集上限
    # 质量体检门（钩子/节奏/具体度/AI 味四维评分）
    quality_gate: bool = False  # 开启后「批准」要求最新质量体检通过
    scheduler_enabled: bool = True
    daily_run_hour: int = 7
    daily_run_minute: int = 0
    timezone: str = "Asia/Shanghai"
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
