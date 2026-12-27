"""Замер CPU-потребления контейнера при известном числе запросов.

Позволяет экстраполировать пропускную способность на норму ТЗ (4 vCPU),
когда стенд ограничен 2 vCPU и клиент делит CPU с сервером.
"""
import asyncio
import json
import sys
import time
import urllib.parse

sys.path.insert(0, "backend/.deps")
import httpx

BASE = "http://localhost:8000/api/v1"
CONTAINER = "koda-desktop-acxxuj-api-1"
QS = ["桜", "日本", "文学", "歴史", "文化", "経済", "科学", "芸術", "教育", "政治"]
PS = 10


def cpu_usec() -> int:
    out = subprocess_run(["docker", "exec", CONTAINER, "cat", "/sys/fs/cgroup/cpu.stat"])
    for line in out.decode().splitlines():
        if line.startswith("usage_usec"):
            return int(line.split()[1])
    raise RuntimeError("usage_usec not found")


def subprocess_run(cmd):
    import subprocess

    return subprocess.run(cmd, capture_output=True, check=True).stdout


def url(q):
    return f"{BASE}/search?q={urllib.parse.quote(q)}&page=1&page_size={PS}"


async def main():
    import resource

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    conc = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    lim = httpx.Limits(max_connections=100, max_keepalive_connections=100)
    async with httpx.AsyncClient(limits=lim, timeout=httpx.Timeout(30, connect=5)) as c:
        sem = asyncio.Semaphore(10)
        await asyncio.gather(*[c.get(url(q)) for q in QS])  # warm
        await asyncio.sleep(0.5)
        before = cpu_usec()
        ru0 = resource.getrusage(resource.RUSAGE_SELF)
        t0 = time.perf_counter()
        results = await asyncio.gather(
            *[c.get(url(QS[i % len(QS)]), ) for i in range(n)],
            return_exceptions=True,
        )
        wall = time.perf_counter() - t0
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        await asyncio.sleep(0.3)
        after = cpu_usec()
    ok = sum(1 for r in results if getattr(r, "status_code", 0) == 200)
    cpu_ms = (after - before) / 1000
    client_ms = (ru1.ru_utime - ru0.ru_utime + ru1.ru_stime - ru0.ru_stime) * 1000
    print(json.dumps({
        "requests": n,
        "ok": ok,
        "concurrency": conc,
        "wall_s": round(wall, 2),
        "client_rps": round(n / wall, 1),
        "server_cpu_ms": round(cpu_ms, 1),
        "server_cpu_ms_per_request": round(cpu_ms / n, 2),
        "server_cores_used": round(cpu_ms / 1000 / wall, 2),
        "client_cpu_ms": round(client_ms, 1),
        "client_cores_used": round(client_ms / 1000 / wall, 2),
        "total_cores_used": round((cpu_ms + client_ms) / 1000 / wall, 2),
        "ceiling_1_core_rps": round(1000 / (cpu_ms / n), 1),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
