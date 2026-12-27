import json, re

d = json.load(open("/tmp/sanit.json"))
recs = d.get("records", [])
with_desc = [r for r in recs if r.get("description")]
print(f"записей: {len(recs)}, с описанием: {len(with_desc)}")
danger = 0
for r in with_desc:
    desc = r["description"]
    if re.search(r"<script|onerror|onload|javascript:|<iframe|<img", desc, re.I):
        danger += 1
        print("ОПАСНО:", repr(desc[:160]))
tags = set()
for r in with_desc:
    tags.update(re.findall(r"<\s*/?\s*([a-zA-Z][a-zA-Z0-9]*)", r["description"]))
print("остались теги:", sorted(tags) if tags else "нет")
print("опасных конструкций:", danger)
if with_desc:
    print("пример:", repr(with_desc[0]["description"][:180]))
