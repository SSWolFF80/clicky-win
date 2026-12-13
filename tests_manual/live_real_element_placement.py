"""Проверка на РЕАЛЬНОМ окне: рамка садится точно на настоящую кнопку.

Создаём своё окно с кнопкой, показываем его на настоящем рабочем столе, находим
кнопку через UIA (это даёт её точный прямоугольник в физических пикселях) и
проверяем весь путь: прямоугольник → координаты снимка (как их увидит модель) →
наш пересчёт → логические пиксели. Рамка обязана совпасть с кнопкой.

  python tests_manual\live_real_element_placement.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (QApplication, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace
from clicky_win.draw_scene import build_scene

BUTTON_TEXT = "Проверка рамки"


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

    screen = QApplication.primaryScreen()
    logical = screen.geometry()
    ratio = screen.devicePixelRatio() or 1.0
    physical_width = round(logical.width() * ratio)
    physical_height = round(logical.height() * ratio)
    capture_width = min(config.vision.max_image_width, physical_width)
    capture_height = round(physical_height * capture_width / physical_width)
    print(f"экран {logical.width()}x{logical.height()} лог., "
          f"{physical_width}x{physical_height} физ., dpr={ratio}")
    print(f"снимок модели {capture_width}x{capture_height}")

    # настоящее окно с настоящей кнопкой, поставленное в известное место
    window = QWidget()
    window.setWindowTitle("Clicky coordinate check")
    layout = QVBoxLayout(window)
    layout.addWidget(QLabel("окно для проверки координат"))
    button = QPushButton(BUTTON_TEXT)
    layout.addWidget(button)
    window.resize(360, 160)
    window.move(QPoint(int(logical.width() * 0.3), int(logical.height() * 0.3)))
    window.show()
    window.raise_()
    window.activateWindow()
    for _ in range(30):
        app.processEvents()

    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    # где кнопка по мнению Qt (логические пиксели, глобальные)
    top_left = button.mapToGlobal(QPoint(0, 0))
    qt_left = top_left.x()
    qt_top = top_left.y()
    qt_right = qt_left + button.width()
    qt_bottom = qt_top + button.height()
    print(f"\nкнопка по Qt (логические): {qt_left},{qt_top}..{qt_right},{qt_bottom}")

    # прямоугольник из UIA (физические пиксели) — то, что видит система
    uia_rect = None
    try:
        hwnd = int(window.winId())
        from clicky_win import desktop_actions as da

        found = da.find_element("Проверка", limit=4, hwnd=hwnd)
        for item in found:
            rect = item.get("frame")
            if not rect:
                continue
            if (rect[2] - rect[0]) >= 20 and (rect[3] - rect[1]) >= 10:
                uia_rect = tuple(rect)
                break
    except Exception as error:
        print(f"UIA недоступен: {error}")

    if uia_rect is None:
        print("\nUIA не отдал прямоугольник кнопки — проверяю по геометрии Qt")
        # без UIA сверяем путь через физические пиксели, посчитанные из Qt
        physical_rect = (round(qt_left * ratio), round(qt_top * ratio),
                         round(qt_right * ratio), round(qt_bottom * ratio))
        source = "Qt→физические"
    else:
        physical_rect = uia_rect
        source = "UIA"

    left, top, right, bottom = physical_rect
    print(f"кнопка по {source} (физические): {left},{top}..{right},{bottom}")

    # сверяем два источника между собой: Qt и UIA должны говорить одно и то же
    if uia_rect is not None:
        mismatch = max(abs(left - qt_left * ratio), abs(top - qt_top * ratio),
                       abs(right - qt_right * ratio), abs(bottom - qt_bottom * ratio))
        check("UIA и Qt видят кнопку одинаково (расхождение <= 3 px)",
              mismatch <= 3.0, f"{mismatch:.1f} px")

    # ---- теперь главное: путь «координаты снимка → логические пиксели»
    shot = FakeShot(1, True, (0, 0), (physical_width, physical_height),
                    (capture_width, capture_height))
    space = DrawingSpace.for_screenshots([shot])
    model_left = left * capture_width / physical_width
    model_top = top * capture_height / physical_height
    model_width = (right - left) * capture_width / physical_width
    model_height = (bottom - top) * capture_height / physical_height

    scene = build_scene(
        f"[FRAME:{model_left:.0f},{model_top:.0f},"
        f"{model_width:.0f},{model_height:.0f}:кнопка]",
        (float(capture_width), float(capture_height)))
    mapped = space.map_prims(scene.all_prims())
    frame_pts = [pt for prim, _ in mapped
                 if getattr(prim, "role", "") == "frame" for pt in prim.pts]
    check("рамка построилась", bool(frame_pts))
    if frame_pts:
        xs = [p[0] for p in frame_pts]
        ys = [p[1] for p in frame_pts]
        got = (min(xs), min(ys), max(xs), max(ys))
        want = (left / ratio, top / ratio, right / ratio, bottom / ratio)
        error = max(abs(got[0] - want[0]), abs(got[1] - want[1]),
                    abs(got[2] - want[2]), abs(got[3] - want[3]))
        print(f"\nмодель сказала бы: {model_left:.0f},{model_top:.0f} "
              f"{model_width:.0f}x{model_height:.0f}")
        print(f"рамка легла:   {got[0]:.0f},{got[1]:.0f}..{got[2]:.0f},{got[3]:.0f}")
        print(f"кнопка лежит:  {want[0]:.0f},{want[1]:.0f}..{want[2]:.0f},{want[3]:.0f}")
        # По оригиналу frame() рисует контур на 3 px НАРУЖУ от заданной
        # рамки (в пикселях снимка, после пересчёта ×1.22 ≈ 3.7 лог. px) —
        # это задумка оригинала, а не промах. Значит проверяем:
        # 1) центр рамки = центр кнопки, 2) рамка = кнопка + поля, 3) клик.
        centre_err = max(abs((got[0] + got[2]) / 2 - (want[0] + want[2]) / 2),
                         abs((got[1] + got[3]) / 2 - (want[1] + want[3]) / 2))
        print(f"промах центра: {centre_err:.1f} лог. px")
        check("центр рамки = центр кнопки (промах <= 2 px)",
              centre_err <= 2.0, f"{centre_err:.1f} px")
        pad = max(abs(got[0] - want[0]), abs(got[1] - want[1]),
                  abs(got[2] - want[2]), abs(got[3] - want[3]))
        check("рамка обхватывает кнопку полями (2..7 px снаружи)",
              2.0 <= pad <= 7.0, f"поле {pad:.1f} px (оригинал: 3 px снимка")

        # и обратный путь: клик по центру рамки должен попасть в кнопку
        from clicky_win.coords import logical_to_physical

        centre_x = (got[0] + got[2]) / 2
        centre_y = (got[1] + got[3]) / 2
        back = logical_to_physical(centre_x, centre_y)
        hit = (left <= back.x() <= right) and (top <= back.y() <= bottom) if back else False
        print(f"клик по центру рамки → физические {back.x():.0f},{back.y():.0f}"
              if back else "клик не пересчитался")
        check("клик по рамке попадает внутрь кнопки", hit)

    window.close()
    print("\nLIVE REAL ELEMENT PLACEMENT:",
          "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
