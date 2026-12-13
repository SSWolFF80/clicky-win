"""Контекст рабочего стола: что сейчас открыто и на переднем плане.

Аналог «app context» оригинального HeyClicky: модель знает, в каком приложении
живёт вопрос. Только Win32 (user32/psapi), без зависимостей.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowTextLengthW.restype = ctypes.c_int

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_WS_EX_TOOLWINDOW = 0x00000080
_MAX_TITLE = 200


def _window_text(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if not length:
        return ""
    buf = ctypes.create_unicode_buffer(min(length, _MAX_TITLE) + 1)
    user32.GetWindowTextW(hwnd, buf, _MAX_TITLE + 1)
    return buf.value.strip()


def _process_name(pid: int) -> str:
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wt.DWORD(260)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1]
        return ""
    finally:
        kernel32.CloseHandle(handle)


def frontmost() -> dict | None:
    """{'title','exe','hwnd'} окна на переднем плане или None."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    title = _window_text(hwnd)
    return {"hwnd": int(hwnd) & 0xFFFFFFFF, "title": title,
            "exe": _process_name(pid.value) if pid.value else "", "pid": pid.value}


def visible_windows(limit: int = 12) -> list[dict]:
    """Заметные окна пользователя (без служебных tool-окон), сверху вниз по Z."""
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    found: list[dict] = []

    def cb(hwnd, lparam):
        if len(found) >= limit:
            return False
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindowLongW(hwnd, -20) & _WS_EX_TOOLWINDOW:
            return True
        title = _window_text(hwnd)
        if not title:
            return True
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left < 120 or r.bottom - r.top < 90:  # мелочь типа тултипов
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append({"title": title, "exe": _process_name(pid.value) if pid.value else ""})
        return True

    user32.EnumWindows(proc(cb), 0)
    return found


def desktop_context() -> str:
    """Короткий текстовый блок для промпта: передний план + открытые окна."""
    try:
        front = frontmost()
        if not front:
            return ""
        lines = [f"передний план: {front['exe'] or '?'} — «{front['title']}»"]
        others = [w for w in visible_windows(9)
                  if w["title"] != front["title"]][:8]
        if others:
            lines.append("открытые окна: " + "; ".join(
                f"{w['exe'].rsplit('.', 1)[0] if w['exe'] else '?'}: {w['title']}"
                for w in others))
        return "\n".join(lines)
    except Exception:
        return ""
