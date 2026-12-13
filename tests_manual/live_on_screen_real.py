"""Доказательство НА РЕАЛЬНОМ ЭКРАНЕ: реальная модель -> схемы -> пиксели на столе.

Без offscreen: окно-оверлей показывается на настоящем рабочем столе, а доказательство
снимается mss (то, что реально видит пользователь). Сравниваем кадр ДО ответа и ПОСЛЕ
в области, куда легли фигуры: если пиксели изменились — схемы действительно нарисованы.

  python tests_manual/live_on_screen_real.py
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app import ClickyApp
from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

QUESTION = ("нарисуй схемой, как связаны папка и файл: рамка папки, рамка файла "
            "и стрелка от папки к файлу. коротко")


def grab_region(left: int, top: int, width: int, height: int):
    import mss

    box = {"left": int(left), "top": int(top),
           "width": max(2, int(width)), "height": max(2, int(height)),
           "type": "monitor"}
    with mss.mss() as sct:
        return sct.grab(box)


def changed_pixels(img_a, img_b, threshold: int = 40) -> int:
    count = 0
    w = min(img_a.width, img_b.width)
    h = min(img_a.height, img_b.height)
    step = 1 if w * h <= 400_000 else 2
    for y in range(0, h, step):
        for x in range(0, w, step):
            a = img_a.pixel(x, y)
            b = img_b.pixel(x, y)
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]) > threshold:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(10):
        app.processEvents()

    clicky = ClickyApp(config, overlay)
    clicky.tts = types.SimpleNamespace(enabled=False,
                                       speak=lambda *a, **k: None,
                                       stop=lambda: None)

    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    started = time.monotonic()
    clicky.trigger_ask(QUESTION)
    deadline = started + 180
    while time.monotonic() < deadline:
        app.processEvents()
        if not clicky.busy and time.monotonic() - started > 2.0:
            break
        time.sleep(0.05)
    for _ in range(40):          # дать фигурам проявиться
        app.processEvents()
        time.sleep(0.05)

    shapes = overlay._sketches
    bbox = overlay._sketch_bbox_global
    print(f"фигур: {len(shapes)} виды={[s['kind'] for s in shapes]}")
    check("модель дала схемы (есть что рисовать)", len(shapes) >= 2)
    if not shapes or bbox is None:
        print("LIVE ON-SCREEN PROOF: FAIL", fails)
        return 1

    geo = overlay.geometry()
    area = {"l": geo.left() + bbox.x() - 20, "t": geo.top() + bbox.y() - 20,
            "w": bbox.width() + 40, "h": bbox.height() + 40}
    print("область схем (логич.):", area)

    # снимок «со схемами» — прямо сейчас, на реальном экране
    with_shapes = grab_region(area["l"], area["t"], area["w"], area["h"])

    # убираем схемы и снимаем ту же область — так доказываем, что разница = схемы
    overlay.clear_sketches()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.03)
    without = grab_region(area["l"], area["t"], area["w"], area["h"])

    diff = changed_pixels(with_shapes, without)
    print(f"изменившихся пикселей в области схем: {diff}")
    check("на реальном экране в области схем появились пиксели (схемы видны)", diff > 250)

    # сохранить оба кадра для глаз
    import mss.tools

    mss.tools.to_png(with_shapes.rgb, with_shapes.size, output=str(OUT / "onscreen_with_shapes.png"))
    mss.tools.to_png(without.rgb, without.size, output=str(OUT / "onscreen_without_shapes.png"))
    print("PNG:", OUT / "onscreen_with_shapes.png", (OUT / "onscreen_with_shapes.png").exists())
    print("PNG:", OUT / "onscreen_without_shapes.png", (OUT / "onscreen_without_shapes.png").exists())

    print("LIVE ON-SCREEN PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
