#!/usr/bin/env python3
"""Проверка целостности админских эндпоинтов при WEB_CONCURRENCY > 1.

InMemoryJobStore живёт в памяти процесса, поэтому при нескольких воркерах
задание, созданное одним процессом, может быть не видно другому.
"""
import json
import sys
import urllib.request

BASE = "http://localhost:8000/api/v1"


def call(method: str, path: str) -> tuple[int, object]:
    req = urllib.request.Request(BASE + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode()
            try:
                return resp.status, json.loads(body)
            except json.JSONDecodeError:
                return resp.status, body[:200]
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:200]


def main() -> int:
    status, job = call("POST", "/harvest/jobs?from_=2024-01-01&until=2024-01-02&start=false")
    print(f"POST /harvest/jobs -> {status}")
    if not isinstance(job, dict):
        print("  тело:", job)
        return 1
    job_id = job.get("job_id")
    print(f"  id={job_id} status={job.get("status")}")

    counts = []
    for i in range(12):
        st, listing = call("GET", "/harvest/jobs")
        n = len(listing) if isinstance(listing, list) else -1
        counts.append(n)
        ids = [x.get("job_id") for x in listing] if isinstance(listing, list) else []
        visible = job_id in ids
        print(f"  GET #{i+1}: jobs={n} наша_запись_видна={visible}")

    st, single = call("GET", f"/harvest/jobs/{job_id}")
    print(f"GET /harvest/jobs/{job_id} -> {st}")

    st, cancel = call("POST", f"/harvest/jobs/{job_id}/cancel")
    print(f"POST cancel -> {st} {str(cancel)[:120]}")

    seen = len(set(counts))
    if seen > 1:
        print("\nВЫВОД: список заданий РАЗЛИЧАЕТСЯ между запросами -> "
              "in-memory стор не переживает несколько воркеров.")
        return 2
    print("\nВЫВОД: список заданий стабилен.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
