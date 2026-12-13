"""Проверка UIA-обводок на калькуляторе (видимое окно своей сессии).

Калькулятор поднимается сам, не перекрыт и не сворачивается — на нём видно,
ложится ли рамка на настоящие элементы (кнопки, дисплей).

  python tests_manual\\live_calc_uia.py
"""

import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    import ctypes.wintypes as wt

    user32 = ctypes.windll.user32
    proc = subprocess.Popen(["calc.exe"])
    time.sleep(2.5)

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                      ctypes.c_void_p)
    target = None

    def cb(hwnd, _lparam):
        nonlocal target
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if cls.value == "CalcFrame" and rect.left > -30000:
            target = (int(hwnd), (rect.left, rect.top, rect.right, rect.bottom))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not target:
        print("окно калькулятора не найдено")
        proc.kill()
        return 1
    hwnd, (left, top, right, bottom) = target
    print(f"калькулятор: hwnd={hwnd} ({left},{top})-({right},{bottom})")

    from clicky_win.uia import element_frame_at

    points = [
        ("заголовок", (left + right) // 2, top + 15),
        ("дисплей", (left + right) // 2, top + 90),
        ("кнопки середина", (left + right) // 2, (top + bottom) // 2),
        ("низ (кнопки)", (left + right) // 2, bottom - 30),
    ]
    ok = 0
    for label, x, y in points:
        frame = element_frame_at(x, y)
        if frame:
            fw, fh = frame[2] - frame[0], frame[3] - frame[1]
            inside = (frame[0] >= left - 5 and frame[2] <= right + 5
                      and frame[1] >= top - 5 and frame[3] <= bottom + 5)
            print(f"  {label} ({x},{y}): {frame} {fw}x{fh} "
                  + ("ВНУТРИ" if inside else "МИМО"))
            if inside:
                ok += 1
        else:
            print(f"  {label} ({x},{y}): нет рамки")
    print(f"итог: {ok}/{len(points)} рамок внутри калькулятора")
    proc.kill()
    return 0 if ok == len(points) else 1


if __name__ == "__main__":
    raise SystemExit(main())
