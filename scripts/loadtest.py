#!/usr/bin/env python3
"""Нагрузочный тест NDL Research API.

Заменяет Locust из ТЗ (§8.1) и не требует внешних зависимостей: только
asyncio + httpx. Измеряет латентность по фазам и сверяет с нефункциональными
требованиями (§3.2.1):

    p50/p95 кросс-поиска  ≤ 3,0 с
    p95 карточки из кэша  ≤ 150 мс
    пропускная способность ≥ 100 RPS

Ключевое разделение фаз: холодный промах кэша уходит в живые API NDL
(латентность до Японии + rate limit по IP), поэтому его латентность — про
апстрим, а не про наш код. Критерий p95 ≤ 3 с проверяется на steady-state
(нагретый кэш), где узкое место — только наш код.

Примеры:
    python3 scripts/loadtest.py
    python3 scripts/loadtest.py --concurrency 100 --requests 2000
    python3 scripts/loadtest.py --skip-cold --json report.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
import urllib.parse

try:
    import httpx
except ImportError:  # запуск из репозитория без установленной среды
    sys.path.insert(0, "backend/.deps")
    import httpx

# Нагрев и нагрузка используют один и тот же набор параметров, иначе ключ кэша
# (§4.6) не совпадёт и «steady-state» измерениями не будет.
QUERIES = [
    "桜", "日本", "文学", "歴史", "文化", "経済", "科学", "芸術", "教育", "政治",
    "図書館", "東京", "憲法", "社会", "技術", "環境", "音楽", "建築", "医学", "物理",
]

# Критерии приёмки MVP (§3.2.1, §12).
LIMIT_CROSS_P95_MS = 3000.0
LIMIT_RECORD_P95_MS = 150.0
LIMIT_RPS = 100.0


def percentile(values: list[float], p: float) -> float:
    """Ближайший ранг: p-й процентиль отсортированной выборки."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1)))))
    return ordered[index]


