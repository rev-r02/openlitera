from fastapi import FastAPI

from app.api.v1.admin import admin_router
from app.api.v1.endpoints import search_router
from app.api.v1.health import health_router


def include_api_routes(app: FastAPI, prefix: str = "/api/v1") -> None:
    app.include_router(search_router, prefix=prefix)
    app.include_router(admin_router, prefix=prefix)
    app.include_router(health_router)
