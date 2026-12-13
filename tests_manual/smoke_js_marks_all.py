"""Все JS-функции PIECES_JS через build_scene: ни одна не должна падать."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win.draw_js import PIECES_JS
from clicky_win.draw_scene import build_scene

names = sorted(set(re.findall(r"function (\w+)", PIECES_JS)))
print("JS-функций:", len(names))

ARGS = {
    "circle": "30, 40, 100, 80", "rect": "10, 20, 200, 100",
    "frame": '10, 20, 200, 100, "подпись"', "ring": "10, 20, 200, 100",
    "arrow": '10, 10, 100, 100, "текст"', "connect": "10, 10, 100, 100",
    "line": "10, 10, 100, 100", "poly": "[[10,10],[100,10],[100,100]]",
    "dot": "50, 60", "point": '50, 60, "тут"', "target": '50, 60, "сюда"',
    "underline": "10, 20, 200", "strike": "10, 20, 200",
    "num": '50, 60, 1', "check": "50, 60", "cross": "50, 60",
    "cheer": "50, 60", "scroll": '50, 60, "вниз"',
    "label": '50, 60, "подпись"', "write": '50, 60, "текст"',
    "say": '"говорю"', "sticky": '50, 60, "заметка"',
    "paper": '50, 60, 500, 300', "receipt": '50, 60, "чек", ["а", "б"]',
    "clipping": '50, 60, 300, "заголовок", "текст"',
    "photo": '50, 60, 300, 200, "подпись"',
    "legend": '50, 60, [["а", 30], ["б", 70]]',
    "sources": '50, 60, ["источник"]',
    "bars": "50, 60, 300, 200, [10, 20, 30]",
    "graph": "50, 60, 300, 200, [10, 20, 30]",
    "timeline": '50, 60, 400, [["2020", "событие"]]',
    "button": '50, 60, "вопрос", { ask: "полный вопрос" }',
    "askNext": '["а?", "б?"]', "nextQuestions": '["а?", "б?"]',
    "spotlight": "10, 20, 200, 100",
    "figure": "60, 60, 300, 240", "scene3d": "60, 60, 300, 240",
}

bad = []
for name in names:
    arg = ARGS.get(name)
    if arg is None:
        continue  # служебные (map/array helpers) — не вызываем напрямую
    program = f"{name}({arg});"
    try:
        scene = build_scene(f"```js\n{program}\n```", (1568.0, 980.0))
        pieces = len(scene.pieces)
        print(f"ok   {name}({arg[:28]}…) — фигур {pieces}")
    except Exception as error:
        bad.append((name, str(error)[:100]))
        print(f"FAIL {name}: {str(error)[:100]}")

print()
if bad:
    print(f"ИТОГ: {len(bad)} падений: {[b[0] for b in bad]}")
    sys.exit(1)
print("ИТОГ: ни одного падения")
