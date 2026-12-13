"""Как ведёт себя текст при стриминге: попадает ли JS-код в озвучку?"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_scene import strip_ops
from clicky_win.draw_js import JS_BLOCK_RE
from clicky_win.pointing import parse_response

# Стрим нарезками (как реальные дельты):
chunks = [
    "вот ракета — корпус, нос и сопло.\n\n```js\n",
    "const f = figure(420, 120, 440, 560);\n",
    "f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });\n",
    "f.cone({ r: 34, h: 70, at: [0, 170, 0] });\n",
    "say('готово');\n```",
]

accumulated = ""
for chunk in chunks:
    accumulated += chunk
    visible = parse_response(accumulated).spoken_text
    spoken = strip_ops(visible)
    closed = bool(JS_BLOCK_RE.search(accumulated))
    print(f"[+{len(chunk):3d}] блок закрыт: {closed}")
    print(f"  spoken: {spoken!r}")

print()
print("ИТОГ (полный):", strip_ops(parse_response(accumulated).spoken_text)[:120])
