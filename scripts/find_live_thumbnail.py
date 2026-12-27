"""Поиск живой обложки для замера p95 прокси (ТЗ §3.2.1, ≤200 мс из кэша)."""
import json
import subprocess
import sys
import urllib.parse
import urllib.request

BASE = "http://localhost:8000/api/v1"
QUERIES = ["化学", "漢文", "数学", "地理", "音楽", "物理", "生物", "国語"]


def search(q):
    url = f"{BASE}/search?" + urllib.parse.urlencode(
        {"q": q, "providers": "ndl_search", "page_size": 50}
    )
    with urllib.request.urlopen(url, timeout=40) as r:
        return json.load(r)


def probe(url):
    """Код ответа источника напрямую (IPv4), с нужным Referer."""
    res = subprocess.run(
        ["curl", "-4", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
         "--max-time", "12", url, "-H", "Referer: https://ndlsearch.ndl.go.jp/"],
        capture_output=True, text=True,
    )
    return res.stdout.strip()


def main():
    seen = []
    for q in QUERIES:
        try:
            data = search(q)
        except Exception as exc:
            print(f"  {q}: {exc}")
            continue
        for rec in data.get("records", []):
            t = rec.get("thumbnail_url")
            if t and t not in seen:
                seen.append(t)
    print(f"уникальных обложек: {len(seen)}")
    live = []
    for u in seen[:15]:
        code = probe(u)
        print(f"  {code} {u}")
        if code == "200":
            live.append(u)
    print(f"\nживых (200): {len(live)}")
    for u in live:
        print("LIVE", u)


if __name__ == "__main__":
    main()
