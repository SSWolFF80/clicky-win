"""Проверка шрифтов рисовалки делом: рендерим текст и сравниваем картинки.

Оригинальные PatrickHand/Barlow — латинские. Нам нужно, чтобы латиница
рисовалась «рукописно как в Clicky», а русский текст не превращался в
квадратики. Значит: рендер «Hello» рукописным должен ОТЛИЧАТЬСЯ от системного,
а рендер «Привет» — СОВПАДАТЬ с системным (глифы взяты из кириллического
шрифта). И в обоих случаях на картинке не должно быть «квадратиков».

  QT_QPA_PLATFORM=offscreen python tests_manual\probe_draw_fonts.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QApplication

from clicky_win.fonts import (draw_font, draw_font_family, install_draw_fonts,
                              install_ui_font, ui_font_family)

OUT = Path(__file__).resolve().parent / "out"


def render(text: str, font: QFont) -> QImage:
    metrics = QFontMetrics(font)
    width = max(40, metrics.horizontalAdvance(text) + 16)
    height = metrics.height() + 12
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    painter.setPen(QColor("#000000"))
    painter.drawText(8, metrics.ascent() + 6, text)
    painter.end()
    return image


def signature(image: QImage) -> tuple:
    """Отпечаток картинки: размер + сколько пикселей закрашено + их центр тяжести."""
    painted = 0
    sum_x = sum_y = 0
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 40:
                painted += 1
                sum_x += x
                sum_y += y
    cx = sum_x / painted if painted else 0
    cy = sum_y / painted if painted else 0
    return image.width(), image.height(), painted, round(cx, 1), round(cy, 1)


def looks_like_boxes(image: QImage) -> bool:
    """Признак «квадратиков»: текст занимает всю высоту прямоугольниками."""
    painted = 0
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 40:
                painted += 1
    area = image.width() * image.height()
    return painted > area * 0.55


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    install_ui_font(app)
    families = install_draw_fonts()
    print("UI-шрифт:", ui_font_family())
    for key, value in families.items():
        print(f"  {key}: {value!r}")

    OUT.mkdir(exist_ok=True)
    system = draw_font("ui_regular", 22) if "ui_regular" in families else QFont(ui_font_family(), 22)
    system = QFont(ui_font_family())
    system.setPixelSize(22)

    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    # латиница должна отличаться от системной => рукописный шрифт реально применился
    latin_hand = render("Hello Clicky", draw_font("hand", 22))
    latin_system = render("Hello Clicky", system)
    latin_hand.save(str(OUT / "font_hand_latin.png"))
    print(f"   латиница рукописным: {signature(latin_hand)}")
    print(f"   латиница системным : {signature(latin_system)}")
    check("рукописный шрифт применяется к латинице",
          signature(latin_hand) != signature(latin_system))

    # кириллица: цепочка семейств должна дать настоящие буквы, а не квадратики
    cyr_hand = render("Привет, я Clicky", draw_font("hand", 22))
    cyr_system = render("Привет, я Clicky", system)
    cyr_hand.save(str(OUT / "font_hand_cyrillic.png"))
    print(f"   кириллица рукописным: {signature(cyr_hand)}")
    print(f"   кириллица системным : {signature(cyr_system)}")
    check("русский текст читается (не квадратики)", not looks_like_boxes(cyr_hand))
    check("кириллица берётся из кириллического шрифта",
          abs(signature(cyr_hand)[2] - signature(cyr_system)[2]) < 400,
          f"{signature(cyr_hand)[2]} против {signature(cyr_system)[2]}")

    text = render("Заголовок", draw_font("ui_semibold", 26, weight=600))
    text.save(str(OUT / "font_ui_cyrillic.png"))
    check("аккуратный шрифт для листов работает", not looks_like_boxes(text))

    print("PROBE DRAW FONTS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
