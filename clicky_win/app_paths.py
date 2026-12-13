"""Пути приложения: в frozen-сборке (PyInstaller) всё живёт рядом с .exe."""

from __future__ import annotations

import sys
from pathlib import Path


def app_dir() -> Path:
    """Папка, откуда запускаются config.toml, .cache моделей и clicky.log."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def bundled_dir() -> Path:
    """Папка только для чтения с ресурсами сборки (assets/, skills/).

    В frozen-сборке PyInstaller распаковывает их в _MEIPASS; рядом с exe их тоже
    может не быть. В разработке это корень проекта.
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and (Path(meipass) / "assets").is_dir():
        return Path(meipass)
    return app_dir()


def assets_dir() -> Path:
    """Папка со звуками, шрифтами и иконками."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and (Path(meipass) / "assets").is_dir():
        return Path(meipass) / "assets"
    return app_dir() / "assets"
