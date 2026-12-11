"""Aplicación FastAPI.

    uvicorn miru.api.app:app --reload        → http://localhost:8000/docs
"""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text

from miru import __version__
from miru.api.routers import auth, items, products
from miru.api.security import RateLimiter
from miru.config import Settings, get_settings
from miru.db import get_engine
from miru.logging_setup import setup_logging

log = logging.getLogger("miru.api")


def create_app(*, settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(
        title="miru API",
        version=__version__,
        description="Sigue precios de productos a partir de links y compáralos entre tiendas.",
    )
    app.state.settings = settings
    app.state.engine = engine or get_engine()
    app.state.auth_limiter = RateLimiter(settings.auth_attempts_per_window)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,          # permite enviar la cookie de sesión
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    app.include_router(auth.router)
    app.include_router(items.router)
    app.include_router(products.router)

    @app.get("/health", tags=["sistema"], summary="Estado de la API y la base de datos")
    def health() -> dict:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": __version__}

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Error no controlado en %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Ocurrió un error inesperado"}, status_code=500)

    return app


app = create_app()
