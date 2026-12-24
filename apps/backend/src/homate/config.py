from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).parents[4] / ".env", extra="ignore", hide_input_in_errors=True)
    app_name: str = "HomeMate"
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://homate:homate_local@127.0.0.1:5432/homate"
    jwt_secret: str = Field(default="homate-development-change-this-secret-before-production", min_length=32)
    jwt_access_minutes: int = 15
    jwt_refresh_days: int = 7
    jwt_cookie_name: str = "homate_refresh"
    ws_heartbeat_seconds: int = 30
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    weather_api_key: str = ""
    speech_credential_key: str = ""
    llm_provider: Literal['openai', 'openrouter'] = 'openai'
    openai_api_key: SecretStr = SecretStr('')
    openai_model_name: str = 'gpt-4o-mini'
    openrouter_api_key: SecretStr = SecretStr('')
    openrouter_model_name: str = 'openai/gpt-4o-mini'
    local_tts_url: str = "http://127.0.0.1:9020"
    rag_internal_url: str = "http://127.0.0.1:9030"
    ai_internal_url: str = "http://127.0.0.1:8010"
    pin_attempt_limit: int = Field(default=5, ge=1, le=100)
    pin_attempt_window_seconds: int = Field(default=900, ge=30, le=86400)
    demo_seed_on_start: bool = False
    weather_lat: float = 21.028
    weather_lon: float = 105.804
    weather_ttl_seconds: int = 600
    occupancy_vacant_minutes: int = 30
    occupancy_cooldown_minutes: int = 30
    occupancy_watchdog_interval_seconds: int = 15
    energy_sampler_interval_seconds: int = 60
    mqtt_host: str = ""
    mqtt_port: int = Field(default=1883, ge=1, le=65535)
    mqtt_command_timeout_seconds: float = Field(default=5, ge=0.2, le=30)

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.app_env == "production" and self.jwt_secret.startswith("homate-development-"):
            raise ValueError("Set a private JWT_SECRET for production")
        if self.app_env == "production":
            if not self.speech_credential_key:
                raise ValueError("Set a persistent SPEECH_CREDENTIAL_KEY for production")
            from cryptography.fernet import Fernet
            Fernet(self.speech_credential_key.encode())
            origins = self.cors_origins.split(",")
            if any(not origin.startswith("https://") or "*" in origin for origin in origins):
                raise ValueError("Production CORS_ORIGINS must list explicit HTTPS origins")
        if not self.database_url.startswith("postgresql"):
            raise ValueError("DATABASE_URL must point to PostgreSQL")
        return self


@lru_cache
def get_settings():
    return Settings()
