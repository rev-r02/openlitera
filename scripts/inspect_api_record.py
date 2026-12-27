import json
import urllib.request

URL = "http://localhost:8000/api/v1/search?q=%E6%A1%9C&page_size=2"
with urllib.request.urlopen(URL, timeout=60) as r:
    d = json.load(r)

print("=== keys ответа ===")
print(list(d.keys()))
print("took_ms:", d["took_ms"], "total:", d["total"], "cached:", d.get("cached"))
print("\n=== facets ===")
for name, vals in d.get("facets", {}).items():
    print(f"  {name}: {[(v['value'], v['count']) for v in vals[:4]]}")
print("\n=== providers ===")
for p in d.get("providers", []):
    print(" ", p)
print("\n=== warnings ===", d.get("warnings"))

print("\n=== первая запись целиком ===")
if d["records"]:
    print(json.dumps(d["records"][0], ensure_ascii=False, indent=2)[:2200])

print("\n=== поля всех записей: record_type / material_type / availability ===")
for r in d["records"]:
    print(f"  {r['provider']:12} type={r['record_type']:14} mat={str(r['material_type'])[:18]:18} avail={r['availability']}")
