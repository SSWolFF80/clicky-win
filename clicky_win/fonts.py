"""Кириллический шрифт для отрисовки текста в Qt.

В собранном exe (PyInstaller) Qt иногда не находит системный шрифт и рисует
кириллицу «квадратиками». Поэтому кладём TTF внутрь сборки и регистрируем его
через QFontDatabase.addApplicationFont — этот путь не зависит от системной
перечислялки шрифтов. Дальше весь UI берёт выбранное семейство из ui_font_family().
"""

from __future__ import annotations

import sys
from pathlib import Path

from .app_paths import app_dir

_CANDIDATE_FILES = ("assets/segoeui.ttf", "assets/tahoma.ttf", "assets/arial.ttf")
_PREFERRED = ("Segoe UI", "Microsoft YaHei UI", "Tahoma", "Arial", "Calibri",
              "DejaVu Sans", "Noto Sans", "Liberation Sans")
_UI_FAMILY: str | None = None
_EMBEDDED: bool = False


def _find_font(name: str) -> Path | None:
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass) / name)          # упакованный ресурс (frozen)
    roots.append(app_dir() / name)                  # рядом с exe / dev
    roots.append(Path(__file__).resolve().parents[1] / name)  # корень проекта (venv)
    for root in roots:
        if root.is_file():
            return root
    return None


def install_ui_font(app) -> str:
    """Зарегистрировать кириллический шрифт и вернуть выбранное семейство.

    Берём семейство прямо из нашего упакованного TTF (applicationFontFamilies):
    его глифы гарантированно есть, без системной подстановки — это и лечит
    квадратики в собранном exe. Если файла нет — подбираем системное семейство.
    """
    global _UI_FAMILY, _EMBEDDED
    from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics

    db = QFontDatabase()
    for name in _CANDIDATE_FILES:
        path = _find_font(name)
        if path is None:
            continue
        try:
            font_id = db.addApplicationFont(str(path))
        except Exception:
            continue
        if font_id >= 0:
            embedded = db.applicationFontFamilies(font_id)
            if embedded:
                _UI_FAMILY = embedded[0]      # семейство из файла — глифы гарантированы
                _EMBEDDED = True
                return _UI_FAMILY

    # файла нет — подбор по системной базе
    _EMBEDDED = False
    families = set(db.families())

    def has_cyrillic(family: str) -> bool:
        try:
            return QFontMetrics(QFont(family, 14)).inFont("Я")
        except Exception:
            return False

    for family in _PREFERRED:
        if family in families and has_cyrillic(family):
            _UI_FAMILY = family
            return family
    for family in sorted(families):
        if has_cyrillic(family):
            _UI_FAMILY = family
            return family
    _UI_FAMILY = "Segoe UI"
    return _UI_FAMILY


def ui_font_family() -> str:
    return _UI_FAMILY or "Segoe UI"


def font_is_embedded() -> bool:
    """True, если выбрано семейство из нашего TTF (кириллица гарантирована)."""
    return _EMBEDDED


# --- шрифты рисовалки из оригинала HeyClicky ---------------------------------
# PatrickHand — «рукописные» подписи на экране (как в рисунках оригинала),
# Barlow — аккуратный UI-текст в пилюлях и шапках окон-листочков.
_DRAW_FAMILIES: dict[str, str] = {}

_DRAW_FILES = {
    "hand": ("assets/ClickyDraw-PatrickHand.ttf", "Patrick Hand"),
    "ui": ("assets/ClickyDraw-Barlow-Medium.ttf", "Barlow Medium"),
    "ui_regular": ("assets/ClickyDraw-Barlow-Regular.ttf", "Barlow"),
    "ui_semibold": ("assets/ClickyDraw-Barlow-SemiBold.ttf", "Barlow SemiBold"),
}


def install_draw_fonts() -> dict[str, str]:
    """Зарегистрировать рукописный и UI-шрифт для рисунков (идемпотентно).

    Требует созданного QApplication: без него QFontDatabase ведёт себя
    непредсказуемо (вплоть до падения), поэтому в selftest без GUI просто
    возвращаем пустую карту.
    """
    global _DRAW_FAMILIES
    if _DRAW_FAMILIES:
        return _DRAW_FAMILIES
    try:
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics

        if QCoreApplication.instance() is None:
            return {}
    except Exception:
        return {}
    db = QFontDatabase()
    for key, (relative, fallback) in _DRAW_FILES.items():
        path = _find_font(relative)
        family = None
        if path is not None:
            try:
                font_id = db.addApplicationFont(str(path))
                families = db.applicationFontFamilies(font_id) if font_id >= 0 else []
                if families:
                    family = families[0]
            except Exception:
                family = None
        if family and not QFontMetrics(QFont(family, 14)).inFont("Я"):
            # в PatrickHand/Barlow кириллица может отсутствовать — тогда рисуем
            # системным: пусть лучше читается, чем «квадратики»
            print(f"[clicky] шрифт {relative} без кириллицы — подпись пойдёт системным")
        _DRAW_FAMILIES[key] = family or ui_font_family()
    return _DRAW_FAMILIES


def draw_font_family(style: str = "hand") -> str:
    """Семейство для рисунка: 'hand' — рукописное, иначе аккуратный UI."""
    if not _DRAW_FAMILIES:
        return ui_font_family()
    if style in ("hand", "title"):
        return _DRAW_FAMILIES.get("hand", ui_font_family())
    return _DRAW_FAMILIES.get("ui", ui_font_family())


def draw_font(style: str = "hand", size_px: float = 16.0,
              weight: int = 500) -> "QFont":
    """QFont с цепочкой семейств: сначала шрифт оригинала, затем кириллический.

    PatrickHand и Barlow — латинские: кириллицу они не содержат, и без цепочки
    русский текст превратился бы в квадратики. Qt берёт недостающие глифы из
    следующего семейства, поэтому латиница рисуется рукописным шрифтом Clicky,
    а русские подписи — системным.
    """
    from PySide6.QtGui import QFont

    family = draw_font_family(style)
    font = QFont(family)
    fallback = ui_font_family()
    if fallback and fallback != family:
        try:
            font.setFamilies([family, fallback])
        except Exception:
            pass
    font.setPixelSize(max(9, int(size_px)))
    from PySide6.QtGui import QFont as _QFont

    font.setWeight(_QFont.Weight.Bold if weight >= 650 else
                   _QFont.Weight.DemiBold if weight >= 600 else _QFont.Weight.Normal)
    return font
