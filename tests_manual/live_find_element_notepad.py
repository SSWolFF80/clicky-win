"""Быстрая живая проверка: видит ли find_element меню «Вид» в блокноте."""

from __future__ import annotations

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
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == proc.pid:
            cands.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not cands:
        print("FAIL: окно не найдено")
        return 1
    hwnd = cands[0]
    user32.SetWindowPos(wt.HWND(hwnd), wt.HWND(-1), 0, 0, 0, 0,
                        0x0002 | 0x0001 | 0x0040)
    user32.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(1.0)
    fg = user32.GetForegroundWindow()
    print(f"переднее окно: {fg} (блокнот {hwnd}) "
          f"{'СОВПАДАЕТ' if int(fg) == hwnd else 'НЕ СОВПАДАЕТ!'}")

    from clicky_win.context import frontmost
    front = frontmost()
    print(f"frontmost(): {front}")

    from clicky_win import desktop_actions as da
    for needle in ("Вид", "Файл", "Правка"):
        found = da.find_element(needle, limit=5)
        print(f"find_element({needle!r}): "
              f"{[(e['name'], e['x'], e['y']) for e in found]}")

    ok, message = da.invoke_by_name("Вид")
    print(f"invoke_by_name('Вид'): {ok} — {message}")
    try:
        proc.kill()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
