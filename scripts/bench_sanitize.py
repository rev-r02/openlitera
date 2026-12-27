"""Замер стоимости bleach на страницу записей."""
import time

from app.domain.models import Record
from app.services import normalize as n

desc = "<p>本研究の目的は，アーギュメントにおける証拠の十分性に関する小学生の認識的理解について事例的に明らかにすることであった．</p>" * 3
recs = [Record(id=str(i), provider="ndl_search", title="T", description=desc) for i in range(20)]
N = 200

t0 = time.perf_counter()
for _ in range(N):
    for r in recs:
        n.sanitize_record(r)
per_page = (time.perf_counter() - t0) / N * 1000
print(f"sanitize_record на страницу из 20 записей с HTML: {per_page:.2f} мс")
print(f"на одну запись: {per_page / 20:.3f} мс")

plain = [
    Record(id=str(i), provider="p", title="T", description="обычный текст без разметки")
    for i in range(20)
]
t0 = time.perf_counter()
for _ in range(N):
    for r in plain:
        n.sanitize_record(r)
print(f"без разметки (guard '<' в value): {(time.perf_counter() - t0) / N * 1000:.3f} мс")
