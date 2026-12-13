"""Общий измеритель краски для тестов: понимает DPI и масштаб снимка окна.

`widget.grab()` отдаёт картинку в ФИЗИЧЕСКИХ пикселях устройства, а координаты
рисунка — логические. На экране с масштабом 150 % это разные числа, и наивное
сравнение даёт «0 краски» там, где она есть. Поэтому переводим прямоугольник в
пиксели картинки через отношение её ширины к ширине окна.
"""

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage


def image_scale(widget, image: QImage) -> float:
    """Во сколько раз пиксели картинки крупнее логических пикселей окна."""
    width = widget.width() or 1
    return image.width() / float(width)


def logical_to_image_rect(widget, image: QImage, rect: QRect) -> QRect:
    """Логический прямоугольник окна → прямоугольник в пикселях картинки."""
    scale = image_scale(widget, image)
    return QRect(round(rect.x() * scale), round(rect.y() * scale),
                 max(1, round(rect.width() * scale)),
                 max(1, round(rect.height() * scale)))


def ink_in(widget, image: QImage, logical_rect: QRect, alpha: int = 24,
           step: int = 1) -> int:
    """Сколько краски (непрозрачных пикселей) в логическом прямоугольнике."""
    rect = logical_to_image_rect(widget, image, logical_rect).intersected(image.rect())
    count = 0
    for y in range(rect.top(), rect.bottom() + 1, step):
        for x in range(rect.left(), rect.right() + 1, step):
            if image.pixelColor(x, y).alpha() > alpha:
                count += 1
    return count


def ink_bbox(widget, image: QImage, alpha: int = 24, step: int = 1):
    """Габарит краски в ЛОГИЧЕСКИХ пикселях окна: (minx, miny, maxx, maxy)."""
    scale = image_scale(widget, image)
    xs: list[int] = []
    ys: list[int] = []
    for y in range(0, image.height(), step):
        for x in range(0, image.width(), step):
            if image.pixelColor(x, y).alpha() > alpha:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (round(min(xs) / scale), round(min(ys) / scale),
            round(max(xs) / scale), round(max(ys) / scale))
