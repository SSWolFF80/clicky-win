"""Живая проверка UIA-обводок на окне, созданном В НАШЕЙ сессии.

Открывает Блокнот (наследует нашу сессию/пользователя), ждёт, находит окно
и проверяет element_frame_at по точкам его интерфейса. Если рамки ложатся
на настоящие элементы (меню, редактор) — код обводок работает; тогда
«не попадает» у пользователя — это проблема окружения (окна чужой сессии)
или координат модели, а не кода.

  python tests_manual\\live_own_window_uia.py
"""

import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    user32 = ctypes.windll.user32

    # запускаем Блокнот — он будет в нашей сессии и пользователем
    proc = subprocess.Popen(["notepad.exe"])
    time.sleep(2.0)

    # ищем его окно
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    candidates: list[tuple[int, int]] = []  # (hwnd, pid)

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == proc.pid:
            candidates.append((int(hwnd), pid.value))
        return True

    import ctypes.wintypes as wt  # noqa: F401

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not candidates:
        # Win11 notepad — дочерний процесс; ищем по классу и свежему pid через 2 попытки
        time.sleep(1.5)
        candidates.clear()
        user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not candidates:
        print("окно блокнота не найдено (pid", proc.pid, ")")
        return 1

    # выбираем окно-редактор (класс Notepad) или первое
    hwnd = candidates[0][0]
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    print(f"окно: hwnd={hwnd} класс={cls.value}")

    # Блокнот обязан быть ВЕРХНИМ окном: если сверху браузер, точка меню
    # попадает в него, и UIA честно вернёт элемент браузера — тест будет
    # проверять не то окно. Поднимаем и активируем.
    user32.SetWindowPos(wt.HWND(hwnd), wt.HWND(-1), 0, 0, 0, 0,
                        0x0002 | 0x0001 | 0x0040)   # NOMOVE|NOSIZE|SHOWWINDOW
    user32.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(0.6)

    from clicky_win.uia import element_frame_at

    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    print(f"рамка окна: ({rect.left},{rect.top})-({rect.right},{rect.bottom}) {w}x{h}")

    points = [
        ("меню Файл (верх)", rect.left + 40, rect.top + 20),
        ("центр редактора", (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2),
        ("строка состояния (низ)", (rect.left + rect.right) // 2, rect.bottom - 15),
    ]
    ok = 0
    for label, x, y in points:
        frame = element_frame_at(x, y)
        if frame:
            fw, fh = frame[2] - frame[0], frame[3] - frame[1]
            inside = (frame[0] >= rect.left - 5 and frame[2] <= rect.right + 5
                      and frame[1] >= rect.top - 5 and frame[3] <= rect.bottom + 5)
            print(f"  {label} ({x},{y}): {frame} {fw}x{fh} "
                  f"{'ВНУТРИ окна' if inside else 'ВЫЛЕТЕЛО ЗА ОКНО'}")
            if inside:
                ok += 1
        else:
            print(f"  {label} ({x},{y}): рамки нет")
    print(f"итог: {ok}/{len(points)} рамок внутри окна")
    try:
        proc.kill()
    except Exception:
        pass
    return 0 if ok == len(points) else 1


if __name__ == "__main__":
    raise SystemExit(main())
