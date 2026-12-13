"""Пиксельное доказательство: рамка выделения ложится на объект.

Считаем не «на глаз», а пиксели. На экране есть объект в известном месте
(физические 1700,900). Модель видит сжатый снимок 1568x882 и называет
координаты объекта в ЭТОМ пространстве. Дальше два варианта отрисовки:

* как было — координаты снимка сразу в painter;
* как стало — через clicky_win.coords (снимок → физические → логические).

Оборачиваем рисунок в оверлей, забираем его пиксели (grab) и считаем, сколько
краски попало в правильную рамку вокруг объекта и сколько — в старое, «сдвинутое»
место. Правильный ответ: краска в правильной рамке, в старом месте пусто.

  python tests_manual\live_coords_pixels.py     (без offscreen: нужен реальный экран)
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _inkprobe import ink_in as _ink_in

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay


_WIDGET = [None]


class FakeShot:
    def __init__(self, index, is_primary, origin, size, capture):
        self.index = index
        self.is_primary = is_primary
        self.origin_x, self.origin_y = origin
        self.width, self.height = size
        self.capture_width, self.capture_height = capture
        self.jpeg_bytes = b""


def ink_in(image: QImage, rect: QRect, widget=None) -> int:
    """Краска в логическом прямоугольнике (DPI снимка окна учтён)."""
    return _ink_in(widget or _WIDGET[0], image, rect)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    screen = QApplication.primaryScreen()
    logical = screen.geometry()
    ratio = screen.devicePixelRatio() or 1.0
    physical_width = round(logical.width() * ratio)
    physical_height = round(logical.height() * ratio)
    print(f"экран: логический {logical.width()}x{logical.height()} "
          f"физический {physical_width}x{physical_height} dpr={ratio}")

    capture_width = min(config.vision.max_image_width, physical_width)
    capture_height = round(physical_height * capture_width / physical_width)
    shot = FakeShot(1, True, (logical.x() * ratio, logical.y() * ratio),
                    (physical_width, physical_height),
                    (capture_width, capture_height))
    space = DrawingSpace.for_screenshots([shot])
    print(f"снимок модели: {capture_width}x{capture_height}, "
          f"координаты снимка → логические × {space.size_scale():.4f}")

    # объект: логические 1200,700 (не у края, чтобы рамка не обрезалась)
    # положение объекта задаём долями экрана
    object_logical = (logical.width() * 0.62, logical.height() * 0.64)
    object_physical = (object_logical[0] * ratio, object_logical[1] * ratio)
    model_x = object_physical[0] * capture_width / physical_width
    model_y = object_physical[1] * capture_height / physical_height
    print(f"объект: логические {object_logical[0]:.0f},{object_logical[1]:.0f} → "
          f"модель говорит {model_x:.0f},{model_y:.0f}")

    box_w, box_h = 160.0, 90.0
    program = build_scene(
        f"[FRAME:{model_x - box_w / 2:.0f},{model_y - box_h / 2:.0f},"
        f"{box_w:.0f},{box_h:.0f}:кнопка]", (float(capture_width), float(capture_height)))

    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    _WIDGET[0] = overlay
    for _ in range(4):
        app.processEvents()

    def paint(prims) -> QImage:
        overlay.set_drawing(prims, beats=program.beats, step_seconds=0.0)
        overlay._sketch_started = time.monotonic() - 30.0   # всё уже проявилось
        for _ in range(6):
            app.processEvents()
        return overlay.grab().toImage()

    # --- как стало: через пересчёт координат
    fixed_image = paint(space.map_prims(program.all_prims()))
    # Рамка — это КОНТУР, внутри пусто. Поэтому меряем полосу вокруг рамки:
    # центр объекта ± половина рамки в логических пикселях + запас на штрих.
    # Размер рамки тоже масштабируется: 160 px снимка = 196 лог. px.
    logical_box_w = box_w * space.size_scale()
    logical_box_h = box_h * space.size_scale()
    pad = 12
    correct_rect = QRect(
        int(object_logical[0] - logical_box_w / 2) - pad,
        int(object_logical[1] - logical_box_h / 2) - pad,
        int(logical_box_w) + 2 * pad, int(logical_box_h) + 2 * pad)
    correct_ink = ink_in(fixed_image, correct_rect)
    print(f"краски в правильной рамке (вокруг объекта): {correct_ink} px "
          f"(полоса {correct_rect.width()}x{correct_rect.height()})")

    # --- как было: координаты модели прямо в painter
    naive_image = paint(program.all_prims())
    naive_ink = ink_in(naive_image, correct_rect)
    print(f"краски там же, если рисовать без пересчёта: {naive_ink} px")
    # и наоборот: где оказалась рамка при старом способе
    old_rect = QRect(int(model_x - box_w / 2) - pad, int(model_y - box_h / 2) - pad,
                     int(box_w) + 2 * pad, int(box_h) + 2 * pad)
    old_place_ink = ink_in(naive_image, old_rect)
    print(f"краски в старом (сдвинутом) месте: {old_place_ink} px")

    check("рамка нарисована вокруг объекта", correct_ink > 300, f"{correct_ink} px")
    check("без пересчёта объект оставался бы без рамки",
          naive_ink < correct_ink / 4, f"{naive_ink} px против {correct_ink}")
    check("старый способ рисовал рамку в стороне", old_place_ink > 300,
          f"{old_place_ink} px")

    # --- точки и старый путь SKETCH тоже должны попадать (регресс)
    overlay.clear_drawing()
    overlay.close()
    print("LIVE COORDS PIXELS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
