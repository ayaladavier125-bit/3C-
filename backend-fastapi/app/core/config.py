from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "amazon_3c_dss"

    app_name: str = "面向亚马逊 3C 跨境卖家的商情预警与智能经营决策系统 API"
    app_version: str = "1.2.0-phase2"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # 业务情景假设默认参数（显式标注为情景假设）
    default_protection_review_days: int = 3
    default_return_rate_drop_assumption: float = 0.04
    default_net_loss_per_return_ratio: float = 0.65
    default_rectification_cost_usd: float = 450.0

    # OpenAI 兼容大模型接口（Phase 2 启用）
    llm_api_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    # Phase 1 实时竞品监控与汇率配置
    competitor_provider: str = "serpapi"
    serpapi_key: str = ""
    rainforest_api_key: str = ""
    fx_api_url: str = "https://open.er-api.com/v6/latest/USD"

    @property
    def database_url(self) -> str:
        user = quote_plus(self.mysql_user)
        pwd = quote_plus(self.mysql_password)
        return (
            f"mysql+pymysql://{user}:{pwd}@{self.mysql_host}:{self.mysql_port}"
            f"/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
