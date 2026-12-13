"""Фигуры рисовалки Clicky — «клик-язык» оригинала (Excalidraw-подобный).

Здесь только геометрия и цвета: на вход координаты экрана, на выход список
примитивов (poly / line / text / dot). Никакого Qt — поэтому всё проверяется
тестами без экрана, а оверлей лишь рисует то, что получилось.

Палитра, размеры, пилюли-подписи, окна-«листочки» с заголовком и полем для
схемы, стикеры, легенда, графики — повторяют дизайн-язык HeyClicky
(Assets/Engine/clicky-draw-pieces.js): фирменные чернила, пилюли с белыми
словами, окно со светлой шапкой, точками-«светофором» и заголовком по центру.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

INK = "#3380FF"
INK_LIGHT = "#FFFFFF"
INK_DARK = "#15171C"
# Слова в пилюле — тёмные (__GEL_WORDS = __INK_DARK в оригинале), а не белые:
# пилюля Clicky светлая, гелевая, и белым словам на ней читаться нечем.
PILL_WORDS = "#15171C"
SHADOW = "#1C1E24"
PANEL = "#2A2A2C"
HEADER = "#E3E2E4"

# Гелевая пилюля оригинала (__GEL_PALETTES): у каждого цвета курсора своя
# палитра — капсула со своим ободком, светлым верхом и бликом. Для незнакомого
# цвета гель смешивается из самих чернил (gel_for).
GEL_PALETTES = {
    "#3380FF": {"top": "#EDF4FF", "mid": "#A2C7FF", "low": "#A2D2F7", "rim": "#221898"},
    "#FF4C4C": {"top": "#FFF1EF", "mid": "#FFB8B0", "low": "#FFC8C0", "rim": "#7A1E1E"},
    "#D4A017": {"top": "#FFF8E2", "mid": "#FFDF8A", "low": "#FFE9A8", "rim": "#6E4E00"},
    "#26C281": {"top": "#EFFBF2", "mid": "#C9F0CF", "low": "#B4E8C5", "rim": "#17603F"},
}
GEL = GEL_PALETTES["#3380FF"]

# Бумага, подкрашенная цветом курсора (__PAPER_TONES): холодный светлый тон для
# синего, тёплый крем для жёлтого, нежный румянец для красного, шалфей для
# зелёного — окна, вырезки и полароиды в оригинале такие.
PAPER_TONES = {
    "#3380FF": {"card": "#EFF2F6", "news": "#E8ECF1", "print": "#E9EEF4"},
    "#FF4C4C": {"card": "#F9EFEA", "news": "#F2E7E2", "print": "#F5E9E4"},
    "#D4A017": {"card": "#FAF5EA", "news": "#F3EEE4", "print": "#F4EEDF"},
    "#26C281": {"card": "#EFF4EB", "news": "#E7EEE3", "print": "#E9F1E5"},
}
PAPER_CARD = PAPER_TONES["#3380FF"]["card"]
PAPER_NEWS = PAPER_TONES["#3380FF"]["news"]
PAPER_PRINT = PAPER_TONES["#3380FF"]["print"]
BOARD = PAPER_CARD
GRID = {"fill": "#F8F8F7", "line": "#E7E7EA"}
WASHES = {
    "#D4A017": ("#FEEA3D", 0.12),
    "#3380FF": ("#0F7FFF", 0.08),
    "#FF4C4C": ("#FF5A4C", 0.08),
    "#26C281": ("#26C281", 0.10),
}
WASH = WASHES["#3380FF"]          # __WASHES['#3380FF'] — цветной налёт на шапке

WIN_HEADER = 28.0                 # __WIN_HEADER = __pt(28)
WIN_PAD = 24.0                    # __WIN_PAD = __pt(24)
WIN_RADIUS = 10.0                 # __WIN_RADIUS = __pt(10)

TONES = {
    "ink": "#30333A", "white": "#FFFFFF", "grey": "#7E838D", "butter": "#FFD84D",
    "sun": "#FFB930", "orange": "#FF9A3C", "peach": "#FFB59A", "coral": "#F2706B",
    "red": "#E5484D", "pink": "#F59AB5", "lilac": "#A897F5", "violet": "#6E5BD8",
    "sky": "#5AA8F5", "blue": "#1F5FCC", "mint": "#7ED6A0", "leaf": "#3E9E5C",
    "brown": "#A0673D", "tan": "#D9A877", "cream": "#FFF3D6",
}

# __PAPER: цвета бумаги. white и news в оригинале тут же перекрываются
# __PAPER_TONE.card/news (бумага, подкрашенная цветом курсора), поэтому для
# синего пера это #EFF2F6 и #E8ECF1, а не тёплые #FAF5EA/#F3EEE4.
PAPER = {
    "butter": "#FFE27A", "mint": "#BFEFCF", "peach": "#FFD0BC",
    "lilac": "#D9D1FB", "sky": "#CFE6FF", "white": "#EFF2F6", "news": "#E8ECF1",
}

LINE_SIZE = 3.5                   # __LINE = __pt(3.5) — перо Clicky
GLOW = 0.65                       # __GLOW = [0.65, 12pt] — мягкий ореол пера
PILL_TEXT = 12.0                  # __PILL_TEXT = __pt(12)
PILL_PAD_X = 9.0                  # поля пилюли (в оригинале 1.9 кегля на обе стороны)
PILL_H = 22.8                     # __pillSize: высота пилюли = 1.9 кегля


@dataclass
class Prim:
    """Один примитив рисования (в координатах экрана)."""

    kind: str                      # poly | line | text | dot
    pts: list[tuple[float, float]] = field(default_factory=list)
    text: str = ""
    fill: str = ""
    fill_alpha: float = 0.0
    stroke: str = ""
    size: float = LINE_SIZE
    alpha: float = 1.0
    dash: float = 0.0
    dash_gap: float = 0.0
    closed: bool = False
    smooth: bool = False
    arrow: bool = False
    head: float = 0.0              # длина «усов» наконечника; 0 = как в оригинале
    head_angle: float = 0.449      # половина раствора наконечника (π/7 у пера Clicky)
    glow: float = 0.0              # мягкий ореол штриха (__GLOW = [0.65, 12pt])
    anchor: str = "start"          # start | middle | end
    style: str = "hand"            # hand | ui | title | body
    weight: int = 500
    radius: float = 0.0
    role: str = ""
    piece: str = ""                # к какой фигуре относится (для перетаскивания)
    image: bytes = b""            # PHOTO: байты картинки (jpg/png) для оверлея


def tone(name: str, default: str = INK) -> str:
    """Цвет по имени тона (или готовый #RRGGBB)."""
    if not name:
        return default
    if name.startswith("#"):
        return name
    return TONES.get(name, default)


_WIDTH_CACHE: dict[tuple[str, float, str, int], float] = {}


def text_width(text: str, size: float, *, style: str = "ui",
               weight: int = 500) -> float:
    """Ширина строки в пикселях — по настоящему шрифту, если он доступен.

    Раньше ширина считалась «на глазок» (len * size * 0.52). Для кириллицы это
    заметно меньше правды: слова вылезали из пилюли, а кликабельная область
    оказывалась уже текста — щёлкнуть по краю слова было нельзя. Если Qt и
    QApplication есть, меряем тем же шрифтом и начертанием, которыми рисуем;
    иначе — прежняя оценка (так модуль остаётся проверяемым без экрана).
    """
    key = (text or "", round(float(size), 2), style, int(weight))
    cached = _WIDTH_CACHE.get(key)
    if cached is not None:
        return cached
    width = None
    try:
        from PySide6.QtCore import QCoreApplication

        if QCoreApplication.instance() is not None:
            from PySide6.QtGui import QFontMetrics

            from .fonts import draw_font

            font = draw_font(style, float(size), int(weight))
            width = float(QFontMetrics(font).horizontalAdvance(text or ""))
    except Exception:
        width = None
    if width is None or width <= 0:
        width = max(1, len(text or "")) * size * 0.52
    _WIDTH_CACHE[key] = width
    return width


def pill_size(text: str, size: float = PILL_TEXT, *,
              weight: int = 500) -> tuple[float, float]:
    """Размер пилюли как в оригинале: высота = 1.9 кегля, поля по 0.95 кегля.

    Оригинал считает ширину по длине строки (в canvas нет метрик шрифта):
    ``len * size * 0.58 + size * 1.9``. Мы метрики знаем, поэтому ширина —
    настоящая ширина текста плюс те же поля. Высота и поля — ровно как там.
    """
    pad = size * 0.95
    return text_width(text, size, weight=weight) + 2 * pad, size * 1.9


def capsule_top(x: float, y: float, w: float, h: float, fraction: float,
                segments: int = 10) -> list[tuple[float, float]]:
    """Верх капсулы, отрезанный по горизонтали (__capsuleTop в оригинале).

    Нужен, чтобы светлая полоса и блик гелевой пилюли не вылезали за её
    скруглённые бока.
    """
    r = h / 2.0
    cut_y = y + h * max(0.02, min(1.0, fraction))
    cut_angle = math.asin(max(-1.0, min(1.0, (cut_y - y - r) / r)))
    pts: list[tuple[float, float]] = []
    for k in range(segments + 1):
        a = -math.pi / 2 + (cut_angle + math.pi / 2) * k / segments
        pts.append((x + w - r + r * math.cos(a), y + r + r * math.sin(a)))
    for k in range(segments + 1):
        a = math.pi - cut_angle + (cut_angle + math.pi / 2) * k / segments
        pts.append((x + r + r * math.cos(a), y + r + r * math.sin(a)))
    return pts


def mix_hex(hex_color: str, other: str, t: float) -> str:
    """__mixHex из оригинала: смешать два цвета, t = доля второго."""
    def parts(value: str) -> list[int]:
        value = value.lstrip("#")
        return [int(value[i:i + 2], 16) for i in (0, 2, 4)]

    a, b = parts(hex_color), parts(other)
    return "#" + "".join(f"{round(v + (b2 - v) * t):02X}"
                         for v, b2 in zip(a, b))


def gel_for(color: str | None = None) -> dict[str, str]:
    """__GEL: палитра геля под текущие чернила.

    В оригинале на каждый цвет курсора своя палитра (`__GEL_PALETTES`), а для
    незнакомого цвета гель смешивается из самих чернил: верх — на 90 % белый,
    полосы — на 55 % и 50 %, ободок — на 55 % чёрный. У нас была жёстко
    зашита синяя палитра, поэтому при [INK:#FF4C4C] пилюля оставалась синей.
    """
    palette = GEL_PALETTES.get((color or INK).upper())
    if palette:
        return palette
    base = (color or INK).upper()
    return {"top": mix_hex(base, "#FFFFFF", 0.90),
            "mid": mix_hex(base, "#FFFFFF", 0.55),
            "low": mix_hex(base, "#FFFFFF", 0.50),
            "rim": mix_hex(base, "#000000", 0.55)}


def paper_tones(color: str | None = None) -> dict[str, str]:
    """__PAPER_TONE: бумага подкрашена цветом курсора (card / news / print)."""
    tone = PAPER_TONES.get((color or INK).upper())
    if tone:
        return tone
    return {"card": mix_hex("#FAF5EA", color or INK, 0.05),
            "news": mix_hex("#F3EEE4", color or INK, 0.05),
            "print": mix_hex("#F4EEDF", color or INK, 0.05)}


def wash_for(color: str | None = None) -> tuple[str, float]:
    """__WASH: цветной налёт на шапке окна под текущие чернила.

    Для незнакомого цвета оригинал берёт сами чернила при 0.09.
    """
    ink = color or INK
    return WASHES.get(ink.upper(), (ink, 0.09))


def gel_layers(x: float, y: float, w: float, h: float, *, piece: str = "",
               role: str = "label", alpha: float = 1.0,
               color: str | None = None) -> list[Prim]:
    """Слои гелевой капсулы оригинала (__gel): тень, ободок, тело, две полосы, блик.

    Порядок и прозрачности — дословно из clicky-draw-pieces.js, поэтому пилюля
    получается светлой с тёмным ободком, а не плоской синей плашкой. Палитра
    берётся под текущие чернила (gel_for).
    """
    m = 1.0
    g = max(1.5, h * 0.09)
    gel = gel_for(color)
    layers = [
        (round_rect_points(x, y + 1, w, h, h / 2.0), SHADOW, 0.10),
        (round_rect_points(x - m, y - m, w + 2 * m, h + 2 * m, (h + 2 * m) / 2.0),
         gel["rim"], 1.0),
        (round_rect_points(x, y, w, h, h / 2.0), gel["low"], 1.0),
        (capsule_top(x, y, w, h, 0.78), gel["mid"], 1.0),
        (capsule_top(x, y, w, h, 0.42), gel["top"], 0.75),
        (capsule_top(x + g, y + g * 0.6, w - 2 * g, h - 2 * g, 0.5),
         "#FFFFFF", 0.60),
    ]
    return [Prim(kind="poly", pts=pts, fill=fill, fill_alpha=fill_alpha * alpha,
                 closed=True, piece=piece, role=role)
            for pts, fill, fill_alpha in layers]


# ------------------------------------------------------------------ геометрия


def rect_points(x: float, y: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def round_rect_points(x: float, y: float, w: float, h: float,
                      r: float, segments: int = 6) -> list[tuple[float, float]]:
    """Прямоугольник со скруглениями (замкнутая ломаная)."""
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    if r <= 0.5:
        return rect_points(x, y, w, h)
    pts: list[tuple[float, float]] = []
    corners = [
        (x + w - r, y + r, -math.pi / 2, 0.0),
        (x + w - r, y + h - r, 0.0, math.pi / 2),
        (x + r, y + h - r, math.pi / 2, math.pi),
        (x + r, y + r, math.pi, 3 * math.pi / 2),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segments + 1):
            a = a0 + (a1 - a0) * (i / segments)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def ellipse_points(cx: float, cy: float, rx: float, ry: float,
                   segments: int = 40) -> list[tuple[float, float]]:
    pts = []
    for i in range(segments + 1):
        a = (i / segments) * 2.0 * math.pi
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return pts


def quad_bezier(p0: tuple[float, float], p1: tuple[float, float],
                p2: tuple[float, float], steps: int = 24) -> list[tuple[float, float]]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        inv = 1.0 - t
        pts.append((inv * inv * p0[0] + 2 * inv * t * p1[0] + t * t * p2[0],
                    inv * inv * p0[1] + 2 * inv * t * p1[1] + t * t * p2[1]))
    return pts


def arrow_head(tip: tuple[float, float], prev: tuple[float, float],
               length: float = 13.0, width: float = 6.5) -> list[tuple[float, float]]:
    dx, dy = tip[0] - prev[0], tip[1] - prev[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-6:
        return []
    ux, uy = dx / norm, dy / norm
    return [
        tip,
        (tip[0] - ux * length - uy * width, tip[1] - uy * length + ux * width),
        (tip[0] - ux * length + uy * width, tip[1] - uy * length - ux * width),
    ]


def smoothen(points: list[tuple[float, float]], passes: int = 2) -> list[tuple[float, float]]:
    """Слегка сгладить ломаную — «нарисовано рукой», без углов."""
    pts = list(points)
    for _ in range(passes):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            out.append(((pts[i - 1][0] + 2 * pts[i][0] + pts[i + 1][0]) / 4.0,
                        (pts[i - 1][1] + 2 * pts[i][1] + pts[i + 1][1]) / 4.0))
        out.append(pts[-1])
        pts = out
    return pts


def clamp_box(x: float, y: float, w: float, h: float,
              screen: tuple[float, float] | None = None) -> tuple[float, float, float, float]:
    if screen is None:
        return x, y, w, h
    sw, sh = screen
    w = min(w, sw)
    h = min(h, sh)
    return max(0.0, min(x, sw - w)), max(0.0, min(y, sh - h)), w, h


# --------------------------------------------------------------------- пилюли


def pill(x: float, y: float, text: str, *, color: str = INK,
         size: float = PILL_TEXT, piece: str = "", alpha: float = 1.0,
         role: str = "label") -> list[Prim]:
    """Пилюля-подпись Clicky: светлый гель с тёмным ободком и тёмными словами.

    Так Clicky называет всё на экране. Раньше мы рисовали плоскую синюю плашку
    с белыми словами — заметно не то: в оригинале (__gel в clicky-draw-pieces.js)
    капсула светлая, с бликом сверху, ободком тёмно-синего и почти чёрными
    словами. Здесь порядок слоёв повторён дословно.
    """
    if not (text or "").strip():
        return []
    w, h = pill_size(text, size)
    prims = gel_layers(x, y, w, h, piece=piece, role=role, alpha=alpha,
                       color=color)
    prims.append(Prim(kind="text", pts=[(x + w / 2.0, y + h * 0.68)],
                      text=text.strip(), fill=PILL_WORDS, size=size,
                      anchor="middle", style="ui", weight=600, alpha=alpha,
                      piece=piece, role=role))
    return prims


def pill_label(box: tuple[float, float, float, float], text: str, *,
               color: str = INK, size: float = PILL_TEXT, piece: str = "",
               above: bool = True) -> list[Prim]:
    """Подпись-пилюля рядом с фигурой (место выбирает name_mark)."""
    if above:
        return name_mark(box, text, color=color, size=size, piece=piece)
    x, y, w, h = box
    pw, _ph = pill_size(text, size)
    return pill(max(0.0, min(x, x + w - pw)), y + h + 5.0, text, color=color,
                size=size, piece=piece)


def name_spots(box: tuple[float, float, float, float], pw: float, ph: float,
               gap: float = 5.0) -> list[tuple[float, float]]:
    """Куда можно поставить подпись-пилюлю рядом с фигурой (__nameMark).

    Порядок как в оригинале: сверху, снизу, справа, слева, потом по углам и
    чуть дальше — и ещё дальше, «дальним кольцом» (far = gap * 3 + ph) для
    фигур, зажатых текстом со всех сторон. Раньше подпись всегда ставилась
    сверху — у фигуры у верхнего края экрана она уезжала за границу.
    """
    bx, by, bw, bh = box
    spots = [
        (bx, by - ph - gap),
        (bx, by + bh + gap),
        (bx + bw + gap, by + bh / 2.0 - ph / 2.0),
        (bx - pw - gap, by + bh / 2.0 - ph / 2.0),
        (bx + bw - pw, by - ph - gap),
        (bx + bw - pw, by + bh + gap),
        (bx + bw + gap, by - ph - gap),
        (bx + bw + gap, by + bh + gap),
        (bx - pw - gap, by - ph - gap),
        (bx - pw - gap, by + bh + gap),
        (bx, by - 2 * ph - 2 * gap),
        (bx, by + bh + ph + 2 * gap),
    ]
    far = gap * 3 + ph
    spots += [
        (bx, by - ph - far),
        (bx, by + bh + far),
        (bx + bw + far, by + bh / 2.0 - ph / 2.0),
        (bx - pw - far, by + bh / 2.0 - ph / 2.0),
    ]
    return spots


def name_mark(box: tuple[float, float, float, float], text: str, *,
              color: str = INK, size: float = PILL_TEXT, piece: str = "",
              screen: tuple[float, float] | None = None,
              taken: list[tuple[float, float, float, float]] | None = None
              ) -> list[Prim]:
    """Подпись к фигуре: пилюля на первом свободном месте вокруг неё.

    Свободное = влезает в экран и не налезает на уже занятые прямоугольники
    (taken: другие подписи). Как __overlaps/__onCanvas в оригинале.
    """
    text = (text or "").strip()
    if not text:
        return []
    pw, ph = pill_size(text, size)
    spots = name_spots(box, pw, ph)

    def free_at(sx: float, sy: float) -> bool:
        if screen:
            sw, sh = screen
            if sx < 4 or sy < 4 or sx + pw > sw - 4 or sy + ph > sh - 4:
                return False
        for ox, oy, ow, oh in taken or []:
            if sx < ox + ow and ox < sx + pw and sy < oy + oh and oy < sy + ph:
                return False
        return True

    pick = next((spot for spot in spots if free_at(*spot)), None)
    if pick is None:
        # всё занято — берём ближнее место и подрезаем к экрану (__clampBox)
        pick = spots[0]
    px, py = pick
    if screen:
        sw, sh = screen
        px = max(4.0, min(px, sw - 4 - pw))
        py = max(4.0, min(py, sh - 4 - ph))
    return pill(px, py, text, color=color, size=size, piece=piece)


# ------------------------------------------------------------------- разметка


def target_mark(x: float, y: float, w: float | None = None, h: float | None = None,
                label: str = "", *, radius: float | None = None, color: str = INK,
                piece: str = "", role: str = "target") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Куда навести мышь / куда нажать (__pointer в оригинале: target и hover — одно).

    Две формы, как там:
      * по прямоугольнику — пунктирная капсула по его форме, отступ 4, радиус
        (h + 2p)/2: «вот эта строка», «вот эта кнопка»;
      * по точке — круг радиусом 22 (или заданным), нарисованный пером.

    И в обоих случаях рядом встаёт подпись-пилюля. Раньше этих фигур у нас не
    было вовсе, хотя оригинал зовёт их постоянно («наведи на…», «нажми…»).
    """
    p = 4.0
    if w is not None and h is not None:
        box = (x - p, y - p, w + 2 * p, h + 2 * p)
        r = (h + 2 * p) / 2.0 if radius is None else min(radius + p, box[2] / 2.0, box[3] / 2.0)
        shape = round_rect_points(box[0], box[1], box[2], box[3], r)
        prims = [Prim(kind="line", pts=shape + [shape[0]], stroke=color,
                      size=LINE_SIZE, glow=GLOW, dash=8.0, dash_gap=5.0,
                      closed=False, piece=piece, role=role)]
    else:
        r = radius or 22.0
        box = (x - r, y - r, 2 * r, 2 * r)
        prims = [Prim(kind="poly", pts=ellipse_points(x, y, r, r, 40), stroke=color,
                      size=LINE_SIZE, glow=GLOW, closed=True, piece=piece,
                      role=role)]
    if label:
        prims += pill_label(box, label, color=color, piece=piece)
    return prims, box


def scroll_mark(x: float, y: float, direction: str = "down", label: str | None = None,
                *, color: str = INK, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Куда крутить колесо: стрелка на 22 с «галочкой», подписанная «scroll down».

    Размеры из оригинала (scroll()): l = 22, c = 7, наконечник 10, «галочка»
    на 0.45 длины. Раньше такой фигуры не было — а оригинал показывает ею
    «прокрути ниже» вместо слов.
    """
    s = -1.0 if str(direction).lower() == "up" else 1.0
    length, chevron = 22.0, 7.0
    tail = (x, y - s * length)
    tip = (x, y + s * length)
    prims = [
        Prim(kind="line", pts=[tail, tip], stroke=color, size=LINE_SIZE, glow=GLOW,
             arrow=True, head=10.0, piece=piece, role="scroll"),
        Prim(kind="line", pts=[(x - chevron, y + s * (length * 0.45)),
                               (x, y + s * (length * 0.45 + chevron)),
                               (x + chevron, y + s * (length * 0.45))],
             stroke=color, size=LINE_SIZE, glow=GLOW, piece=piece, role="scroll"),
    ]
    box = (x - chevron, y - length, 2 * chevron, 2 * length)
    name = label if label is not None else ("scroll up" if s < 0
                                            else "scroll down")
    if name:
        prims += pill_label(box, name, color=color, piece=piece)
    return prims, box


def point_mark(x: float, y: float, label: str = "", *, color: str = INK,
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Точка «вот здесь»: перо обводит место кругом r=12 и ставит точку r=3.

    Размеры из оригинала (point(): r = __pt(12), точка __pt(3)). Раньше кольцо
    было 17 px и с перекрестьем по бокам — на экране это выглядело грубее и
    закрывало больше того, на что указываешь.
    """
    r = 12.0
    prims = [Prim(kind="poly", pts=ellipse_points(x, y, r, r, 32), stroke=color,
                  size=LINE_SIZE, closed=True, piece=piece, role="point"),
             Prim(kind="dot", pts=[(x, y)], fill=color, size=3.0, piece=piece,
                  role="point")]
    box = (x - r, y - r, 2 * r, 2 * r)
    if label:
        prims += pill_label(box, label, color=color, piece=piece)
    return prims, box


def frame_mark(x: float, y: float, w: float, h: float, label: str = "", *,
               radius: float | None = None, color: str = INK,
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Область (панель, строка поиска): лёгкая заливка и пунктир по форме.

    Оригинал (frame()): контур идёт на 3 px НАРУЖУ от заданной рамки, перо
    __LINE (3.5), пунктир 8/5, заливка 7 %. Раньше мы рисовали ровно по
    заданному прямоугольнику и пером 3.0 — рамка сидела на самом объекте, а
    не обхватывала его.
    """
    p = 3.0
    bw, bh = w + 2 * p, h + 2 * p
    bx, by = x - p, y - p
    if radius is None:
        radius = bh / 2.0 if (bw > 2.5 * bh and bh < 60) else 8.0
    radius = max(0.0, min(radius, bw / 2.0, bh / 2.0))
    shape = round_rect_points(bx, by, bw, bh, radius)
    prims = [Prim(kind="poly", pts=shape, fill=color, fill_alpha=0.07, closed=True,
                  piece=piece, role="frame"),
             Prim(kind="line", pts=shape + [shape[0]], stroke=color, size=LINE_SIZE,
                  glow=GLOW,
                  dash=8.0, dash_gap=5.0, closed=False, piece=piece, role="frame")]
    box = (bx, by, bw, bh)
    if label:
        prims += pill_label(box, label, color=color, piece=piece)
    return prims, box


def ring_mark(x: float, y: float, w: float, h: float, label: str = "", *,
              color: str = INK, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Обводка одной вещи: пилюля для длинного, круг для мелкого, скругление для крупного."""
    short, long_side = min(w, h), max(w, h)
    if short <= 56:
        radius = short / 2.0
    elif long_side <= 120 and long_side < short * 1.4:
        radius = short / 2.0
    else:
        radius = max(8.0, min(18.0, short * 0.12))
    pad = 4.0                     # ring(): p = __pt(4)
    shape = round_rect_points(x - pad, y - pad, w + 2 * pad, h + 2 * pad, radius + pad)
    # перо проходит мимо начала — рука, обводящая предмет, не останавливается
    # ровно в точке старта (pts.concat([pts[0], pts[1]]) в оригинале)
    pts = shape + [shape[0], shape[1]]
    prims = [Prim(kind="line", pts=pts, stroke=color, size=LINE_SIZE, glow=GLOW,
                  closed=False, piece=piece, role="ring")]
    box = (x - pad, y - pad, w + 2 * pad, h + 2 * pad)
    if label:
        prims += pill_label(box, label, color=color, piece=piece)
    return prims, box


def underline_mark(x: float, y: float, w: float, *, color: str = INK,
                   piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Подчёркивание: линия на 3 px ниже строки, слегка волнистая (underline())."""
    yy = y + 3.0
    pts = smoothen([(x - 2, yy + 2), (x + w * 0.35, yy - 2),
                    (x + w * 0.7, yy + 2), (x + w + 2, yy - 1)])
    box = (x, yy - 8, w, 18)
    return [Prim(kind="line", pts=pts, stroke=color, size=LINE_SIZE, glow=GLOW,
                 piece=piece,
                 role="underline")], box


def strike_mark(x: float, y: float, w: float, *, color: str = "red",
                piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Зачёркивание: ровно по строке, пером 3 px, чуть шире текста (strike())."""
    box = (x, y - 10, w, 20)
    return [Prim(kind="line", pts=[(x - 2, y), (x + w + 2, y)], stroke=tone(color),
                 glow=GLOW,
                 size=3.0, piece=piece, role="strike")], box


def check_mark(x: float, y: float, *, color: str = "leaf",
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Галочка: размер из оригинала (check(): s = 12), без сглаживания."""
    s = 12.0
    pts = [(x - s * 0.6, y), (x - s * 0.15, y + s * 0.5), (x + s * 0.7, y - s * 0.6)]
    box = (x - s, y - s, 2 * s, 2 * s)
    return [Prim(kind="line", pts=pts, stroke=tone(color), size=LINE_SIZE, glow=GLOW,
                 piece=piece, role="check")], box


def cross_mark(x: float, y: float, *, color: str = "red",
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Крестик: два штриха по 10 px (cross(): s = 10)."""
    s = 10.0
    box = (x - s, y - s, 2 * s, 2 * s)
    return [Prim(kind="line", pts=[(x - s / 2, y - s / 2), (x + s / 2, y + s / 2)],
                 glow=GLOW,
                 stroke=tone(color), size=LINE_SIZE, piece=piece, role="cross"),
            Prim(kind="line", pts=[(x + s / 2, y - s / 2), (x - s / 2, y + s / 2)], glow=GLOW,
                 stroke=tone(color), size=LINE_SIZE, piece=piece, role="cross")], box


def num_mark(x: float, y: float, number: int | str, *, color: str = INK,
             piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Номер шага: гелевый кружок с цифрой (num(): r = 9, кегль = r * 1.15)."""
    text = str(number)
    r = 9.0
    prims = gel_layers(x - r, y - r, 2 * r, 2 * r, piece=piece, role="num",
                       color=color)
    size = r * 1.15
    # цифра центруется по своему глифу, а не по коробке: у «1» он уже
    dx = size * 0.032 if set(text) == {"1"} else 0.0
    prims.append(Prim(kind="text", pts=[(x + dx, y + size * 0.355 + 0.8)],
                      text=text, fill=PILL_WORDS, size=size, anchor="middle",
                      style="ui", weight=700, piece=piece, role="num"))
    return prims, (x - r, y - r, 2 * r, 2 * r)


def tag_mark(x: float, y: float, text: str, *, tone_name: str = "sky",
             piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Ярлык = обычная подпись Clicky в этой точке.

    В оригинале `tag(x, y, str)` — это ровно `label(x, y, str)`, то есть та же
    гелевая пилюля. Раньше мы рисовали цветную плашку с тёмными словами:
    получался второй, чужой вид подписи, которого в оригинале нет. Тон
    сохранён в подписи функции, но вид теперь один — как у label.
    """
    if not (text or "").strip():
        return [], (x, y, 0.0, 0.0)
    prims = pill(x, y, text, piece=piece, role="tag")
    w, h = pill_size((text or "").strip())
    return prims, (x, y, w, h)


# --------------------------------------------------------------------- стрелки


def arrow_mark(x1: float, y1: float, x2: float, y2: float, label: str = "", *,
               bend: float = 0.0, color: str = INK, curved: bool = False,
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Стрелка от одного к другому; bend — искривление (дуга, как connect/tie)."""
    if curved or abs(bend) > 0.01:
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / norm, dx / norm
        amount = bend if abs(bend) > 0.01 else norm * 0.18
        pts = quad_bezier((x1, y1), (mx + nx * amount, my + ny * amount), (x2, y2), 22)
    else:
        pts = [(x1, y1), (x2, y2)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    box = (min(xs) - 8, min(ys) - 8, max(xs) - min(xs) + 16, max(ys) - min(ys) + 16)
    prims = [Prim(kind="line", pts=pts, stroke=color, size=LINE_SIZE, glow=GLOW,
                  arrow=True,
                  piece=piece, role="arrow")]
    if label:
        mid = pts[len(pts) // 2]
        lw, lh = pill_size(label)
        prims += pill(mid[0] - lw / 2.0, mid[1] - lh - 6.0, label, color=color,
                      piece=piece)
    return prims, box


def trace_mark(points: list[tuple[float, float]], label: str = "", *,
               straight: bool = False, close: bool = False, color: str = INK,
               fill_alpha: float = 0.0, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float] | None]:
    """Обводка неправильной формы (регион, кластер) по точкам."""
    pts = list(points)
    if len(pts) < 2:
        return [], None
    if not straight:
        pts = smoothen(pts, passes=2)
    if close:
        pts = pts + [pts[0]]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    box = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    prims: list[Prim] = []
    if fill_alpha > 0:
        prims.append(Prim(kind="poly", pts=pts, fill=color, fill_alpha=fill_alpha,
                          closed=True, piece=piece, role="trace"))
    prims.append(Prim(kind="line", pts=pts, stroke=color, size=LINE_SIZE,
                      glow=GLOW, closed=close, piece=piece, role="trace"))
    if label:
        prims += pill_label(box, label, color=color, piece=piece)
    return prims, box


def tie_mark(x: float, y: float, box: tuple[float, float, float, float], *,
             color: str = INK, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float] | None]:
    """Тонкая стрелка от подписи к КРАЮ рамки (tie() в оригинале).

    Стрелка не лезет внутрь прямоугольника: она целится в его центр, но
    обрывается на границе (полуразмер + 6), поэтому острие всегда стоит на
    рамке, а не поверх содержимого. Перо тоньше обычного (2.5), с сужением и
    без свечения — это «фломастер по бумаге», как в оригинале.
    """
    if not box or len(box) < 4:
        return [], None
    bx, by, bw, bh = (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
    cx, cy = bx + bw / 2.0, by + bh / 2.0
    dx, dy = x - cx, y - cy
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return [], None
    reach_x = (bw / 2.0 + 6.0) / abs(dx) if dx else float("inf")
    reach_y = (bh / 2.0 + 6.0) / abs(dy) if dy else float("inf")
    reach = min(reach_x, reach_y)
    if reach >= 1.0:
        # точка уже внутри (или на) рамки — тянуть некуда
        return [], None
    tip = (cx + dx * reach, cy + dy * reach)
    mx, my = (x + tip[0]) / 2.0, (y + tip[1]) / 2.0
    length = math.hypot(tip[0] - x, tip[1] - y) or 1.0
    nx, ny = -(tip[1] - y) / length, (tip[0] - x) / length
    bow = 22.0
    pts = quad_bezier((x, y), (mx + nx * bow, my + ny * bow), tip, 20)
    prim = Prim(kind="line", pts=pts, stroke=color, size=2.5, glow=0.0,
                arrow=True, head=8.0, head_angle=0.5, piece=piece, role="tie")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return [prim], (min(xs) - 6, min(ys) - 6,
                    max(xs) - min(xs) + 12, max(ys) - min(ys) + 12)


def cheer_mark(x: float, y: float, face: str = "(^_^)v", *,
               color: str = INK, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Одна маленькая «мордочка Clicky» в пилюле (cheer() в оригинале).

    Это не название вещи на экране, а эмоция: ставится в конце удачного
    рисунка, не больше одной на рисунок (это проверяет сцена), и остаётся,
    когда экран меняется.
    """
    text = (face or "").strip() or "(^_^)v"
    pw, ph = pill_size(text)
    prims = pill(x, y, text, color=color, piece=piece)
    return prims, (x, y, pw, ph)


# ------------------------------------------------------------------ spotlight


def spotlight_mark(x: float | None, y: float | None, w: float, h: float,
                   screen: tuple[float, float], *, pad: float = 10.0,
                   radius: float = 14.0, piece: str = "") -> list[Prim]:
    """Свет гаснет на всём экране, кроме окна вокруг одной вещи.

    Цвет и плотность из оригинала (spotlight()): #0B0D11 при 0.84. Раньше было
    #15171C при 0.55 — экран почти не темнел, и приём не читался.
    """
    sw, sh = screen
    dark = "#0B0D11"
    if x is None or y is None or w <= 0 or h <= 0:
        return [Prim(kind="poly", pts=rect_points(0, 0, sw, sh), fill=dark,
                     fill_alpha=0.84, closed=True, piece=piece, role="stage")]
    hx, hy = x - pad, y - pad
    hw, hh = w + 2 * pad, h + 2 * pad
    rects = [
        (0, 0, sw, max(0.0, hy)),
        (0, min(sh, hy + hh), sw, max(0.0, sh - (hy + hh))),
        (0, hy, max(0.0, hx), hh),
        (min(sw, hx + hw), hy, max(0.0, sw - (hx + hw)), hh),
    ]
    prims = [Prim(kind="poly", pts=rect_points(*r), fill=dark, fill_alpha=0.84,
                  closed=True, piece=piece, role="stage")
             for r in rects if r[2] > 0 and r[3] > 0]
    return prims


# --------------------------------------------------------- «листочки» и окна


def window_card(x: float, y: float, w: float, h: float, *, title: str = "",
                board: str = "grid", piece: str = "",
                color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Окно-«листочек»: тень, шапка со «светофором», доска внутри.

    board: grid — клетка как на диаграммной бумаге, dots — точки, plain — пусто.
    Возвращает примитивы и внутреннюю область, где можно рисовать.

    Тело окна — bg = __WIN_BOARD = __PAPER.white, то есть бумага, подкрашенная
    цветом курсора (__PAPER_TONE.card): для синего это #EFF2F6. Налёт на шапке —
    __WASH[0] с прозрачностью __WASH[1], у каждого цвета свой.
    """
    head = WIN_HEADER
    pad = WIN_PAD
    tones = paper_tones(color)
    body = tones["card"]
    wash_fill, wash_alpha = wash_for(color)
    # Окно не вылезает за экран: у самого края оно теряет часть поля с той
    # стороны (max(2, …) в оригинале), а не уезжает за границу.
    X = max(2.0, x - pad)
    Y = max(2.0, y - pad - head)
    W = x + w + pad - X
    H = y + h + pad - Y
    r = WIN_RADIUS
    prims: list[Prim] = [
        Prim(kind="poly", pts=round_rect_points(X, Y + 8, W, H, r), fill=SHADOW,
             fill_alpha=0.10, closed=True, piece=piece, role="paper"),
        Prim(kind="poly", pts=round_rect_points(X - 1, Y - 1, W + 2, H + 2, r + 1),
             fill="#2A2A2C", fill_alpha=0.5, closed=True, piece=piece, role="paper"),
        Prim(kind="poly", pts=round_rect_points(X, Y, W, H, r), fill=body,
             fill_alpha=1.0, closed=True, piece=piece, role="paper"),
    ]
    # шапка: только верхние углы скруглены + налёт цветом курсора
    header = round_rect_points(X, Y, W, head, r)
    header = [p for p in header if p[1] <= Y + head - 1]
    header += [(X + W, Y + head), (X, Y + head)]
    prims.append(Prim(kind="poly", pts=header, fill="#E3E2E4", fill_alpha=1.0,
                      closed=True, piece=piece, role="paper"))
    prims.append(Prim(kind="poly", pts=header, fill=wash_fill,
                      fill_alpha=wash_alpha, closed=True, piece=piece,
                      role="paper"))
    prims.append(Prim(kind="line", pts=[(X, Y + head - 0.5), (X + W, Y + head - 0.5)],
                      stroke="#000000", size=0.5, alpha=0.10, piece=piece,
                      role="paper"))
    for index, colour in enumerate(("#FF736A", "#19C332")):
        prims.append(Prim(kind="dot", pts=[(X + 16 + 20 * index, Y + head / 2.0)],
                          fill=colour, size=6.0, piece=piece, role="paper"))
    if title:
        # в оригинале: до 60 знаков и вписывание в ширину шапки минус 150
        label_text = " ".join(str(title).split())[:60].lower()
        room = max(20.0, W - 150.0)
        size = 13.0
        width = text_width(label_text, size, weight=600)
        if width > room and width > 0:
            size = max(7.0, size * room / width)
        prims.append(Prim(kind="text", pts=[(X + W / 2.0, Y + head / 2.0 + 4.5)],
                          text=label_text, fill=TONES["grey"], size=size,
                          anchor="middle", style="ui", weight=600, piece=piece,
                          role="paper"))
    content = (x, y, w, h)
    if board in ("grid", "dots"):
        # Доска. В JS-пути оригинала её нет вовсе: приложение рисует доску само
        # по атрибутам data-board/data-bg, а в clicky-draw-pieces.js остался
        # только __GRID — «цвета прежней диаграммной бумаги» (единственное
        # упоминание клетки в коде). Мы и есть приложение, поэтому берём их.
        prims.append(Prim(kind="poly", pts=rect_points(x, y, w, h), fill=GRID["fill"],
                          fill_alpha=1.0, closed=True, piece=piece, role="board"))
        step = 22.0
        colour = GRID["line"]
        nx = int(w // step)
        ny = int(h // step)
        if board == "grid":
            for i in range(1, nx + 1):
                gx = x + i * step
                if gx >= x + w:
                    break
                prims.append(Prim(kind="line", pts=[(gx, y), (gx, y + h)], stroke=colour,
                                  size=1.0, piece=piece, role="board"))
            for j in range(1, ny + 1):
                gy = y + j * step
                if gy >= y + h:
                    break
                prims.append(Prim(kind="line", pts=[(x, gy), (x + w, gy)], stroke=colour,
                                  size=1.0, piece=piece, role="board"))
        else:
            for j in range(0, ny + 1):
                gy = y + j * step
                if gy > y + h:
                    break
                for i in range(0, int(w // step) + 1):
                    gx = x + i * step
                    if gx > x + w:
                        break
                    prims.append(Prim(kind="dot", pts=[(gx, gy)], fill=colour,
                                      size=1.6, piece=piece, role="board"))
    return prims, content


def paper_card(x: float, y: float, w: float, h: float, *, title: str = "",
               heading: str = "", subtitle: str = "", board: str = "grid",
               piece: str = "",
               color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Презентационный лист: окно + крупный заголовок и серый подзаголовок.

    Числа из оригинала (paper()): заголовок 26 на y+20, подзаголовок 18 на
    y+50 (без заголовка — на y+14), ниже отступ 32. Если своего имени у окна
    нет, в шапке пишется заголовок — но только когда он короткий (до 5 слов),
    иначе получалась бы простыня в титульной полоске.
    """
    clean = lambda v: " ".join(str(v or "").split())  # noqa: E731
    heading, subtitle = clean(heading), clean(subtitle)
    auto_title = title or (heading if len(heading.split()) <= 5 else "")
    prims, content = window_card(x, y, w, h, title=auto_title, board=board,
                                 piece=piece, color=color)
    cx, cy, cw, ch = content
    top = cy
    if heading:
        prims.append(Prim(kind="text", pts=[(cx, cy + 20)], text=heading,
                          fill=TONES["ink"], size=26, style="title", weight=700,
                          piece=piece, role="heading"))
        top = cy + 20 + 26 * 0.3
    if subtitle:
        baseline = cy + 50 if heading else cy + 14
        prims.append(Prim(kind="text", pts=[(cx, baseline)], text=subtitle,
                          fill=TONES["grey"], size=18, style="body", weight=500,
                          piece=piece, role="heading"))
        top = baseline + 18 * 0.3
    if top > cy:
        top += 32
    return prims, (cx, top, cw, max(40.0, cy + ch - top))


def rotate_point(px: float, py: float, cx: float, cy: float,
                 angle: float) -> tuple[float, float]:
    """Повернуть точку вокруг центра (rotate() из оригинала)."""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    dx, dy = px - cx, py - cy
    return cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a


def sticky_note(x: float, y: float, text: str, *, paper: str = "butter",
                w: float = 170.0, size: float = 22.0,
                piece: str = "",
                color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Стикер-листочек: цветная бумажка с загибом, скотчем и «рукописным» текстом.

    Всё по оригиналу (sticky()): сторона 170, загиб 24, листок лежит чуть
    вкось (-2°), сверху полоска скотча цветом курсора, тень двумя слоями.
    Раньше стикер был 190, стоял ровно и без скотча — читался как «инструмент
    для диаграмм», а не как бумажка Clicky.
    """
    s = float(w)
    deg = -2.0
    text_size = 22.0
    lines = _wrap(text, s - 32, text_size)
    h = s
    colour = PAPER.get(paper, PAPER["butter"])
    fold = 24.0
    body = [(x, y), (x + s, y), (x + s, y + h - fold), (x + s - fold, y + h), (x, y + h)]
    centre = (x + s / 2.0, y + h / 2.0)

    def turn(pts):
        return [rotate_point(px, py, centre[0], centre[1], math.radians(deg))
                for px, py in pts]

    prims = [
        Prim(kind="poly", pts=turn([(px, py + 3) for px, py in body]), fill=INK,
             fill_alpha=0.07, closed=True, piece=piece, role="sticky"),
        Prim(kind="poly", pts=turn([(px, py + 1) for px, py in body]), fill=INK,
             fill_alpha=0.08, closed=True, piece=piece, role="sticky"),
        Prim(kind="poly", pts=turn(body), fill=colour, fill_alpha=1.0, closed=True,
             piece=piece, role="sticky"),
        # загнутый уголок
        Prim(kind="poly", pts=turn([(x + s - fold, y + h), (x + s, y + h - fold),
                                    (x + s - 20, y + h - 20)]),
             fill=INK, fill_alpha=0.12, closed=True, piece=piece, role="sticky"),
    ]
    # скотч: полоска гелевого тона с «рваными» краями (__tape)
    tape_w, tape_h = min(s * 0.4, 80.0), 18.0
    tx, ty = x + s * 0.5 - tape_w / 2.0, y + 1 - tape_h / 2.0
    n, left_ends, right_ends = 4, [], []
    for i in range(n + 1):
        left_ends.append((tx + (2.5 if i % 2 else 0.0), ty + i * tape_h / n))
    for i in range(n + 1):
        right_ends.append((tx + tape_w - (0.0 if i % 2 else 2.5),
                           ty + tape_h - i * tape_h / n))
    prims.append(Prim(kind="poly", pts=turn(left_ends[::-1] + right_ends[::-1]),
                      fill=gel_for(color)["mid"], fill_alpha=0.8, closed=True,
                      piece=piece, role="sticky"))
    for index, line in enumerate(lines):
        prims.append(Prim(kind="text",
                          pts=[(x + 16, y + 40 + index * (text_size + 4))],
                          text=line, fill=INK_DARK, size=text_size, style="hand",
                          weight=500, piece=piece, role="sticky"))
    return prims, (x, y, s, h)


def receipt_card(x: float, y: float, title: str, items: list[str], *,
                 w: float = 250.0, piece: str = "",
                 color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Короткий список в окне: заголовок и нумерованные строки."""
    rows = [str(i) for i in items][:8]
    h = 40.0 + len(rows) * 30.0
    prims, content = window_card(x, y, w, h, title=title, board="plain",
                                 piece=piece, color=color)
    cx, cy, _, _ = content
    if title:
        prims.append(Prim(kind="text", pts=[(cx, cy + 20)], text=title,
                          fill=TONES["ink"], size=20, style="title", weight=700,
                          piece=piece, role="receipt"))
    for index, row in enumerate(rows):
        prims.append(Prim(kind="text", pts=[(cx, cy + 50 + index * 30)],
                          text=f"{index + 1}. {row}", fill=TONES["ink"], size=17,
                          style="hand", weight=500, piece=piece, role="receipt"))
    return prims, (cx, cy, w, h)


def clipping_card(x: float, y: float, w: float, title: str, body: str, source: str = "",
                  *, h: float = 130.0, piece: str = "",
                  color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Вырезка: факт в окне, источник — в шапке."""
    prims, content = window_card(x, y, w, h, title=source or title, board="plain",
                                 piece=piece, color=color)
    cx, cy, _, _ = content
    if title:
        prims.append(Prim(kind="text", pts=[(cx, cy + 20)], text=title, fill=TONES["ink"],
                          size=20, style="title", weight=700, piece=piece, role="clipping"))
    for index, line in enumerate(_wrap(body, w - 8, 16)[:5]):
        prims.append(Prim(kind="text", pts=[(cx, cy + 48 + index * 22)], text=line,
                          fill=TONES["grey"], size=16, style="body", weight=500,
                          piece=piece, role="clipping"))
    return prims, (cx, cy, w, h)


def photo_card(x: float, y: float, w: float, h: float, caption: str = "",
               source: str = "", *, piece: str = "",
               color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Фото-полароид (как photo() в оригинале): белая карточка, лёгкий
    наклон, скотч сверху, окно под картинку и подпись маркером снизу.

    Саму картинку вписывает оверлей (кадр role="photo-window" остаётся
    прозрачным окном): здесь только «бумага» полароида.
    """
    color = color or TONES["ink"]
    pad = 10.0                      # белая рамка вокруг окна
    caption_h = 34.0 if caption else 12.0
    deg = -1.5
    centre = (x + w / 2.0, y + h / 2.0)

    def turn(pts):
        return [rotate_point(px, py, centre[0], centre[1], math.radians(deg))
                for px, py in pts]

    card_h = h + caption_h + pad
    body = [(x, y), (x + w, y), (x + w, y + card_h), (x, y + card_h)]
    prims = [
        # тень
        Prim(kind="poly", pts=turn([(px, py + 4) for px, py in body]), fill=INK,
             fill_alpha=0.08, closed=True, piece=piece, role="photo"),
        # белая бумага
        Prim(kind="poly", pts=turn(body), fill="#FFFFFF", fill_alpha=1.0,
             closed=True, piece=piece, role="photo"),
        # окно под картинку (прозрачное: картинку вписывает оверлей)
        Prim(kind="poly", pts=turn([(x + pad, y + pad), (x + w - pad, y + pad),
                                   (x + w - pad, y + pad + h - caption_h - pad * 0.5),
                                   (x + pad, y + pad + h - caption_h - pad * 0.5)]),
             fill=INK, fill_alpha=0.0, closed=True, piece=piece,
             role="photo-window"),
        # тонкая рамка окна
        Prim(kind="poly", pts=turn([(x + pad, y + pad), (x + w - pad, y + pad),
                                    (x + w - pad, y + pad + h - caption_h - pad * 0.5),
                                    (x + pad, y + pad + h - caption_h - pad * 0.5)]),
             stroke=color, size=0.8, alpha=0.5, closed=True, piece=piece,
             role="photo-window"),
    ]
    # скотч сверху (как у стикера — цвет курсора)
    tape_w, tape_h = min(w * 0.4, 80.0), 18.0
    tx, ty = x + w * 0.5 - tape_w / 2.0, y - tape_h * 0.15
    n = 4
    left_ends = [(tx + (2.5 if i % 2 else 0.0), ty + i * tape_h / n)
                for i in range(n + 1)]
    right_ends = [(tx + tape_w - (0.0 if i % 2 else 2.5),
                   ty + tape_h - i * tape_h / n) for i in range(n + 1)]
    prims.append(Prim(kind="poly", pts=turn(left_ends[::-1] + right_ends[::-1]),
                      fill=gel_for(color)["mid"], fill_alpha=0.8, closed=True,
                      piece=piece, role="photo"))
    if caption:
        line = caption if len(caption) <= 40 else caption[:37] + "…"
        prims.append(Prim(kind="text",
                          pts=turn([(x + w * 0.5, y + pad + h - caption_h * 0.35)]),
                          text=line, fill=INK_DARK, size=17.0, style="hand",
                          weight=500, anchor="middle", piece=piece, role="photo"))
    if source:
        prims.append(Prim(kind="text",
                          pts=turn([(x + w * 0.5, y + card_h + 12)]),
                          text="источник: " + (source[:60] if len(source) > 60 else source),
                          fill=TONES["grey"], size=12.0, style="ui",
                          weight=500, anchor="middle", piece=piece, role="photo"))
    return prims, (x, y, w, card_h)


def js_round(value: float) -> float:
    """Math.round из JS: половина всегда вверх.

    Питоновский round() округляет к чётному, и legend() с его r =
    round(15 * 0.3) давал 4 вместо 5 — точка в легенде была на пиксель меньше.
    """
    return math.floor(value + 0.5)


def legend_row(x: float, y: float, items: list, *, size: float = 15.0,
               piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Легенда: цветная точка и серые слова, в ряд. Возвращает ширину ряда."""
    r = max(3.0, js_round(size * 0.3))
    gap = js_round(size * 0.45)
    apart = js_round(size * 1.3)
    cx = x
    prims: list[Prim] = []
    for entry in items or []:
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            colour, words = entry[0], entry[1]
        elif isinstance(entry, dict):
            colour, words = entry.get("tone"), entry.get("label")
        else:
            continue
        if not words:
            continue
        prims.append(Prim(kind="dot", pts=[(cx + r, y - size * 0.3)], fill=tone(colour, tone("grey")),
                          size=r, piece=piece, role="key"))
        prims.append(Prim(kind="text", pts=[(cx + 2 * r + gap, y)], text=str(words),
                          fill=TONES["grey"], size=size, style="ui", weight=500,
                          piece=piece, role="key"))
        cx += 2 * r + gap + text_width(str(words), size) + apart
    width = max(0.0, cx - apart - x)
    return prims, (x, y - size, width, size * 1.6)


def sources_row(x: float, y: float, items: list[str], *, size: float = 13.0,
                piece: str = "", max_width: float = 720.0,
                color: str | None = None) -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Строка источников: серая табличка, слово «Sources» и домены.

    В оригинале (sources()) кегль 13, у каждого сайта иконка, и без доски под
    рукой строка ложится на свою светлую табличку со скруглением 8 и тенью
    8 % — иначе серые слова читались «серым по серому» (их правка 2026-10-14).
    Иконки-фавиконки мы не тянем, поэтому сайты идут через разделитель, зато
    табличка, кегль и порядок слов — как там.
    """
    hosts: list[str] = []
    for entry in items or []:
        host = str(entry or "").strip().lower()
        host = re.sub(r"^https?://", "", host)
        host = re.sub(r"[/?#].*$", "", host)
        host = re.sub(r"^www\.", "", host)
        if host and host not in hosts:
            hosts.append(host)
    if not hosts:
        return [], (x, y, 0.0, 0.0)

    head = "Sources"
    apart = js_round(size * 1.2)
    lines: list[str] = []
    current = ""
    for host in hosts:
        candidate = ("" if not current else " · ") + host
        if current and text_width(head + "   " + current + candidate, size) > max_width:
            lines.append(current)
            current = host
        else:
            current += candidate
    lines.append(current)
    widest = max(text_width(head + "   " + line, size) for line in lines)
    width = min(max_width, widest)
    line_step = js_round(size * 1.6)
    pad_x, pad_y = js_round(size * 0.9), js_round(size * 0.6)
    height = size * 1.2 + (len(lines) - 1) * line_step + 2 * pad_y
    plate = (x - pad_x, y - size * 0.95 - pad_y, width + 2 * pad_x, height)
    prims = [
        Prim(kind="poly", pts=round_rect_points(plate[0], plate[1] + 1, plate[2],
                                                plate[3], 8.0),
             fill=SHADOW, fill_alpha=0.08, closed=True, piece=piece,
             role="sources-shadow"),
        Prim(kind="poly", pts=round_rect_points(*plate, 8.0),
             fill=paper_tones(color)["card"],
             fill_alpha=1.0, closed=True, piece=piece, role="sources"),
        Prim(kind="text", pts=[(x, y)], text=head, fill=TONES["grey"], size=size,
             style="ui", weight=500, piece=piece, role="sources"),
    ]
    head_x = x + text_width(head, size) + apart
    for index, line in enumerate(lines):
        prims.append(Prim(kind="text",
                          pts=[(head_x if index == 0 else x, y + index * line_step)],
                          text=line, fill=TONES["grey"], size=size, style="ui",
                          weight=500, piece=piece, role="sources"))
    return prims, plate


# --------------------------------------------------------------------- графики


def bar_chart(x: float, y: float, w: float, h: float, values: list[float], *,
              labels: list[str] | None = None, color: str = INK, title: str = "",
              piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Столбики: ось, столбики, подписи под ними."""
    vals = [float(v) for v in (values or [])][:12]
    if not vals:
        return [], (x, y, w, h)
    prims: list[Prim] = []
    top = y
    if title:
        prims.append(Prim(kind="text", pts=[(x, y + 16)], text=title, fill=TONES["ink"],
                          size=16, style="title", weight=700, piece=piece, role="chart"))
        top = y + 26
    plot_h = max(20.0, h - (top - y) - 26)
    prims.append(Prim(kind="line", pts=[(x, top + plot_h), (x + w, top + plot_h)],
                      stroke=TONES["grey"], size=1.6, piece=piece, role="chart"))
    prims.append(Prim(kind="line", pts=[(x, top), (x, top + plot_h)],
                      stroke=TONES["grey"], size=1.6, piece=piece, role="chart"))
    peak = max(vals) or 1.0
    slot = w / len(vals)
    bw = min(46.0, slot * 0.6)
    for index, value in enumerate(vals):
        bh = plot_h * (value / peak)
        bx = x + slot * index + (slot - bw) / 2.0
        by = top + plot_h - bh
        prims.append(Prim(kind="poly", pts=rect_points(bx, by, bw, bh), fill=color,
                          fill_alpha=0.75, closed=True, piece=piece, role="bar"))
        prims.append(Prim(kind="poly", pts=rect_points(bx, by, bw, bh), stroke=color,
                          size=1.6, closed=True, piece=piece, role="bar"))
        if labels and index < len(labels):
            prims.append(Prim(kind="text", pts=[(bx + bw / 2.0, top + plot_h + 16)],
                              text=str(labels[index]), fill=TONES["grey"], size=12,
                              anchor="middle", style="ui", weight=500, piece=piece,
                              role="chart"))
    return prims, (x, y, w, h)


def line_chart(x: float, y: float, w: float, h: float, values: list[float], *,
               color: str = INK, title: str = "", piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Ломаная по значениям с точками — тренд."""
    vals = [float(v) for v in (values or [])][:40]
    if len(vals) < 2:
        return [], (x, y, w, h)
    prims: list[Prim] = []
    top = y
    if title:
        prims.append(Prim(kind="text", pts=[(x, y + 16)], text=title, fill=TONES["ink"],
                          size=16, style="title", weight=700, piece=piece, role="chart"))
        top = y + 26
    plot_h = max(20.0, h - (top - y) - 10)
    prims.append(Prim(kind="line", pts=[(x, top + plot_h), (x + w, top + plot_h)],
                      stroke=TONES["grey"], size=1.6, piece=piece, role="chart"))
    peak, low = max(vals), min(vals)
    span = (peak - low) or 1.0
    pts = [(x + w * i / (len(vals) - 1),
            top + plot_h - plot_h * ((v - low) / span)) for i, v in enumerate(vals)]
    prims.append(Prim(kind="line", pts=smoothen(pts, 1), stroke=color, size=2.6,
                      piece=piece, role="chart"))
    for px, py in pts:
        prims.append(Prim(kind="dot", pts=[(px, py)], fill=color, size=3.6,
                          piece=piece, role="chart"))
    return prims, (x, y, w, h)


def timeline_row(x: float, y: float, w: float, events: list, *,
                 color: str = INK, piece: str = "") -> tuple[list[Prim], tuple[float, float, float, float]]:
    """Таймлайн: ось, засечки с датами и подписями."""
    items = [e for e in (events or []) if e][:10]
    if not items:
        return [], (x, y, w, 0.0)
    prims = [Prim(kind="line", pts=[(x, y), (x + w, y)], stroke=color, size=2.6,
                  piece=piece, role="timeline")]
    step = w / max(1, len(items))
    for index, event in enumerate(items):
        if isinstance(event, (list, tuple)):
            date = event[0] if len(event) > 0 else ""
            label = event[1] if len(event) > 1 else ""
        elif isinstance(event, dict):
            date, label = event.get("date", ""), event.get("label", "")
        else:
            date, label = str(event), ""
        ex = x + step * index + step / 2.0
        prims.append(Prim(kind="dot", pts=[(ex, y)], fill=color, size=5.0,
                          piece=piece, role="timeline"))
        if date:
            prims.append(Prim(kind="text", pts=[(ex, y - 12)], text=str(date),
                              fill=TONES["ink"], size=13, anchor="middle", style="ui",
                              weight=600, piece=piece, role="timeline"))
        if label:
            for line_index, line in enumerate(_wrap(str(label), step - 8, 12)[:3]):
                prims.append(Prim(kind="text", pts=[(ex, y + 22 + line_index * 16)],
                                  text=line, fill=TONES["grey"], size=12,
                                  anchor="middle", style="ui", weight=500,
                                  piece=piece, role="timeline"))
    return prims, (x, y - 20, w, 60.0)


# ------------------------------------------------------------------ кликабельное


def question_pill(x: float, y: float, text: str, *, piece: str = "",
                  size: float = 13.0,
                  color: str | None = None) -> tuple[
                      list[Prim], tuple[float, float, float, float]]:
    """Пилюля-кнопка с вопросом: по ней можно щёлкнуть и Clicky ответит.

    В оригинале после ответа приложение «выстреливает» такие пилюли в центре
    экрана (nextQuestions/askNext), а вид у них — тот же гелевый, что у кнопки
    button(): кегль 13, ширина чуть больше подписи (×1.6), высота ×1.25, слова
    тёмные по светлому гелю. Раньше это была белая плашка с синей обводкой —
    рядом с обычными подписями Clicky она выглядела чужой.
    """
    pw, ph = pill_size(text, size, weight=600)
    w = pw + size * 1.6
    h = ph * 1.25
    prims = gel_layers(x, y, w, h, piece=piece, role="ask-gel", color=color)
    # Ролью "ask" помечаем ТОЛЬКО тело капсулы (индекс 2: тень, ободок, тело):
    # по ней оверлей считает кликабельную зону. Если пометить все шесть слоёв,
    # зон станет по пять на пилюлю и все разного размера.
    prims[2].role = "ask"
    prims.append(Prim(kind="text", pts=[(x + w / 2.0, y + h * 0.66)],
                      text=text.strip(), fill=PILL_WORDS, size=size,
                      anchor="middle", style="ui", weight=600, piece=piece,
                      role="ask"))
    return prims, (x, y, w, h)


def question_row(x: float, y: float, texts: list[str], *, gap: float = 10.0,
                 piece: str = "", max_width: float = 900.0,
                 center_on: float | None = None,
                 color: str | None = None) -> tuple[
                     list[Prim], list[tuple[float, float, float, float]]]:
    """Ряд пилюль-вопросов (по одной в строку, если не влезают по ширине)."""
    prims: list[Prim] = []
    boxes: list[tuple[float, float, float, float]] = []
    cursor_x, cursor_y = float(x), float(y)
    row_height = 0.0
    for text in [t for t in (texts or []) if str(t).strip()][:6]:
        pw, ph = pill_size(text, 13.0, weight=600)
        width, height = pw + 13.0 * 1.6, ph * 1.25
        if cursor_x > x and cursor_x + width > x + max_width:
            cursor_x = float(x)
            cursor_y += row_height + gap
            row_height = 0.0
        pill_prims, box = question_pill(cursor_x, cursor_y, text, piece=piece,
                                        color=color)
        prims.extend(pill_prims)
        boxes.append(box)
        cursor_x += width + gap
        row_height = max(row_height, height)
    if boxes and center_on is not None:
        # центрируем весь ряд по указанной вертикали (как приложение оригинала)
        shift = center_on - (min(b[0] for b in boxes) +
                             (max(b[0] + b[2] for b in boxes) -
                              min(b[0] for b in boxes)) / 2.0)
        for prim in prims:
            prim.pts = [(px + shift, py) for px, py in prim.pts]
        boxes = [(b[0] + shift, b[1], b[2], b[3]) for b in boxes]
    return prims, boxes


# ------------------------------------------------------------------ служебное


def _wrap(text: str, width: float, size: float) -> list[str]:
    """Разбить текст по ширине — как в «окне» оригинала."""
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if text_width(candidate, size) <= width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines[:8]


def text_width_of(text: str, size: float) -> float:
    return text_width(text, size)
