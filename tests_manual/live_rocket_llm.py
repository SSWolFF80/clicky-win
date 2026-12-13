"""Живой тест: промпт → LLM → JS-программа → рендер ракеты.

Проверяет ВЕСЬ путь: системный промпт из prompts.py, реальный ответ
модели Qwen3.8 на «нарисуй ракету», извлечение ```js-блока, исполнение
в QJSEngine и пиксельный рендер.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win.prompts import SYSTEM_PROMPT
from clicky_win.draw_scene import build_scene, strip_ops
from clicky_win.overlay import ClickyOverlay

BASE_URL = "http://10.10.90.101:8000/v1"


def main() -> int:
    import json
    import urllib.request

    request = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps({
            "model": "Qwen3.8",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content":
                    "нарисуй ракету (экран 1280 на 800)"},
            ],
            "temperature": 0.3,
            "max_tokens": 1500,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        answer = json.loads(response.read().decode("utf-8"))[
            "choices"][0]["message"]["content"]

    print("=== ответ модели (первые 500 знаков) ===")
    print(answer[:500])
    print("...")

    from clicky_win.draw_js import extract_program

    program = extract_program(answer)
    print()
    print("JS-блок найден:", bool(program))
    if program:
        print("=== программа ===")
        print(program[:600])

    spoken = strip_ops(answer)
    print()
    print("озвучка:", spoken[:120])

    scene = build_scene(answer, (1280.0, 800.0))
    print("фигур:", [(p.pid, p.role, len(p.prims)) for p in scene.pieces])
    figures = [p for p in scene.pieces if p.role == "figure"]
    assert figures, "модель не нарисовала ракету"

    prims = []
    for piece in scene.pieces + scene.labels:
        for prim in piece.prims:
            prims.append(prim)

    class _FakeOverlay:
        _paint_prim = ClickyOverlay._paint_prim

        def __init__(self):
            from types import SimpleNamespace

            self.app_config = SimpleNamespace(
                ui=SimpleNamespace(draw_animations=True))

    fake = _FakeOverlay()
    img = QImage(1280, 800, QImage.Format.Format_ARGB32)
    img.fill(QColor("#20242B"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for prim in prims:
        fake._paint_prim(painter, prim, QPointF(0, 0), 1.0)
    painter.end()
    out = Path(__file__).resolve().parent / "out" / "rocket_live.png"
    out.parent.mkdir(exist_ok=True)
    img.save(str(out))
    print(f"PNG: {out}")

    # пиксельная проверка
    body = 0
    total = 0
    for yy in range(120, 680, 6):
        for xx in range(420, 860, 6):
            total += 1
            if img.pixelColor(xx, yy).name().upper() not in ("#20242B",):
                body += 1
    share = body / max(1, total)
    print(f"покрытие области сцены: {share:.0%}")
    assert share > 0.10, "ракета не закрасила достаточную площадь"

    print("=== живой тест ракеты OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
