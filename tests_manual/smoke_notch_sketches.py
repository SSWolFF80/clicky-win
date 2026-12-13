"""Смок: в НОТЧ-режиме схемы действительно рисуются (через pointer_layer «чёлки»).

Пользователь работает в mode="notch": оверлеем становится ClickyNotch, а схемы
делегируются его pointer_layer. Проверяем, что эта цепочка живая и краска реально
появляется — иначе в notch-режиме визуала не будет вообще.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_notch_sketches.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.notch import ClickyNotch
from clicky_win.overlay import VoiceState

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

SHAPES = [
    {"kind": "box", "x": 300, "y": 260, "w": 220, "h": 120},
    {"kind": "box", "x": 700, "y": 260, "w": 220, "h": 120},
    {"kind": "arrow", "x": 520, "y": 320, "x2": 700, "y2": 320},
    {"kind": "text", "x": 340, "y": 400, "text": "папка"},
]


def accent(img) -> int:
    count = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            if c.blue() > 120 and c.blue() > c.red() + 25:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.mode = "notch"
    config.ui.animate_pointing = False

    notch = ClickyNotch(config)
    notch.set_state(VoiceState.TALKING)
    notch.update_response_text("вот схема, как связаны папка и файл")
    for _ in range(10):
        app.processEvents()

    layer = notch.pointer_layer
    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    base = accent(layer.grab().toImage())
    notch.set_sketches(SHAPES)
    layer._sketch_started -= 5.0        # чтобы фигуры сразу были полностью видны
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)

    check("схемы дошли до pointer_layer «чёлки»", len(layer._sketches) == len(SHAPES))
    check("слой указателя показан", layer.isVisible())
    after = accent(layer.grab().toImage())
    print(f"акцентных пикселей: фон={base}, со схемами={after}")
    check("в notch-режиме схемы реально рисуются", after > base + 200)

    img = layer.grab().toImage()
    path = OUT / "notch_sketches.png"
    img.save(str(path))
    print("PNG:", path, path.exists())

    print("SMOKE NOTCH SKETCHES:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
