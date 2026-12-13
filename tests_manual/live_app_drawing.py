"""Сквозной тест НАСТОЯЩЕГО пути приложения: ClickyApp.show_drawing → пиксели.

Никаких ручных пересчётов в тесте: вызываем метод приложения, он сам строит
сцену, пересчитывает координаты и отдаёт примитивы оверлею. Дальше считаем, где
на экране оказалась краска.

Это тот самый дефект, из-за которого рамка не стояла на объекте: модель видит
СЖАТЫЙ снимок (1920 → 1568), а painter рисует в логических пикселях.

  python tests_manual\live_app_drawing.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _inkprobe import ink_in as _ink_in

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from clicky_win.app import ClickyApp
from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay
from clicky_win.pointing import parse_response


class FakeShot:
    def __init__(self, index, is_primary, origin, size, capture):
        self.index = index
        self.is_primary = is_primary
        self.origin_x, self.origin_y = origin
        self.width, self.height = size
        self.capture_width, self.capture_height = capture
        self.jpeg_bytes = b""


class FakeTray:
    """Заглушка трея: приложению нужен объект с парой методов."""

    def __init__(self):
        self.available = None

    def set_drawing_available(self, available):
        self.available = available


def ink_in(widget, image: QImage, rect: QRect) -> int:
    """Краска в логическом прямоугольнике (учитывает DPI снимка окна)."""
    return _ink_in(widget, image, rect)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    screen = QApplication.primaryScreen()
    logical = screen.geometry()
    ratio = screen.devicePixelRatio() or 1.0
    physical_width = round(logical.width() * ratio)
    physical_height = round(logical.height() * ratio)
    capture_width = min(config.vision.max_image_width, physical_width)
    capture_height = round(physical_height * capture_width / physical_width)

    shot = FakeShot(1, True, (0, 0), (physical_width, physical_height),
                    (capture_width, capture_height))

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    tray = FakeTray()
    clicky = ClickyApp(config, overlay, tray)
    clicky._pending_question = "где кнопка?"
    # не даём уйти в сеть и озвучку — нам нужен только путь рисунка
    clicky.tts.enabled = False

    # положение объекта задаём долями экрана: тест должен работать и на 1280x800
    object_logical = (logical.width() * 0.60, logical.height() * 0.60)
    logical_w, logical_h = 200.0, 120.0
    model_cx = object_logical[0] * capture_width / physical_width * ratio
    model_cy = object_logical[1] * capture_height / physical_height * ratio
    model_w = logical_w * capture_width / physical_width * ratio
    model_h = logical_h * capture_height / physical_height * ratio

    answer = (f"вот эта кнопка. [FRAME:{model_cx - model_w / 2:.0f},"
              f"{model_cy - model_h / 2:.0f},{model_w:.0f},{model_h:.0f}:кнопка]")
    parsed = parse_response(answer)
    clicky.show_drawing(answer, [shot], parsed, "вот эта кнопка.")

    for _ in range(30):
        app.processEvents()
        time.sleep(0.01)
    overlay._sketch_started = time.monotonic() - 30.0   # всё проявилось
    for _ in range(6):
        app.processEvents()

    image = overlay.grab().toImage()
    pad = 10
    around_object = QRect(int(object_logical[0] - logical_w / 2) - pad,
                          int(object_logical[1] - logical_h / 2) - pad,
                          int(logical_w) + 2 * pad, int(logical_h) + 2 * pad)
    on_object = ink_in(overlay, image, around_object)
    print(f"объект в логических {object_logical[0]:.0f},{object_logical[1]:.0f}; "
          f"модель сказала {model_cx:.0f},{model_cy:.0f}")
    print(f"краски вокруг объекта: {on_object} px")
    check("рисунок приложения лёг на объект", on_object > 400, f"{on_object} px")

    # там, где рамка оказалась бы БЕЗ пересчёта, должно быть пусто
    old_rect = QRect(int(model_cx - model_w / 2), int(model_cy - model_h / 2),
                     int(model_w), int(model_h))
    # внутри рамки пусто (это контур) — поэтому смотрим полосу вокруг старого места
    old_band = QRect(old_rect.left() - pad, old_rect.top() - pad,
                     old_rect.width() + 2 * pad, old_rect.height() + 2 * pad)
    on_old = ink_in(overlay, image, old_band)
    print(f"краски в старом (сдвинутом) месте: {on_old} px")
    check("в старом месте рисунка нет", on_old < on_object / 4,
          f"{on_old} px против {on_object}")

    # повторный показ («Показать ещё раз») не должен сдвинуть рисунок
    clicky.replay_drawing()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    overlay._sketch_started = time.monotonic() - 30.0
    for _ in range(6):
        app.processEvents()
    replay_image = overlay.grab().toImage()
    replay_ink = ink_in(overlay, replay_image, around_object)
    print(f"после «Показать ещё раз» краски вокруг объекта: {replay_ink} px")
    check("повторный показ не сдвигает рисунок", replay_ink > 400, f"{replay_ink} px")

    overlay.clear_drawing()
    overlay.close()
    print("LIVE APP DRAWING:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
