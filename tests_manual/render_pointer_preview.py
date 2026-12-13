"""Превью указателя: обводка элемента + подпись со стрелкой (overlay._paint_point).

Оффскрин: рисуем _paint_point прямо в QImage поверх «псевдо-рабочего стола»,
сохраняем tests_manual/out/pointer_callout.png.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF  # noqa: E402
from PySide6.QtGui import (QColor, QImage, QPainter, QLinearGradient,  # noqa: E402
                           QPainterPath)
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)

from clicky_win.config import AppConfig  # noqa: E402
from clicky_win.overlay import ClickyOverlay  # noqa: E402

W, H = 900, 620
img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
canvas = QPainter(img)
# псевдо-десктоп: градиент + «окно» + панель, чтобы обводку было с чем сравнить
bg = QLinearGradient(0, 0, 0, H)
bg.setColorAt(0, QColor(28, 32, 44))
bg.setColorAt(1, QColor(15, 17, 24))
canvas.fillRect(0, 0, W, H, bg)
canvas.setPen(QColor(60, 66, 84))
canvas.setBrush(QColor(37, 41, 54))
win = QPainterPath()
win.addRoundedRect(60, 90, 620, 380, 10, 10)
canvas.fillPath(win, QColor(37, 41, 54))
canvas.fillRect(60, 90, 620, 34, QColor(52, 58, 74))
canvas.setPen(QColor(60, 66, 84))
canvas.setBrush(QColor(22, 60, 130))
canvas.drawRoundedRect(90, 160, 180, 60, 8, 8)   # «кнопка Пуск»
canvas.setPen(QColor(190, 198, 216))
overlay = ClickyOverlay(AppConfig(), pointer_only=True)
overlay._point_center = QPointF(180, 190)          # центр «кнопки»
overlay._point_label = "вот твоё меню Пуск — нажми его"
canvas.setRenderHint(QPainter.RenderHint.Antialiasing)
overlay._paint_point(canvas, QPointF(760, 540), QPoint(0, 0), 0.42)
canvas.end()

out = ROOT / "tests_manual" / "out"
out.mkdir(exist_ok=True)
target = out / "pointer_callout.png"
img.save(str(target))
print("saved", target, img.width(), "x", img.height())
