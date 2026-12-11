"""Configuración centralizada. Todo sale de variables de entorno (o de .env)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", description="development | test | production")
    database_url: str = Field(
        default="postgresql+psycopg://miru:miru_dev@localhost:5432/miru",
        description="URL de SQLAlchemy hacia PostgreSQL",
    )
    log_level: str = Field(default="INFO")

    # ── Ingesta ────────────────────────────────────────────────────────
    fetch_user_agent: str = Field(default=CHROME_UA)
    fetch_timeout_seconds: float = Field(default=20.0, gt=0)
    fetch_max_bytes: int = Field(default=5_000_000, gt=0, description="Tamaño máximo de una página")
    # Pausa entre dos páginas de la misma tienda
    fetch_per_domain_delay_seconds: float = Field(default=2.0, ge=0)
    fetch_workers: int = Field(default=4, ge=1, description="Tiendas que se descargan en paralelo")
    run_batch_size: int = Field(default=50, ge=1, description="Máximo de publicaciones por ejecución")
    run_lease_minutes: int = Field(default=15, ge=1)
    max_consecutive_failures: int = Field(default=5, ge=1)
    # 403/429 seguidos antes de marcar la publicación como bloqueada
    blocked_after_failures: int = Field(default=2, ge=1)
    # Solo para tests: aceptar links a 127.0.0.1 / localhost
    allow_private_urls: bool = False

    # ── API ────────────────────────────────────────────────────────────
    # Orígenes del frontend autorizados (separados por coma en la variable de entorno)
    cors_origins: str = "http://localhost:3000"
    # En producción (HTTPS) debe ser true: la cookie solo viaja cifrada
    cookie_secure: bool = False
    session_days: int = Field(default=30, ge=1)
    max_links_per_user: int = Field(default=30, ge=1)
    # Minutos mínimos entre dos "revisar ahora" del mismo producto
    manual_check_cooldown_minutes: int = Field(default=10, ge=0)
    # Intentos de login/registro por IP en una ventana de 15 minutos
    auth_attempts_per_window: int = Field(default=10, ge=1)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
