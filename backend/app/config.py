from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Mindmarket Research Platform"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    database_url: str = "sqlite:///./data/mindmarket.db"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    market_data_provider: Literal["disabled", "binance_spot", "kraken_spot"] = "kraken_spot"
    market_data_license_confirmed: bool = False
    market_data_research_only: bool = True
    market_data_base_url: str = "https://api.kraken.com"
    market_data_symbol: str = "XBTUSD"
    market_data_interval: str = "1m"
    market_data_poll_interval_seconds: float = Field(default=30.0, ge=5, le=3600)
    market_data_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    market_data_doh_fallback_enabled: bool = True
    market_data_doh_resolver_url: str = "https://cloudflare-dns.com/dns-query"
    futures_market_data_license_confirmed: bool = False
    futures_market_data_base_url: str = "https://fapi.binance.com"
    futures_market_symbol: str = "BTCUSDT"
    futures_market_interval: Literal["5m"] = "5m"


@lru_cache
def get_settings() -> Settings:
    return Settings()
