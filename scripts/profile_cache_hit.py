#!/usr/bin/env python3
"""Профиль горячего пути кэша: сколько стоит ревалидация Pydantic."""
import asyncio
import json
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, "backend/.deps")
sys.path.insert(0, "backend")

BASE = "http://localhost:8000/api/v1"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.read()


def main() -> int:
    url = f"{BASE}/search?q={urllib.parse.quote('桜')}&page=1&page_size=10"
    raw = fetch(url)  # прогрев
    raw = fetch(url)
    print(f"размер ответа: {len(raw)/1024:.1f} КБ")

    from app.domain.models import SearchResponse

    model = SearchResponse.model_validate_json(raw)
    print(f"записей в ответе: {len(model.records)}, фасетов: {len(model.facets)}, "
          f"статусов: {len(model.providers)}")

    N = 300
    t0 = time.perf_counter()
    for _ in range(N):
        SearchResponse.model_validate_json(raw)
    validate = (time.perf_counter() - t0) / N * 1000

    t0 = time.perf_counter()
    for _ in range(N):
        model.model_dump_json()
    dump = (time.perf_counter() - t0) / N * 1000

    # Что делает FastAPI при response_model: сериализация уже валидированной модели.
    t0 = time.perf_counter()
    for _ in range(N):
        SearchResponse.model_validate(model)
    revalidate = (time.perf_counter() - t0) / N * 1000

    print(f"model_validate_json(bytes) : {validate:.2f} мс")
    print(f"model_dump_json()          : {dump:.2f} мс")
    print(f"model_validate(model)      : {revalidate:.2f} мс")
    print(f"иттого на cache-hit (сейчас): {validate + revalidate:.2f} мс чистого CPU")
    print(f"потенциал (сырые байты)     : ~0 мс")

    # Проксимальная оценка пропускной способности одного ядра.
    cpu = validate + revalidate
    print(f"\nодин воркер, только CPU на валидацию: {1000/cpu:.0f} rps/ядро")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
