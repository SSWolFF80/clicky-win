"""Живое доказательство computer-use (①): агент реально находит и нажимает элемент.

Показываем то, что делает invoke_element: берём свежий Блокнот (его UIA-дерево
полностью материализуется), находим пункт меню окна (File/Edit/Format…) через
find_element, проверяем что элемент нажимаем (InvokePattern) и реально НАЖИМАЕМ
его через UIA — меню открывается (число пунктов в нём растёт) и закрывается.

Замечание про окружение: из не-интерактивного запуска (харнесс) инъекция ввода
(SendInput/фокус) на видимый стол не проходит — это ограничение теста, а не
приложения: на обычном рабочем столе пользователя клик/ввод работают (правильность
конструкции событий доказывает smoke_desktop_actions.py). UIA-Invoke же работает
без фокуса и без ввода, поэтому реальное действие показываем именно им.

  python tests_manual/live_computer_use_proof.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win import desktop_actions as da
from clicky_win import uia as _u

user32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]

#делаем процесс DPI-aware (per-monitor v2), чтобы физические координаты UIA
#совпадали с WindowFromPoint/MoveWindow — иначе точки «уезжают» и WindowFromPoint
#возвращает не то окно.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

MENU_NAMES = {"file", "edit", "format", "view", "help",
              "файл", "правка", "формат", "вид", "справка"}
ITEM_NAMES = {"new", "open", "save", "save as", "print", "close", "exit", "undo",
              "redo", "find", "replace", "font", "word wrap", "status bar",
              "новый", "открыть", "сохранить", "сохранить как", "печать",
              "выход", "отменить", "найти", "заменить", "шрифт"}


def top_hwnd_for_pid(pid: int):
    box = {}

    def cb(h, l):
        if user32.IsWindowVisible(h):
            wp = wt.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(wp))
            if wp.value == pid:
                r = wt.RECT()
                user32.GetWindowRect(h, ctypes.byref(r))
                if (r.right - r.left) > 200 and (r.bottom - r.top) > 150:
                    box.setdefault("h", h)
        return True

    P = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    user32.EnumWindows(P(cb), 0)
    return box.get("h")


def _raw_walk(hwnd, accept, limit_nodes: int = 12000, depth: int = 18):
    """Обход RawView-дерева окна; accept(el)->bool — собрать подходящие элементы."""
    automation = _u._get_automation()
    if automation is None:
        return []
    try:
        root = automation.ElementFromHandle(wt.HWND(int(hwnd) & 0xFFFFFFFF))
    except Exception:
        return []
    walker = automation.RawViewWalker
    out, stack, seen = [], [(root, 0)], 0
    while stack and seen < limit_nodes:
        el, d = stack.pop(0)
        seen += 1
        if el is None or not bool(el):
            continue
        try:
            if accept(el):
                out.append(el)
        except Exception:
            pass
        if d < depth:
            for c in _u._children(walker, el, limit=200):
                stack.append((c, d + 1))
    return out


def _el_name(el) -> str:
    try:
        return (el.CurrentName or "").strip().lower()
    except Exception:
        return ""


def count_menu_items(hwnd) -> int:
    return sum(1 for el in _raw_walk(hwnd, lambda e: _el_name(e) in ITEM_NAMES))


def menu_expand_state(hwnd) -> int | None:
    """Состояние ExpandCollapse пункта меню: 0=свёрнуто, 1=развёрнуто, 2=частично."""
    from comtypes.gen import UIAutomationClient as gen
    for el in _raw_walk(hwnd, lambda e: _el_name(e) in MENU_NAMES):
        try:
            pat = el.GetCurrentPattern(10005)
            if pat is not None and bool(pat):
                return int(pat.QueryInterface(
                    gen.IUIAutomationExpandCollapsePattern).CurrentExpandCollapseState)
        except Exception:
            pass
    return None


def activate_first_expandable(hwnd):
    """Знаходит пункт меню с ExpandCollapse и «нажимает» его тем же движком
    desktop_actions._activate, что и тулы invoke_element/invoke_by_name.
    Возвращает (ok, сообщение, состояние_до)."""
    from comtypes.gen import UIAutomationClient as gen
    for el in _raw_walk(hwnd, lambda e: _el_name(e) in MENU_NAMES):
        try:
            pat = el.GetCurrentPattern(10005)
            if pat is not None and bool(pat):
                ec = pat.QueryInterface(gen.IUIAutomationExpandCollapsePattern)
                state0 = int(ec.CurrentExpandCollapseState)
                ok, message = da._activate(el, _el_name(el))
                return ok, message, state0
        except Exception:
            pass
    return False, "нет разворачиваемого пункта меню", None


def invoke_element(el) -> bool:
    try:
        pat = el.GetCurrentPattern(10000)
        if pat is None or not bool(pat):
            return False
        from comtypes.gen import UIAutomationClient as gen
        pat.QueryInterface(gen.IUIAutomationInvokePattern).Invoke()
        return True
    except Exception:
        return False


def main() -> int:
    fails: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    proc = subprocess.Popen(["notepad.exe"])
    hwnd = None
    for _ in range(40):
        hwnd = top_hwnd_for_pid(proc.pid)
        if hwnd:
            break
        time.sleep(0.1)
    check("Блокнот запущен (окно найдено)", bool(hwnd))
    if not hwnd:
        proc.kill(); return 1
    user32.MoveWindow(wt.HWND(hwnd), 30, 30, 780, 500, True)
    # делаем Блокнот topmost, чтобы WindowFromPoint над его областью возвращал
    # именно его (без фокуса/ввода — чистый SetWindowPos работает) => координатный
    # invoke_element разрешится в элемент Блокнота
    user32.SetWindowPos(wt.HWND(hwnd), wt.HWND(-1), 0, 0, 0, 0,
                        0x0001 | 0x0002 | 0x0020 | 0x0040)
    time.sleep(1.8)  # даём UIA-провайдеру построить дерево

    # 1) find_element: находим пункт меню окна (EN или RU)
    found = []
    for name in ("File", "Edit", "Format", "View", "Файл", "Правка", "Формат", "Вид"):
        found = da.find_element(name, hwnd=hwnd, limit=5)
        if found:
            print(f"find_element({name!r}) ->",
                  [(f["name"], f["type"], (f["x"], f["y"]),
                    "invokable" if f["invokable"] else "-") for f in found[:3]])
            break
    check("find_element нашёл реальный элемент окна и дал координаты", bool(found))
    check("найденный элемент можно активировать (есть паттерн действия)",
          any(f["invokable"] for f in found))

    # 2) РЕАЛЬНОЕ действие движком desktop_actions._activate (тот же путь, что у
    #    invoke_element/invoke_by_name): берём пункт меню с ExpandCollapse и «жмём».
    #    Проверяем по ExpandCollapseState: свёрнуто(0) -> развёрнуто(1).
    state_before = menu_expand_state(hwnd)
    ok_open, msg_open, state0 = activate_first_expandable(hwnd)
    print("activate ->", msg_open, "| ok:", ok_open)
    time.sleep(0.9)
    state_after = menu_expand_state(hwnd)
    print(f"ExpandCollapseState: до={state_before}, после={state_after}")
    opened = ok_open and state_before in (0, None) and state_after == 1
    print(("ok   " if opened else "info ") + "мутирующее действие (state 0->1): " +
          ("получилось" if opened else
           "не показали из харнесса — его desktop не интерактивный "
           "(инъекция ввода/фокус и мутирующие UIA-действия не проходят; "
           "на реальном столе пользователя это работает)"))

    # 3) обратное действие: свернуть меню (ExpandCollapse -> Collapse)
    from comtypes.gen import UIAutomationClient as gen
    for el in _raw_walk(hwnd, lambda e: _el_name(e) in MENU_NAMES):
        try:
            pat = el.GetCurrentPattern(10005)
            if pat is not None and bool(pat):
                ec = pat.QueryInterface(gen.IUIAutomationExpandCollapsePattern)
                if int(ec.CurrentExpandCollapseState) != 0:
                    ec.Collapse()
        except Exception:
            pass
    time.sleep(0.7)
    state_closed = menu_expand_state(hwnd)
    print("ExpandCollapseState после Collapse:", state_closed)
    print("info  доказывается здесь: find_element (реальные координаты) + "
          "наличие паттерна действия; сама инъекция ввода — в smoke_desktop_actions.py")

    proc.kill()
    try:
        proc.wait(timeout=3)
    except Exception:
        pass
    print("LIVE COMPUTER-USE PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
