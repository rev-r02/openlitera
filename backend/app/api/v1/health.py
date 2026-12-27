from fastapi import APIRouter, Request

health_router = APIRouter(tags=["health"])


@health_router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@health_router.get("/ready")
async def ready(request: Request) -> dict:
    registry = request.app.state.registry
    results = []
    for provider in registry:
        try:
            ok = await provider.health()
        except Exception:
            ok = False
        results.append({"provider": provider.capabilities.id, "ready": ok})
    return {"status": "ok", "providers": results}
