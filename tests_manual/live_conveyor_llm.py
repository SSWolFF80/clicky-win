"""Живой тест 2: диаграмма-конвейер → рендер (доказательная картинка)."""

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win import draw_pieces as dp
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay
from clicky_win.prompts import SYSTEM_PROMPT


def main() -> int:
    request = urllib.request.Request(
        "http://10.10.90.101:8000/v1/chat/completions",
        data=json.dumps({
            "model": "Qwen3.8",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content":
                    "объясни, как устроен конвейер сборки на заводе "
                    "(экран 1280 на 800)"},
            ],
            "temperature": 0.3,
            "max_tokens": 1500,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=180) as response:
        answer = json.loads(response.read().decode("utf-8"))[
            "choices"][0]["message"]["content"]

    scene = build_scene(answer, (1280.0, 800.0))
    prims = []
    for piece in scene.pieces + scene.labels:
        for prim in piece.prims:
            prims.append(prim)

    class _FakeOverlay:
        _paint_prim = ClickyOverlay._paint_prim
        _paint_prim_arrowhead = ClickyOverlay._paint_prim_arrowhead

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
    out = Path(__file__).resolve().parent / "out" / "conveyor_live.png"
    out.parent.mkdir(exist_ok=True)
    img.save(str(out))
    print(f"фигур: {len(scene.pieces)}, примитивов: {len(prims)}")
    print(f"PNG: {out}")
    print("=== живой тест конвейера OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
