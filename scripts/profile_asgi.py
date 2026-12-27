#!/usr/bin/env python3
"""cProfile горячего пути кэша через ASGI-транспорт (без сети и внешнего клиента).

Показывает, куда уходит CPU на cache-hit запросе /api/v1/search.
"""
import asyncio
import cProfile
import io
import pstats
import sys

sys.path.insert(0, "backend/.deps")
sys.path.insert(0, "backend")

import httpx  # noqa: E402

from app.main import create_app  # noqa: E402

PATH = "/api/v1/search?q=%E6%A1%9C&page=1&page_size=10"
N = 200


async def main() -> None:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Прогрев: первый запрос идёт в живой NDL и наполняет кэш.
            warm = await client.get(PATH)
            print(f"warm: {warm.status_code} X-Cache={warm.headers.get('x-cache')}")
            hit = await client.get(PATH)
            print(f"hit : {hit.status_code} X-Cache={hit.headers.get('x-cache')}")
            if hit.headers.get("x-cache") != "HIT":
                print("кэш не попал — профиль будет по холодному пути")

            profiler = cProfile.Profile()
            profiler.enable()
            for _ in range(N):
                response = await client.get(PATH)
                assert response.status_code == 200, response.status_code
            profiler.disable()

            stream = io.StringIO()
            stats = pstats.Stats(profiler, stream=stream)
            stats.sort_stats("tottime")
            stats.print_stats(28)
            print(stream.getvalue())


if __name__ == "__main__":
    asyncio.run(main())
