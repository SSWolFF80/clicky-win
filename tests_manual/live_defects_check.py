"""Live: три дефектных запроса через настоящую модель → программа+сцена.

Лягушка / поршень / круговорот в природе. Проверяем, что модель теперь:
- лягушку рисует blob-ом с balls/sticks (не одной сферой);
- поршень — несколько частей (tube+torus+cyl+arrow), не голый цилиндр;
- круговорот — рисунок вообще есть (paper/arrow/num), не только текст;
- в ответах есть подписи label и askNext/button пилюли.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win.config import load_config
from clicky_win.llm_client import LocalChatClient
from clicky_win.prompts import SYSTEM_PROMPT
from clicky_win.draw_js import extract_program
from clicky_win.draw_scene import build_scene

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.json"
config = load_config(CONFIG_PATH)
client = LocalChatClient(config)

QUESTIONS = [
    ("frog", "нарисуй лягушку"),
    ("piston", "нарисуй поршень и объясни как он работает"),
    ("cycle", "расскажи про круговорот воды в природе"),
]

results = {}
programs = {}
for name, question in QUESTIONS:
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question}]
    reply = client.complete(messages, config.llm.model,
                            max_tokens=2000)
    answer = reply.get("content") or ""
    program = extract_program(answer)
    programs[name] = program or ""
    entry = {"answer_len": len(answer), "has_program": bool(program)}
    if program:
        scene = build_scene(f"```js\n{program}\n```", (1920.0, 1080.0))
        entry["pieces"] = len(scene.pieces) + len(scene.labels)
        entry["has_blob"] = "blob" in program
        entry["has_balls"] = "balls" in program
        entry["labels"] = program.count("f.label(")
        entry["asknext"] = "askNext(" in program or "button(" in program
        entry["parts_kinds"] = sorted(set(
            w for w in ("tube", "torus", "cyl(", "box(", "arrow", "paper",
                        "num(", "blob", "sphere")
            if w in program))
    results[name] = entry
    print(f"{name}: программа={entry['has_program']}, "
          f"фигур={entry.get('pieces', 0)}, blob={entry.get('has_blob')}, "
          f"balls={entry.get('has_balls')}, подписей={entry.get('labels', 0)}, "
          f"пилюли={entry.get('asknext')}, части={entry.get('parts_kinds')}")

fails = 0
if not results["frog"].get("has_program"):
    print("FAIL: лягушка без программы"); fails += 1
elif not (results["frog"].get("has_blob") or results["frog"].get("has_balls")):
    print("FAIL: лягушка не blob-ом"); fails += 1
if not results["piston"].get("has_program"):
    print("FAIL: поршень без программы"); fails += 1
else:
    kinds = results["piston"].get("parts_kinds", [])
    if len([k for k in kinds if k != "paper"]) < 3:
        print(f"FAIL: поршень из {kinds} — слишком мало частей"); fails += 1
if not results["cycle"].get("has_program"):
    print("FAIL: круговорот без программы"); fails += 1
else:
    kinds = results["cycle"].get("parts_kinds", [])
    if "paper" not in kinds and "arrow" not in kinds:
        print(f"FAIL: круговорот без paper/arrow ({kinds})"); fails += 1
if not any(r.get("asknext") for r in results.values()):
    print("FAIL: ни одной пилюли продолжения"); fails += 1

print()
print("ИТОГ:", "FAIL" if fails else "все три дефекта исправлены")

# PNG рендер ответов модели — визуальное доказательство
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QFont, QImage, QPainter

OUT = Path(__file__).resolve().parent / "proof"
OUT.mkdir(exist_ok=True)
for name, program in programs.items():
    if not program:
        continue
    scene = build_scene(f"```js\n{program}\n```", (1920.0, 1080.0))
    image = QImage(1920, 1080, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFF10141C)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for piece in scene.pieces + scene.labels:
        for prim in piece.prims:
            if prim.kind == "poly" and prim.fill:
                painter.setPen(QColor(prim.fill))
                pts = [QPointF(x, y) for x, y in prim.pts]
                if len(pts) >= 3:
                    painter.drawPolygon(pts)
            elif prim.kind == "text":
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Segoe UI", 12))
                painter.drawText(int(prim.pts[0][0]), int(prim.pts[0][1]),
                                 prim.text or "")
    painter.end()
    image.save(str(OUT / f"live_{name}.png"))
    print(f"live_{name}.png сохранён")

sys.exit(1 if fails else 0)
