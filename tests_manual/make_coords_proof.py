"""Картинка-доказательство: наша рамка против независимой мерки UIA.

Собираем один PNG из трёх слоёв, каждый — из своего источника:

1. настоящие пиксели окна (окно рисует Qt, без снимка экрана);
2. наша рамка, которую нарисовал оверлей по координатам модели;
3. контрольная рамка, посчитанная НЕЗАВИСИМО — из прямоугольника UIA.

Если синяя рамка (наша) лежит на пунктирной малиновой (UIA), рисунок попал по
адресу. Никаких «мы посчитали, что должно совпасть»: контролька берётся из
системы, а не из нашего кода.

  python tests_manual\make_coords_proof.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay

BUTTON_TEXT = "Проверка рамки"
OUT = Path(__file__).resolve().parent / "out" / "coords_proof.png"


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
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False
    config.ui.draw_animations = False

    screen = QApplication.primaryScreen()
    logical = screen.geometry()
    ratio = screen.devicePixelRatio() or 1.0
    physical_width = round(logical.width() * ratio)
    physical_height = round(logical.height() * ratio)
    capture_width = min(config.vision.max_image_width, physical_width)
    capture_height = round(physical_height * capture_width / physical_width)

    window = QWidget()
    window.setWindowTitle("Clicky coordinate proof")
    layout = QVBoxLayout(window)
    layout.addWidget(QLabel("окно с настоящей кнопкой"))
    button = QPushButton(BUTTON_TEXT)
    layout.addWidget(button)
    window.resize(420, 180)
    window.move(QPoint(int(logical.width() * 0.22), int(logical.height() * 0.25)))
    window.show()
    window.raise_()
    for _ in range(30):
        app.processEvents()

    # прямоугольник кнопки из UIA — независимый источник (физические пиксели)
    hwnd = int(window.winId())
    uia_rect = None
    try:
        from clicky_win import desktop_actions as da

        for item in da.find_element("Проверка", limit=4, hwnd=hwnd):
            rect = item.get("frame")
            if rect and (rect[2] - rect[0]) >= 20:
                uia_rect = tuple(rect)
                break
    except Exception as error:
        print(f"UIA недоступен: {error}")

    if uia_rect is None:
        top_left = button.mapToGlobal(QPoint(0, 0))
        uia_rect = (round(top_left.x() * ratio), round(top_left.y() * ratio),
                    round((top_left.x() + button.width()) * ratio),
                    round((top_left.y() + button.height()) * ratio))
        print("UIA не отдал прямоугольник — контролька посчитана из геометрии Qt")
    left, top, right, bottom = uia_rect
    print(f"контрольный прямоугольник (физические): {left},{top}..{right},{bottom}")

    # что сказала бы модель, увидев сжатый снимок
    shot = FakeShot(1, True, (0, 0), (physical_width, physical_height),
                    (capture_width, capture_height))
    space = DrawingSpace.for_screenshots([shot])
    model_left = left * capture_width / physical_width
    model_top = top * capture_height / physical_height
    model_w = (right - left) * capture_width / physical_width
    model_h = (bottom - top) * capture_height / physical_height
    print(f"модель сказала бы: {model_left:.0f},{model_top:.0f} "
          f"{model_w:.0f}x{model_h:.0f}")

    scene = build_scene(
        f"[FRAME:{model_left:.0f},{model_top:.0f},{model_w:.0f},{model_h:.0f}:кнопка]",
        (float(capture_width), float(capture_height)))
    prims = space.map_prims(scene.all_prims())

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()
    overlay.set_drawing(prims, beats=scene.beats, step_seconds=0.0)
    overlay._sketch_started = time.monotonic() - 30.0
    for _ in range(8):
        app.processEvents()
    layer = overlay.grab()
    layer_path = Path(__file__).resolve().parent / 'out' / 'coords_layer_only.png'
    layer.save(str(layer_path))
    import numpy as _np
    _img = layer.toImage()
    _found = []
    for _y in range(0, _img.height(), 2):
        for _x in range(0, _img.width(), 2):
            if _img.pixelColor(_x, _y).alpha() > 24:
                _found.append((_x, _y))
    if _found:
        _xs = [p[0] for p in _found]; _ys = [p[1] for p in _found]
        print(f'слой рисунка: {_img.width()}x{_img.height()}, краска x={min(_xs)}..{max(_xs)} y={min(_ys)}..{max(_ys)}, точек={len(_found)}')
    else:
        print('слой рисунка ПУСТ')

    # ---- собираем картинку в физических пикселях (как на реальном экране)
    canvas = QImage(physical_width, physical_height, QImage.Format.Format_RGB32)
    canvas.fill(QColor("#F3F4F7"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # у картинок HiDPI-окон devicePixelRatio = 1.5, и Qt рисует их «логически»
    # уменьшенными. Нам нужен композит 1:1 в физических пикселях — сбрасываем DPR.
    window_image = window.grab().toImage()
    window_image.setDevicePixelRatio(1.0)
    window_pos = window.pos()
    painter.drawImage(QPointF(round(window_pos.x() * ratio),
                              round(window_pos.y() * ratio)), window_image)

    # наш слой поверх — рамка, которую нарисовал оверлей (прозрачный QPixmap)
    layer_image = layer.toImage()
    layer_image.setDevicePixelRatio(1.0)
    painter.drawImage(QPointF(0, 0), layer_image)

    # контролька из UIA: пунктирная малиновая, чуть снаружи, чтобы обе линии виделись
    painter.setPen(QPen(QColor("#E01E8C"), 2, Qt.PenStyle.DashLine))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(left - 3, top - 3, (right - left) + 6, (bottom - top) + 6))

    painter.setPen(QPen(QColor("#111827")))
    font = painter.font()
    font.setPixelSize(int(17 * ratio))
    painter.setFont(font)
    painter.drawText(QPointF(28 * ratio, 40 * ratio),
                     "синяя рамка — наша (координаты модели → экран)")
    painter.drawText(QPointF(28 * ratio, 68 * ratio),
                     "малиновый пунктир — контролька из UIA (независимо от нашего кода)")
    painter.end()

    OUT.parent.mkdir(exist_ok=True)
    canvas.save(str(OUT))
    print(f"картинка: {OUT} ({canvas.width()}x{canvas.height()})")

    overlay.close()
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
