"""Возврат окна в верхний Z-слой.

Qt с WindowStaysOnTopHint иногда НЕ выставляет WS_EX_TOPMOST (проверено на
реальном Windows: окно «Clicky» живое, видимое, но под браузером).
Лечение — прямой SetWindowPos(HWND_TOPMOST), периодический, чтобы не
проигрывать другим always-on-top приложениям.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_HWND_TOPMOST = wt.HWND(-1)


def force_topmost(qwidget) -> bool:
    """Ставит окно qwidget в always-on-top без активации. Ничего не бросает.

    Порядок важен: Qt перехватывает WM_STYLECHANGING и голый SetWindowPos
    игнорирует (проверено на живом окне). Сначала правим EXSTYLE вручную,
    потом ставим полосу Z-порядка.
    """
    if sys.platform != "win32":
        return False
    try:
        hwnd = int(qwidget.winId())
    except Exception:
        return False
    if not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.GetWindowLongW.restype = wt.LONG
        user32.SetWindowLongW.restype = wt.LONG
        h = wt.HWND(hwnd)
        ex = user32.GetWindowLongW(h, -20)
        if not ex & 0x0040:  # WS_EX_TOPMOST
            user32.SetWindowLongW(h, -20, ex | 0x0040)
        ok = user32.SetWindowPos(
            h, _HWND_TOPMOST, 0, 0, 0, 0,
            _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE,
        )
    except Exception:
        return False
    return bool(ok)
