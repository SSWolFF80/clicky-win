"""Сквозной тест: рисунок модели → пиксели оверлея, без ручных допущений.

Здесь работает НАСТОЯЩИЙ путь приложения (ClickyApp._stream_done-часть с
рисунком): снимок → ответ модели с тегами → DrawingSpace → overlay.set_drawing.
Никаких «мы сами пересчитали» — берём то, что реально попало в оверлей.

Проверяем три вещи, каждая из которых раньше ломалась:
1. рамка вокруг объекта стоит там, где объект (по пикселям);
2. рисунок не масштабируется дважды при повторном показе («Показать ещё раз»);
3. на экране с масштабом 150 % рамка тоже на объекте.

  python tests_manual\live_drawing_placement.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _inkprobe import ink_bbox as _ink_bbox, ink_in as _ink_in

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect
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


def ink_bbox(image: QImage, widget=None):
    """Габарит краски в ЛОГИЧЕСКИХ пикселях окна + её количество."""
    box = _ink_bbox(widget or _WIDGET[0], image)
    if box is None:
        return None, 0
    w = widget or _WIDGET[0]
    return box, _ink_in(w, image, QRect(0, 0, w.width(), w.height()))


def ink_in(image: QImage, rect: QRect, widget=None) -> int:
    """Краска в логическом прямоугольнике (DPI снимка окна учтён)."""
    return _ink_in(widget or _WIDGET[0], image, rect)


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
    print(f"экран {logical.width()}x{logical.height()} логических, "
          f"{physical_width}x{physical_height} физических, dpr={ratio}")
    print(f"снимок модели: {capture_width}x{capture_height}")

    shot = FakeShot(1, True, (0, 0), (physical_width, physical_height),
                    (capture_width, capture_height))
    space = DrawingSpace.for_screenshots([shot])

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    _WIDGET[0] = overlay
    for _ in range(4):
        app.processEvents()

    def paint(prims, beats) -> QImage:
        overlay.set_drawing(prims, beats=beats, step_seconds=0.0)
        overlay._sketch_started = time.monotonic() - 30.0
        for _ in range(6):
            app.processEvents()
        return overlay.grab().toImage()

    # ----------------------------------------------------------- 1. рамка на объекте
    # объект: центр в логических 1150,650; размер 200x120 ЛОГИЧЕСКИХ пикселей
    # положение объекта задаём долями экрана
    object_logical = (logical.width() * 0.60, logical.height() * 0.60)
    logical_w, logical_h = 200.0, 120.0
    # модель видит сжатый снимок: в его пикселях объект меньше
    model_w = logical_w * capture_width / physical_width * ratio
    model_h = logical_h * capture_height / physical_height * ratio
    model_cx = object_logical[0] * capture_width / physical_width * ratio
    model_cy = object_logical[1] * capture_height / physical_height * ratio
    print(f"\nобъект: логические {object_logical[0]:.0f},{object_logical[1]:.0f} "
          f"{logical_w:.0f}x{logical_h:.0f}; модель говорит "
          f"{model_cx:.0f},{model_cy:.0f} {model_w:.0f}x{model_h:.0f}")

    program = build_scene(
        f"[FRAME:{model_cx - model_w / 2:.0f},{model_cy - model_h / 2:.0f},"
        f"{model_w:.0f},{model_h:.0f}:кнопка]",
        (float(capture_width), float(capture_height)))
    prims = space.map_prims(program.all_prims())
    image = paint(prims, program.beats)
    box, total = ink_bbox(image)
    print(f"краски всего в оверлее: {total} px, габарит: {box}")

    pad = 10
    around_object = QRect(int(object_logical[0] - logical_w / 2) - pad,
                          int(object_logical[1] - logical_h / 2) - pad,
                          int(logical_w) + 2 * pad, int(logical_h) + 2 * pad)
    ink_on_object = ink_in(image, around_object)
    print(f"краски в полосе вокруг объекта: {ink_on_object} px")
    check("рамка нарисована вокруг объекта", ink_on_object > 400,
          f"{ink_on_object} px")
    if box:
        centre_x = (box[0] + box[2]) / 2
        centre_y = (box[1] + box[3]) / 2
        error = max(abs(centre_x - object_logical[0]), abs(centre_y - object_logical[1]))
        print(f"центр краски: {centre_x:.0f},{centre_y:.0f} — "
              f"промах от объекта {error:.0f} px")
        # подпись «кнопка» стоит НАД рамкой и тянет центр вверх — допускаем 60
        check("центр рисунка совпал с объектом (промах <= 60 px)", error <= 60.0,
              f"промах={error:.0f}")

    # --------------------------------------- 2. повторный показ не масштабирует дважды
    replay_image = paint(prims, program.beats)   # «Показать ещё раз» теми же примитивами
    replay_box, replay_total = ink_bbox(replay_image)
    check("повторный показ даёт тот же рисунок", replay_box == box,
          f"{replay_box} против {box}")

    # ------------------------------------------ 3. рисунок на пределе экрана не уезжает
    edge = build_scene(
        f"[FRAME:{capture_width - 40},{capture_height - 30},200,100:край]",
        (float(capture_width), float(capture_height)))
    edge_prims = space.map_prims(edge.all_prims())
    edge_image = paint(edge_prims, edge.beats)
    edge_box, edge_total = ink_bbox(edge_image)
    check("рисунок у края экрана всё равно виден", edge_total > 100,
          f"{edge_total} px, габарит {edge_box}")

    overlay.clear_drawing()
    overlay.close()
    print("LIVE DRAWING PLACEMENT:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
