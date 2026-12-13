"""Позиционирование в режиме «чёлки»: рисунок ложится на объект, а не рядом.

В notch-режиме рисунок рисует не главное окно, а отдельный прозрачный слой
(pointer_layer). Если у слоя своя геометрия, координаты могут разъехаться —
внешне «рисунок есть», а стоит не там. Поэтому меряем ПОЛОЖЕНИЕ краски.

Замер понимает DPI: grab() отдаёт физические пиксели, рисунок задан в
логических, поэтому пересчёт идёт через ширину картинки и окна.

  python tests_manual\live_notch_placement.py      (нужен реальный экран)
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _inkprobe import image_scale, ink_bbox, ink_in

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace
from clicky_win.draw_scene import build_scene
from clicky_win.notch import ClickyNotch
from clicky_win.overlay import VoiceState


class FakeShot:
    def __init__(self, index, is_primary, origin, size, capture):
        self.index = index
        self.is_primary = is_primary
        self.origin_x, self.origin_y = origin
        self.width, self.height = size
        self.capture_width, self.capture_height = capture
        self.jpeg_bytes = b""


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.mode = "notch"
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    screen = QApplication.primaryScreen()
    logical = screen.geometry()
    ratio = screen.devicePixelRatio() or 1.0
    physical_width = round(logical.width() * ratio)
    physical_height = round(logical.height() * ratio)
    capture_width = min(config.vision.max_image_width, physical_width)
    capture_height = round(physical_height * capture_width / physical_width)
    print(f"экран {logical.width()}x{logical.height()} лог., "
          f"{physical_width}x{physical_height} физ., dpr={ratio}")

    shot = FakeShot(1, True, (0, 0), (physical_width, physical_height),
                    (capture_width, capture_height))
    space = DrawingSpace.for_screenshots([shot])

    notch = ClickyNotch(config)
    notch.set_state(VoiceState.TALKING)
    notch.update_response_text("вот схема")
    layer = notch.pointer_layer
    for _ in range(8):
        app.processEvents()

    # объект — в правой верхней четверти, но не у самого края
    object_logical = (logical.width() * 0.72, logical.height() * 0.42)
    logical_w, logical_h = 180.0, 110.0
    per_capture = capture_width / physical_width
    model_cx = object_logical[0] * ratio * per_capture
    model_cy = object_logical[1] * ratio * per_capture
    model_w = logical_w * ratio * per_capture
    model_h = logical_h * ratio * per_capture

    scene = build_scene(
        f"[FRAME:{model_cx - model_w / 2:.0f},{model_cy - model_h / 2:.0f},"
        f"{model_w:.0f},{model_h:.0f}:кнопка]",
        (float(capture_width), float(capture_height)))
    prims = space.map_prims(scene.all_prims())
    notch.set_drawing(prims, beats=scene.beats, step_seconds=0.0)
    layer._sketch_started = time.monotonic() - 30.0
    for _ in range(14):
        app.processEvents()
        time.sleep(0.01)

    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    img = layer.grab().toImage()
    scale = image_scale(layer, img)
    print(f"слой «чёлки»: окно {layer.width()}x{layer.height()} лог., "
          f"снимок {img.width()}x{img.height()} px (масштаб {scale:.2f})")

    pad = 12
    around = QRect(int(object_logical[0] - logical_w / 2) - pad,
                   int(object_logical[1] - logical_h / 2) - pad,
                   int(logical_w) + 2 * pad, int(logical_h) + 2 * pad)
    on_object = ink_in(layer, img, around, step=2)
    print(f"краски вокруг объекта: {on_object} px")
    check("в режиме «чёлки» рисунок на объекте", on_object > 100, f"{on_object} px")

    box = ink_bbox(layer, img, step=2)
    if box:
        centre_x = (box[0] + box[2]) / 2
        centre_y = (box[1] + box[3]) / 2
        global_x = centre_x + layer.geometry().x()
        global_y = centre_y + layer.geometry().y()
        error = max(abs(global_x - object_logical[0]), abs(global_y - object_logical[1]))
        print(f"габарит краски (логические): {box}; центр {global_x:.0f},{global_y:.0f}; "
              f"промах {error:.0f} px")
        # подпись над рамкой тянет центр вверх — допускаем 70
        check("центр рисунка совпал с объектом (промах <= 70 px)", error <= 70.0,
              f"промах={error:.0f}")

    out = Path(__file__).resolve().parent / "out" / "notch_placement.png"
    out.parent.mkdir(exist_ok=True)
    img.save(str(out))
    print("PNG:", out)

    notch.clear_drawing()
    print("LIVE NOTCH PLACEMENT:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
