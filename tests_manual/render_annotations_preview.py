"""Рендерим «указатель + точная рамка + скетчи» ровно теми методами оверлея,
что идут на настоящий экран. Это проверка ОТРИСОВКИ (не оконной wiring — за
ней следит smoke_notch). Запуск: python tests_manual/render_annotations_preview.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QColor, QImage, QPainter, QLinearGradient, QPen
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)

    canvas = QImage(1000, 640, QImage.Format.Format_ARGB32)
    gradient = QLinearGradient(0, 0, 1000, 640)
    gradient.setColorAt(0.0, QColor(32, 38, 58))
    gradient.setColorAt(1.0, QColor(18, 20, 32))
    fill = QPainter(canvas)
    fill.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill.fillRect(canvas.rect(), gradient)
    # псевдо-окно приложения с «кнопкой», которую подсветит Clicky
    fill.setPen(Qt.PenStyle.NoPen)
    fill.setBrush(QColor(48, 54, 74))
    fill.drawRoundedRect(QRectF(480, 260, 400, 260), 12, 12)
    fill.setBrush(QColor(90, 140, 240))
    fill.drawRoundedRect(QRectF(500, 300, 340, 180), 8, 8)  # реальный элемент
    fill.setPen(QPen(QColor(235, 240, 255)))
    fill.drawText(QRectF(500, 300, 340, 180), Qt.AlignmentFlag.AlignCenter,
                  "кнопка «Сохранить»")
    fill.end()

    config = load_config(app_dir() / "config.toml")
    # превью = плоский ЭТАЛОН раскладки (3D-«дыхание» доказываем живым сравнением
    # двух кадров на реальном экране в live_on_screen_proof.py)
    config.ui.animate_pointing = False
    overlay = ClickyOverlay(config, pointer_only=True)
    origin = QPoint0 = QPointF(0, 0)

    # ① точная рамка UIA-элемента + подпись со стрелкой
    overlay._point_center = QPointF(670, 390)
    overlay._point_label = "вот кнопка «Сохранить» — жми её"
    overlay._point_frame = QRectF(500, 300, 340, 180)
    # ② скетчи-инструкция поверх экрана
    overlay._sketches = [
        {"kind": "text", "x": 60, "y": 60, "text": "шаг 1: заполни форму"},
        {"kind": "box", "x": 40, "y": 110, "w": 220, "h": 70},
        {"kind": "arrow", "x": 260, "y": 145, "x2": 490, "y2": 330},
        {"kind": "circle", "x": 150, "y": 470, "r": 46},
        {"kind": "highlight", "x": 720, "y": 90, "w": 210, "h": 40},
        {"kind": "text", "x": 730, "y": 90, "text": "здесь статус"},
    ]
    # «проявка» завершена — рисуем финальные альфы
    import time
    overlay._sketch_started = time.monotonic() - 3.0

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    overlay._paint_sketches(painter, origin)
    overlay._paint_point(painter, QPointF(60, 600), origin, 0.35)
    painter.end()

    png = OUT / "annotations_preview.png"
    canvas.save(str(png))

    accent = 0
    ink = 0
    for y in range(0, canvas.height(), 2):
        for x in range(0, canvas.width(), 2):
            c = canvas.pixelColor(x, y)
            if c.blue() > 150 and c.blue() - c.red() > 40:
                accent += 1
            if c.alpha() > 0 and (c.red() + c.green() + c.blue()) > 250:
                ink += 1
    print(f"сохранено: {png}")
    print(f"акцентных (синих) пикселей: {accent}, ярких всего: {ink}")
    ok = accent > 500 and ink > 2000
    print("PREVIEW:", "PASS" if ok else "ПУСТО — проверить отрисовку")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
