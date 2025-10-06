"""
Application settings (pydantic-settings) + yaml config loader.

settings  -> secrets, urls, infrastructure (env vars / .env)
yaml cfg  -> business rules: thresholds, weights, alert rules (config/*.yaml)
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=True)

    # application
    APP_ENV: str = "development"
    APP_NAME: str = "Stripe Intel API"
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"  # json | console
    CORS_ORIGINS: str = ""  # comma separated; empty = none (dev = *)

    # database: the app connects as a NON-superuser role so row level security applies
    DATABASE_URL: str = Field(..., description="postgres url used by the app (limited role)")
    DATABASE_ADMIN_URL: Optional[str] = Field(default=None, description="owner url, used by migrations only")
    APP_DB_ROLE: Optional[str] = Field(default=None, description="role that migrations grant privileges to")
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30

    # security
    ADMIN_API_KEY: str = Field(..., description="static admin key (swap for an idp later)")
    MASTER_KEY: str = Field(..., description="master secret; encryption + hashing keys are derived from it")
    PLATFORM_STRIPE_KEY: Optional[str] = Field(default=None, description="platform key for connect_account connections")

    # paths
    CONFIG_DIR: str = str(ROOT / "config")
    SQL_DIR: str = str(ROOT / "sql")

    @field_validator("MASTER_KEY")
    @classmethod
    def _master_key_long_enough(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("MASTER_KEY must be at least 32 characters")
        return v

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def cors_origins(self) -> list[str]:
        if self.CORS_ORIGINS.strip():
            return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        return ["*"] if not self.is_production else []


@lru_cache
def get_settings() -> Settings:
    return Settings()


# ---------------------------------------------------------------------------------
# yaml config
# ---------------------------------------------------------------------------------

def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@lru_cache
def load_yaml(name: str) -> dict[str, Any]:
    """Load config/<name>.yaml (without extension)."""
    path = Path(get_settings().CONFIG_DIR) / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"config file not found: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def get_config(*names: str) -> dict[str, Any]:
    """
    Merge several yaml files (later files win). base is always the lowest priority.

        cfg = get_config("metrics")  ->  base.yaml + metrics.yaml
    """
    merged = dict(load_yaml("base"))
    for name in names:
        merged = _deep_merge(merged, load_yaml(name))
    return merged


def reset_config_cache() -> None:
    load_yaml.cache_clear()
    get_settings.cache_clear()