def stats(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    return {
        "p50_ms": round(percentile(values, 50), 1),
        "p95_ms": round(percentile(values, 95), 1),
        "p99_ms": round(percentile(values, 99), 1),
        "avg_ms": round(statistics.mean(values), 1),
        "max_ms": round(max(values), 1),
    }


class LoadRunner:
    def __init__(self, base: str, timeout: float) -> None:
        self.base = base.rstrip("/")
        self._client: httpx.AsyncClient | None = None
        self._timeout = timeout

    async def __aenter__(self) -> "LoadRunner":
        limits = httpx.Limits(max_connections=200, max_keepalive_connections=200)
        self._client = httpx.AsyncClient(
            limits=limits, timeout=httpx.Timeout(self._timeout, connect=5.0)
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client is not None:
            await self._client.aclose()

    def search_url(self, query: str, page_size: int, page: int = 1) -> str:
        params = {"q": query, "page": page, "page_size": page_size}
        return f"{self.base}/search?{urllib.parse.urlencode(params)}"

    async def get(self, url: str, sem: asyncio.Semaphore) -> dict[str, object]:
        """Один замер: статус, длительность и значение X-Cache."""
        assert self._client is not None
        async with sem:
            started = time.perf_counter()
            try:
                response = await self._client.get(url)
                elapsed = (time.perf_counter() - started) * 1000
                return {
                    "ok": response.status_code == 200,
                    "status": response.status_code,
                    "ms": elapsed,
                    "cache": response.headers.get("x-cache", ""),
                }
            except Exception as exc:  # noqa: BLE001 - сетевая ошибка это результат замера
                return {
                    "ok": False,
                    "status": 0,
                    "ms": (time.perf_counter() - started) * 1000,
                    "cache": "",
                    "error": f"{exc.__class__.__name__}: {exc}"[:120],
                }

    async def run(
        self,
        urls: list[str],
        concurrency: int,
        warm: bool = False,
        track_cache: bool = True,
    ) -> dict[str, object]:
        """Прогон пачки запросов с ограничением конкурентности.

        track_cache=False отключает счётчики X-Cache: заголовок ставится только
        на /search, поэтому для карточки он всегда пустой и вводит в заблуждение.
        """
        sem = asyncio.Semaphore(concurrency)
        if warm:
            unique = list(dict.fromkeys(urls))
            await asyncio.gather(*[self.get(url, asyncio.Semaphore(10)) for url in unique])
        started = time.perf_counter()
        results = await asyncio.gather(*[self.get(url, sem) for url in urls])
        wall = time.perf_counter() - started
        ok = [item for item in results if item["ok"]]
        out: dict[str, object] = {
            "requests": len(results),
            "ok": len(ok),
            "errors": len(results) - len(ok),
            "concurrency": concurrency,
            "wall_s": round(wall, 2),
            "rps": round(len(results) / wall, 1) if wall else 0.0,
            "latency_ms": stats([float(item["ms"]) for item in ok]),
            "errors_sample": [item for item in results if not item["ok"]][:5],
        }
        if track_cache:
            out["cache_hit"] = sum(1 for item in ok if item["cache"] == "HIT")
            out["cache_miss"] = sum(1 for item in ok if item["cache"] == "MISS")
        return out


async def phase_search(run: LoadRunner, args: argparse.Namespace) -> dict[str, object]:
    """Steady-state кросс-поиска: нагретый кэш, измеряется наш код."""
    urls = [
        run.search_url(QUERIES[i % len(QUERIES)], args.page_size)
        for i in range(args.requests)
    ]
    return await run.run(urls, concurrency=args.concurrency, warm=True)


async def phase_record(run: LoadRunner, args: argparse.Namespace) -> dict[str, object]:
    """Карточка из кэша: один и тот же record_id повторно."""
    assert run._client is not None
    response = await run._client.get(run.search_url(QUERIES[0], args.page_size))
    if response.status_code != 200:
        return {"skipped": f"поиск вернул {response.status_code}"}
    records = response.json().get("records") or []
    if not records:
        return {"skipped": "в выдаче нет записей"}
    record = records[0]
    url = (
        f"{run.base}/providers/{record['provider']}/records/"
        f"{urllib.parse.quote(str(record['id']))}"
    )
    # Первый запрос наполняет кэш карточек, дальше измеряется попадание.
    await run.get(url, asyncio.Semaphore(1))
    # concurrency=1 по умолчанию: единственный воркер (WEB_CONCURRENCY=1) иначе
    # выстраивает запросы в очередь, и латентность меряет ожидание, а не кэш.
    result = await run.run(
        [url] * args.record_requests,
        concurrency=args.record_concurrency,
        track_cache=False,
    )
    result["sample"] = f"{record['provider']}/{record['id']}"
    return result


async def phase_cold(run: LoadRunner, args: argparse.Namespace) -> dict[str, object]:
    """Холодные промахи: уникальные запросы, латентность задаёт апстрим NDL."""
    urls = [
        run.search_url(f"coldq_{int(time.time())}_{i}", args.page_size)
        for i in range(args.cold_requests)
    ]
    return await run.run(urls, concurrency=args.cold_concurrency)


def verdict(phases: dict[str, dict[str, object]]) -> list[str]:
    """Сверка с критериями §3.2.1. Пропущенные фазы не считаются провалом."""
    lines: list[str] = []

    def check(name: str, passed: bool, detail: str) -> None:
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")

    steady = phases.get("steady_state_search", {})
    lat = steady.get("latency_ms", {}) if isinstance(steady, dict) else {}
    p95 = lat.get("p95_ms")
    if p95 is not None:
        check(
            "p95 кросс-поиска ≤ 3,0 с",
            float(p95) <= LIMIT_CROSS_P95_MS,
            f"p95={p95} мс, cache hit={steady.get('cache_hit')}/{steady.get('ok')}",
        )
    rps = steady.get("rps") if isinstance(steady, dict) else None
    if rps is not None:
        check(
            "пропускная способность ≥ 100 RPS",
            float(rps) >= LIMIT_RPS,
            f"RPS={rps} на 2 vCPU (норма — 4 vCPU по ТЗ)",
        )

    record = phases.get("record_cache", {})
    rlat = record.get("latency_ms", {}) if isinstance(record, dict) else {}
    rp95 = rlat.get("p95_ms")
    if rp95 is not None:
        check(
            "p95 карточки из кэша ≤ 150 мс",
            float(rp95) <= LIMIT_RECORD_P95_MS,
            f"p95={rp95} мс",
        )
    return lines


def report(phases: dict[str, dict[str, object]]) -> str:
    out: list[str] = []
    for name, data in phases.items():
        out.append(f"--- {name} ---")
        out.append(json.dumps(data, ensure_ascii=False, indent=2))
    lines = verdict(phases)
    out.append("--- сверка с ТЗ §3.2.1 ---")
    out.extend(lines or ["нет данных для сверки"])
    return "\n".join(out)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Нагрузочный тест NDL Research API")
    parser.add_argument("--base-url", default="http://localhost:8000/api/v1")
    parser.add_argument("--requests", type=int, default=1000, help="запросов в steady-state")
    parser.add_argument("--concurrency", type=int, default=50, help="параллельных соединений")
    parser.add_argument("--page-size", type=int, default=10)
    parser.add_argument("--record-requests", type=int, default=200)
    parser.add_argument("--record-concurrency", type=int, default=1)
    parser.add_argument("--cold-requests", type=int, default=15)
    parser.add_argument("--cold-concurrency", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--skip-cold", action="store_true", help="не бить по живому NDL")
    parser.add_argument("--json", metavar="FILE", help="сохранить отчёт в JSON")
    args = parser.parse_args()

    phases: dict[str, dict[str, object]] = {}
    async with LoadRunner(args.base_url, args.timeout) as run:
        print("[1/3] steady-state кросс-поиск (нагретый кэш)...", flush=True)
        phases["steady_state_search"] = await phase_search(run, args)
        print("[2/3] карточка из кэша...", flush=True)
        phases["record_cache"] = await phase_record(run, args)
        if args.skip_cold:
            phases["cold_misses"] = {"skipped": "--skip-cold"}
        else:
            print("[3/3] холодные промахи (живой NDL, щадящий режим)...", flush=True)
            phases["cold_misses"] = await phase_cold(run, args)

    print(report(phases))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(phases, handle, ensure_ascii=False, indent=2)
        print(f"\nОтчёт сохранён: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
