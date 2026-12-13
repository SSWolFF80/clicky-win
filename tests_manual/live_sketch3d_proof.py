"""Доказательство интерактивной 3D-сцены скетчей (⑥): drag-вращение и зум колесом.

Синтезируем РЕАЛЬНЫЕ события мыши (press/move/release + wheel) прямо в обработчики
оверлея через QApplication.sendEvent — они идут в код mousePressEvent/wheelEvent и
меняют _user_yaw/_user_pitch/_user_zoom. Рендерим сцену через widget.grab() (offscreen,
детерминированно: автo-анимация выключена, чтобы менялось ТОЛЬКО от ввода) и сравниваем
пиксели до/после — если картинка скетчей изменилась, значит ручное вращение/зум реально
работают.

  QT_QPA_PLATFORM=offscreen python tests_manual/live_sketch3d_proof.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

SHAPES = [
    {"kind": "box", "x": 120, "y": 140, "w": 320, "h": 200},
    {"kind": "circle", "x": 720, "y": 300, "r": 90},
    {"kind": "arrow", "x": 180, "y": 520, "x2": 520, "y2": 430},
    {"kind": "highlight", "x": 420, "y": 150, "w": 220, "h": 70},
    {"kind": "text", "x": 130, "y": 70, "text": "Сцена 3D вращается"},
]


def press(overlay, x, y):
    QApplication.sendEvent(overlay, QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(x, y), Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def move(overlay, x, y):
    QApplication.sendEvent(overlay, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def release(overlay, x, y):
    QApplication.sendEvent(overlay, QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(x, y), Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def wheel(overlay, x, y, steps):
    QApplication.sendEvent(overlay, QWheelEvent(
        QPointF(x, y), QPointF(x, y), QPoint(0, 0), QPoint(0, 120 * steps),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False))


def diff_pixels(img_a, img_b, step=2) -> int:
    w = min(img_a.width(), img_b.width())
    h = min(img_a.height(), img_b.height())
    n = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            ca = img_a.pixelColor(x, y)
            cb = img_b.pixelColor(x, y)
            if abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + \
                    abs(ca.blue() - cb.blue()) > 60:
                n += 1
    return n


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False   # чтобы менялось ТОЛЬКО от ручного ввода
    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.setGeometry(0, 0, 1000, 640)
    overlay.set_sketches(SHAPES)
    # отмотать старт «проявления» фигур, чтобы они были полностью видны до съёмки
    overlay._sketch_started -= 5.0
    overlay.show()
    for _ in range(6):
        app.processEvents()

    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    base = overlay.grab().toImage()

    # drag-вращение: press -> move -> release
    press(overlay, 500, 320)
    move(overlay, 760, 410)
    move(overlay, 900, 360)
    release(overlay, 900, 360)
    app.processEvents()
    check("drag изменил угол сцены (_user_yaw/_user_pitch)",
          abs(overlay._user_yaw) > 1e-3 or abs(overlay._user_pitch) > 1e-3)
    rotated = overlay.grab().toImage()
    d_rot = diff_pixels(base, rotated)
    print("пикселей изменилось после drag:", d_rot)
    check("drag-вращение реально изменило отрисовку скетчей", d_rot > 300)

    # зум колесом
    zoom_before = overlay._user_zoom
    wheel(overlay, 500, 320, 5)
    app.processEvents()
    check("колесо изменило масштаб (_user_zoom)", overlay._user_zoom != zoom_before)
    zoomed = overlay.grab().toImage()
    d_zoom = diff_pixels(rotated, zoomed)
    print("пикселей изменилось после wheel:", d_zoom)
    check("зум колесом реально изменил отрисовку скетчей", d_zoom > 200)

    overlay.grab().toImage().save(str(OUT / "sketch3d_interactive.png"))
    overlay.close()

    print("SKETCH 3D INTERACTIVE PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
