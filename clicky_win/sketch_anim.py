"""Анимация объяснения: фигуры РИСУЮТСЯ по мере рассказа, а не появляются целиком.

Чистая геометрия без Qt — чтобы поведение можно было проверить тестом без экрана.

Идея: у каждой фигуры есть задержка (по порядку — как в рассказе) и длительность
рисования. За время ``age`` фигура проходит путь от 0 до 1, и мы обрезаем её
контур по длине: линия «вырастает» от начала к концу, рамка обводится по
периметру, круг прочерчивается дугой, подпись всплывает. Стрелка получает
наконечник только когда линия почти доросла — как будто её рисуют рукой.
"""

from __future__ import annotations

Point = tuple[float, float]


def ease_out(t: float) -> float:
    """Плавное замедление в конце (рисуем быстро, доводим мягко)."""
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return 1.0 - (1.0 - t) ** 3


def smooth(t: float) -> float:
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * (3.0 - 2.0 * t)


def shape_timing(index: int, *, step_seconds: float = 0.26,
                 draw_seconds: float = 0.75) -> tuple[float, float]:
    """Когда начинать и сколько рисовать фигуру номер ``index``."""
    return index * step_seconds, draw_seconds


def progress_at(age: float, delay: float, duration: float) -> float:
    """Доля готовности фигуры (0..1) в момент ``age`` секунд от старта сцены."""
    if duration <= 0.0:
        return 1.0 if age >= delay else 0.0
    raw = (age - delay) / duration
    return ease_out(raw)


def polyline_length(points: list[Point]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        total += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return total


def polyline_reveal(points: list[Point], t: float) -> tuple[list[Point], Point | None]:
    """Обрезать ломаную по длине до доли ``t`` — «штрих рисуется».

    Возвращает (видимые точки, кончик). При t<=0 — пусто (только начало),
    при t>=1 — вся ломаная.
    """
    if not points:
        return [], None
    if t <= 0.0:
        return [points[0]], points[0]
    if t >= 1.0:
        return list(points), points[-1]

    total = polyline_length(points)
    if total <= 0.0:
        return [points[0]], points[0]
    target = total * t
    walked = 0.0
    out: list[Point] = [points[0]]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        segment = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if segment <= 0.0:
            continue
        if walked + segment >= target:
            remain = target - walked
            ratio = remain / segment
            tip = (x1 + (x2 - x1) * ratio, y1 + (y2 - y1) * ratio)
            out.append(tip)
            return out, tip
        walked += segment
        out.append((x2, y2))
    return out, out[-1]


def rect_outline(x: float, y: float, w: float, h: float) -> list[Point]:
    """Периметр прямоугольника для обводки по кругу (замкнутая ломаная)."""
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def circle_outline(cx: float, cy: float, r: float, segments: int = 40) -> list[Point]:
    """Окружность как замкнутая ломаная — чтобы чертить её дугой."""
    import math

    points = []
    for i in range(segments + 1):
        angle = (i / segments) * 2.0 * math.pi
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def arrow_needs_head(t: float, threshold: float = 0.82) -> bool:
    """Наконечник появляется, только когда линия почти доросла."""
    return t >= threshold


def highlight_alpha(t: float, age: float, *, base: float = 90.0,
                    pulse: float = 0.22, period: float = 1.6) -> float:
    """Маркер наливается и мягко пульсирует — так глаз сам идёт за объяснением."""
    import math

    grown = smooth(t)
    if grown < 1.0:
        return base * grown
    wobble = 1.0 + pulse * math.sin(2.0 * math.pi * age / period)
    return base * wobble


def text_slide(t: float, *, rise_px: float = 10.0) -> tuple[float, float]:
    """Подпись всплывает снизу и оседает: (смещение_y, прозрачность_доля)."""
    eased = smooth(t)
    return rise_px * (1.0 - eased), eased
