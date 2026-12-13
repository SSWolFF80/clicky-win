"""Диагностика UIA: почему рамка блокнота = весь экран (0,0,1280,800).

В live_own_window_uia рамки элементов вышли 1280x800 (весь стол) вместо
элементов окна. Смотрим, что возвращает _window_at_point: в RDP-сессии
WindowFromPoint может отдать служебное окно, а наш обход EnumWindows
сравнивает candidate != int(hwnd) — если hwnd уже нормальный Notepad,
обход не срабатывает и root = служебное окно.
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ctypes.wintypes as wt

user32 = ctypes.windll.user32

proc = subprocess.Popen(["notepad.exe"])
time.sleep(2.0)

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
cands = []


def cb(hwnd, _):
    if not user32.IsWindowVisible(hwnd):
        return True
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == proc.pid:
        cands.append(int(hwnd))
    return True


user32.EnumWindows(WNDENUMPROC(cb), 0)
if not cands:
    time.sleep(1.5)
    user32.EnumWindows(WNDENUMPROC(cb), 0)
hwnd = cands[0]

rect = wt.RECT()
user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(rect))
print(f"окно блокнота: ({rect.left},{rect.top})-({rect.right},{rect.bottom})")

from clicky_win import uia

x, y = rect.left + 40, rect.top + 20

class POINTW(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

raw = user32.WindowFromPoint(POINTW(x, y))
cls = ctypes.create_unicode_buffer(64)
user32.GetClassNameW(wt.HWND(raw), cls, 64)
title = ctypes.create_unicode_buffer(128)
user32.GetWindowTextW(wt.HWND(raw), title, 128)
print(f"WindowFromPoint({x},{y}) -> hwnd={raw} класс={cls.value!r} "
      f"заголовок={title.value!r}")

got = uia._window_at_point(x, y)
gcls = ctypes.create_unicode_buffer(64)
user32.GetClassNameW(wt.HWND(got), gcls, 64)
print(f"_window_at_point -> hwnd={got} класс={gcls.value!r}")

frame = uia.element_frame_at(x, y)
print(f"element_frame_at -> {frame}")
