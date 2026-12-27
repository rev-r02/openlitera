"""Поиск кнопок без обработчика в `visualization/src`.

Кнопка без `onClick` (и не submit) — верный признак декоративного элемента
из прототипа: она выглядит интерактивной, но ничего не делает. Неактивная
пагинация (`disabled`) в выдаче остаётся нормой.

    python3 scripts/find_dead_buttons.py
"""

import pathlib
import re

root = pathlib.Path("/tmp/koda-desktop-acXXuJ/visualization/src")

for path in sorted(root.glob("*.tsx")):
    src = path.read_text()
    for match in re.finditer(r"<button[^>]*>", src, re.S):
        tag = match.group(0)
        if "onClick" in tag or 'type="submit"' in tag:
            continue
        line = src[: match.start()].count("\n") + 1
        label = re.search(r'aria-label="([^"]*)"', tag)
        text = label.group(1) if label else " ".join(tag.split())[:70]
        print(f"{path.name}:{line}: {text}")
