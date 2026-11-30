from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """OWASP-compliant runtime configuration loaded exclusively from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Database
    database_url: SecretStr = Field(
        default=SecretStr("postgresql://hud_admin:hud_local_dev_password@localhost:5432/trading_hud")
    )

    # Server
    engine_host: str = Field(default="0.0.0.0")
    engine_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO")
    allowed_origins: str = Field(
        default="http://localhost:1420,http://localhost:5173,tauri://localhost,http://tauri.localhost"
    )

    # Binance
    binance_ws_url: str = Field(default="wss://stream.binance.com:9443")
    binance_rest_url: str = Field(default="https://api.binance.com")
    binance_api_key: SecretStr = Field(default=SecretStr(""))
    binance_api_secret: SecretStr = Field(default=SecretStr(""))
    binance_symbols: str = Field(default="BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT")

    # IQ Option
    iq_email: str = Field(default="")
    iq_password: SecretStr = Field(default=SecretStr(""))
    iq_account_type: Literal["PRACTICE", "REAL"] = Field(default="PRACTICE")
    iq_symbols: str = Field(default="EURUSD,EURUSD-OTC,GBPUSD,GBPUSD-OTC,USDJPY-OTC")

    # Strategy parameters
    confidence_threshold: int = Field(default=75, ge=50, le=95)
    binance_sl_atr_mult: float = Field(default=1.5, gt=0.1, le=10.0)
    binance_tp_atr_mult: float = Field(default=2.5, gt=0.2, le=20.0)

    @field_validator("iq_account_type", mode="before")
    @classmethod
    def normalize_account_type(cls, value: str) -> str:
        return str(value or "PRACTICE").strip().upper()

    @property
    def binance_symbol_list(self) -> list[str]:
        return [s.strip().upper() for s in self.binance_symbols.split(",") if s.strip()]

    @property
    def iq_symbol_list(self) -> list[str]:
        return [s.strip().upper() for s in self.iq_symbols.split(",") if s.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def has_iq_credentials(self) -> bool:
        return bool(self.iq_email.strip() and self.iq_password.get_secret_value().strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
