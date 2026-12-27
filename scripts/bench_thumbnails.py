"""Замер p95 прокси обложки из кэша (ТЗ §3.2.1, норма ≤200 мс).

Целевой хост временно добавлен в allowlist (NDL_THUMBNAIL_ALLOWED_HOSTS),
потому что штатные хосты NDL отдают 403/404 на живых pid.
"""
import asyncio
import statistics
import sys
import time
import urllib.parse

sys.path.insert(0, "backend/.deps")
import httpx

BASE = "http://localhost:8011/api/v1"
URLS = [
    "https://da.dl.itc.u-tokyo.ac.jp/portal/sites/default/files/styles/large/public/images/assets/kuroki/c27e0ce7-792d-4154-a95c-5b2fc4582fc6_5.jpg?itok=v5-sbV33",
    "https://da.dl.itc.u-tokyo.ac.jp/portal/sites/default/files/styles/large/public/images/assets/kuroki/7b94eb48-ea8e-4c33-a9d1-86e6828fce82_5.jpg?itok=enhyBuYm",
    "https://da.dl.itc.u-tokyo.ac.jp/portal/sites/default/files/styles/large/public/images/assets/kuroki/62e86f56-b13c-464e-8f1f-7325b7847374_5.jpg?itok=7GbI1KiL",
]


def pct(arr, p):
    if not arr:
        return 0
    s = sorted(arr)
    return s[max(0, min(len(s) - 1, int(round(p / 100 * (len(s) - 1)))))]


async def one(client, enc, sem):
    async with sem:
        t0 = time.perf_counter()
        r = await client.get(f"{BASE}/thumbnails?url={enc}")
        return r.status_code, (time.perf_counter() - t0) * 1000, len(r.content)


async def main():
    enc = [urllib.parse.quote(u, safe="") for u in URLS]
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5)) as c:
        # Холодный путь (реальная загрузка источника)
        cold = []
        for e in enc:
            st, ms, size = await one(c, e, asyncio.Semaphore(1))
            cold.append((st, ms, size))
            print(f"cold: {st} {ms:.0f} ms {size} b")

        # Тёплый путь: повторные запросы тех же URL
        sem = asyncio.Semaphore(5)
        tasks = [one(c, enc[i % len(enc)], sem) for i in range(200)]
        warm = await asyncio.gather(*tasks)
        ok = [w for w in warm if w[0] == 200]
        lats = [w[1] for w in ok]
        print(f"\nwarm cache: N={len(warm)} ok={len(ok)}")
        print(f"p50={pct(lats,50):.1f}ms p95={pct(lats,95):.1f}ms "
              f"p99={pct(lats,99):.1f}ms max={max(lats):.1f}ms")

        # Последовательно (без очереди на одном воркере) — честная латентность
        seq = []
        for _ in range(100):
            for e in enc:
                st, ms, _ = await one(c, e, asyncio.Semaphore(1))
                if st == 200:
                    seq.append(ms)
        print(f"sequential: N={len(seq)} p50={pct(seq,50):.1f}ms "
              f"p95={pct(seq,95):.1f}ms p99={pct(seq,99):.1f}ms max={max(seq):.1f}ms")


if __name__ == "__main__":
    asyncio.run(main())
