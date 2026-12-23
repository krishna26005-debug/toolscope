"""Settings from environment / local .env. Secrets are SecretStr and never printed."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_max_calls_per_run: int = 5
    gemini_max_calls_per_day: int = 40
    gemini_timeout_s: float = 30.0
    gemini_max_retries: int = 1
    gemini_min_interval_s: float = 0.0   # minimum gap between live requests (avoids per-minute rate limits); 0 = off
    gemini_max_output_tokens: int = 1024
    toolscope_max_tool_calls: int = 8
    toolscope_max_run_seconds: float = 120.0
    toolscope_api_token: SecretStr | None = None
    toolscope_users: SecretStr | None = None            # JSON of named users, see api/auth.py
    toolscope_allow_self_approval: bool = False
    toolscope_max_concurrent_runs: int = 4
    toolscope_eligibility_guard: bool = False           # calculate_refund 1.1.0: optional order_id, refuses ineligible orders
    toolscope_public_demo: bool = False
    toolscope_allow_live: bool = False
    toolscope_data_dir: Path = ROOT / "data"
    toolscope_db_url: str = f"sqlite:///{(ROOT / 'data' / 'toolscope.db').as_posix()}"
    toolscope_max_task_chars: int = 2000
    toolscope_rate_limit_per_min: int = 20

    @property
    def gemini_configured(self) -> bool:
        k = self.gemini_api_key.get_secret_value() if self.gemini_api_key else ""
        return bool(k and k != "your_key_here" and self.gemini_model and self.gemini_model != "your_configured_model")

    def public_summary(self) -> dict:
        """Safe to show in UI/API: never includes secret values."""
        return {
            "gemini_key_configured": bool(self.gemini_api_key and self.gemini_api_key.get_secret_value() not in ("", "your_key_here")),
            "gemini_model": self.gemini_model,
            "public_demo": self.toolscope_public_demo,
            "live_allowed": self.toolscope_allow_live and not self.toolscope_public_demo,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
