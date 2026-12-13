"""Скилл рисовалки приходит с сервера (BrainPromptContext с api.heyclicky.com),
но у нас есть сам clicky-draw-pieces.js + engine: API и поведение определены
в них. Наша задача — перенести API ТОЧНО (функции, параметры, эффекты).

Проверим какие функции pieces НЕТ у нас в draw_js.py PIECES_JS."""

import re
from pathlib import Path

ORIG = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app\Assets"
            r"\Engine\clicky-draw-pieces.js")
ours = Path(r"C:\claude\rus_sing\clicky-win\clicky_win\draw_js.py")

orig = ORIG.read_text(encoding="utf-8")
ours_text = ours.read_text(encoding="utf-8")

# верхнеуровневые определения оригинала
orig_defs = set(re.findall(r"^const (\w+) =", orig, re.MULTILINE))
# API-функции оригинала (без __-привата)
orig_api = sorted(n for n in orig_defs if not n.startswith("__"))

missing = []
for name in orig_api:
    if name not in ours_text:
        missing.append(name)

print("оригинал API:", len(orig_api))
print("нет у нас:", missing)
