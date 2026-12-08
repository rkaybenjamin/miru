"""Configuración centralizada. Todo sale de variables de entorno (o de .env)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", description="development | test | production")
    database_url: str = Field(
        default="postgresql+psycopg://miru:miru_dev@localhost:5432/miru",
        description="URL de SQLAlchemy hacia PostgreSQL",
    )
    log_level: str = Field(default="INFO")


@lru_cache
def get_settings() -> Settings:
    return Settings()
