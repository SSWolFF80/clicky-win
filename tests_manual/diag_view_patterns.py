"""Какие UIA-паттерны у пункта меню View в Win11-блокноте, и что раскрывает меню."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import io
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

user32 = ctypes.windll.user32


def main() -> int:
    proc = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                      ctypes.c_void_p)
    cands = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == proc.pid:
                cands.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not cands:
        print("нет окна")
        return 1
    hwnd = cands[0]
    user32.ShowWindow(hwnd, 6)
    time.sleep(0.4)
    user32.ShowWindow(hwnd, 9)
    time.sleep(0.4)
    user32.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(0.8)

    from clicky_win import uia as _u

    automation = _u._get_automation()
    root = automation.ElementFromHandle(wt.HWND(hwnd))
    walker = automation.RawViewWalker
    queue = [(root, 0)]
    seen = 0
    view = None
    while queue and seen < 15000:
        element, depth = queue.pop(0)
        seen += 1
        try:
            name = element.CurrentName or ""
        except Exception:
            name = ""
        if name == "View":
            view = element
            break
        if depth < 16:
            for child in _u._children(walker, element, limit=200):
                queue.append((child, depth + 1))
    if view is None:
        print("View не найден")
        return 1

    patterns = []
    for pid, tag in ((10000, "Invoke"), (10005, "ExpandCollapse"),
                     (10048, "Toggle"), (10049, "SelectionItem"),
                     (10024, "LegacyIAccessible")):
        try:
            pat = view.GetCurrentPattern(pid)
            if pat is not None and bool(pat):
                patterns.append(tag)
        except Exception:
            pass
    try:
        ctype = view.CurrentLocalizedControlType
    except Exception:
        ctype = "?"
    print(f"View: тип={ctype!r}, паттерны={patterns}")

    # пробуем Expand, если есть
    if "ExpandCollapse" in patterns:
        from comtypes.gen import UIAutomationClient as gen

        pat = view.GetCurrentPattern(10005)
        pat.QueryInterface(gen.IUIAutomationExpandCollapsePattern).Expand()
        print("Expand() выполнен")
        time.sleep(1.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
