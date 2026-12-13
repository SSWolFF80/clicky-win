"""Ручная проверка invoke_by_name после нескольких UIA-обзоров (имитация агента)."""

import ctypes
import ctypes.wintypes as wt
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
    hwnd = cands[0]
    user32.ShowWindow(hwnd, 6)
    time.sleep(0.4)
    user32.ShowWindow(hwnd, 9)
    time.sleep(0.4)
    user32.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(0.8)

    from clicky_win import desktop_actions as da
    from clicky_win import uia as _u

    def zoom_state() -> tuple[int, int]:
        automation = _u._get_automation()
        root = automation.ElementFromHandle(wt.HWND(hwnd))
        walker = automation.RawViewWalker
        queue = [(root, 0)]
        seen = 0
        visible = total = 0
        while queue and seen < 15000:
            element, depth = queue.pop(0)
            seen += 1
            try:
                name = element.CurrentName or ""
                if "zoom" in name.lower():
                    total += 1
                    try:
                        off = element.CurrentIsOffscreen
                    except Exception:
                        off = True
                    if not off:
                        visible += 1
            except Exception:
                pass
            if depth < 16:
                for child in _u._children(walker, element, limit=200):
                    queue.append((child, depth + 1))
        return visible, total

    print(f"до: Zoom {zoom_state()}")
    da.find_element("File", limit=3, hwnd=hwnd)
    da.find_element("View", limit=3, hwnd=hwnd)
    ok, msg = da.invoke_by_name("View", hwnd=hwnd)
    print(f"invoke_by_name: {ok} | {msg}")
    time.sleep(1.5)
    print(f"после: Zoom {zoom_state()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
