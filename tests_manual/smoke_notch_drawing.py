"""Смок: в notch-режиме рисунок-программа (лист + график) реально доходит до экрана.

Пользователь работает в mode="notch": оверлей — ClickyNotch, а рисует его
pointer_layer. Проверяем всю цепочку и считаем пиксели.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_notch_drawing.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.notch import ClickyNotch
from clicky_win.overlay import VoiceState

PROGRAM = """вот схема.
[PAPER:60,60,300,200:схема|наглядно,grid]
[BARS:80,120,260,120:данные|5,9,4|а,б,в]
[ARROW:80,290,340,290:дальше]
"""


def ink(img) -> int:
    count = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            if c.alpha() < 20:
                continue
            if c.blue() > 140 and c.blue() > c.red() + 25:
                count += 1
            elif c.red() > 215 and c.green() > 195 and c.blue() < 160:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.mode = "notch"
    config.ui.animate_pointing = False

    notch = ClickyNotch(config)
    notch.set_state(VoiceState.TALKING)
    notch.update_response_text("вот схема, как это устроено")
    for _ in range(8):
        app.processEvents()

    layer = notch.pointer_layer
    base = ink(layer.grab().toImage())

    # экран в offscreen 800x800 — сцена должна туда влезть
    scene = build_scene(PROGRAM, (760.0, 760.0))
    print(f"фигур: {len(scene.pieces)}, шагов: {scene.beats}")
    notch.set_drawing(scene.all_prims(), beats=scene.beats, step_seconds=0.4)
    layer._sketch_started = time.monotonic() - 20.0
    for _ in range(14):
        app.processEvents()
        time.sleep(0.01)

    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    check("рисунок дошёл до слоя «чёлки»", len(layer._drawing) == len(scene.all_prims()))
    after = ink(layer.grab().toImage())
    print(f"акцентных пикселей: фон={base}, с рисунком={after}")
    check("в notch-режиме рисунок виден", after > base + 200)

    img = layer.grab().toImage()
    path = Path(__file__).resolve().parent / "out" / "notch_drawing.png"
    path.parent.mkdir(exist_ok=True)
    img.save(str(path))
    print("PNG:", path, path.exists())

    notch.clear_drawing()
    for _ in range(4):
        app.processEvents()
    check("clear_drawing очищает слой", len(layer._drawing) == 0)

    print("SMOKE NOTCH DRAWING:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
