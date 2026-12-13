"""Computer-use: агент сам кликает, печатает, нажимает клавиши и работает с
элементами интерфейса через UI Automation.

Координаты — ФИЗИЧЕСКИЕ пиксели виртуального стола (как в тегах POINT и на
скриншоте зрения). Мышь/клавиатура — SendInput (user32), элементы — UIA
(InvokePattern/ValuePattern + поиск по имени). Всё вызывается из рабочего
потока агента; COM инициализируется по потоку (см. uia._ensure_thread_com).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.windll.user32

# --- SendInput-константы --------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

_UIA_INVOKE_ID = 10000
_UIA_VALUE_ID = 10002
_UIA_TOGGLE_ID = 10009
_UIA_EXPAND_ID = 10005
_UIA_SELECTITEM_ID = 10010

MOUSE_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}

_VK = {
    "ctrl": 0x11, "control": 0x11, "lctrl": 0xA2, "shift": 0x10, "lshift": 0xA0,
    "alt": 0x12, "win": 0x5B, "meta": 0x5B, "cmd": 0x5B, "esc": 0x1B, "escape": 0x1B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28, "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D,
    "printscreen": 0x2C,
}
for _i in range(12):
    _VK[f"f{_i + 1}"] = 0x70 + _i

ULONG_PTR = ctypes.c_ulonglong


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_uint), ("dwFlags", ctypes.c_uint),
                ("time", ctypes.c_uint), ("dwExtraInfo", ULONG_PTR)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_uint), ("time", ctypes.c_uint),
                ("dwExtraInfo", ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_uint), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint), ("union", _INPUT_UNION)]


def _mouse_input(flags: int) -> _INPUT:
    inp = _INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dwFlags = flags
    return inp


def _key_input(vk: int, scan: int, flags: int) -> _INPUT:
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    inp.union.ki.wScan = scan
    inp.union.ki.dwFlags = flags
    return inp


def _send(inputs: list[_INPUT]) -> int:
    if not inputs:
        return 0
    array = (_INPUT * len(inputs))(*inputs)
    return int(user32.SendInput(len(inputs), ctypes.byref(array), ctypes.sizeof(_INPUT)))


# ------------------------------------------------------------------ мышь/клавиши


def click(physical_x: float, physical_y: float, button: str = "left",
          double: bool = False) -> str:
    """Двигает курсор в физическую точку и делает клик (можно двойной/правый)."""
    button = (button or "left").lower()
    down, up = MOUSE_BUTTONS.get(button, MOUSE_BUTTONS["left"])
    x, y = int(round(physical_x)), int(round(physical_y))
    user32.SetCursorPos(x, y)
    time.sleep(0.02)
    _send([_mouse_input(MOUSEEVENTF_MOVE)])
    times = 2 if double else 1
    for _ in range(times):
        _send([_mouse_input(down)])
        _send([_mouse_input(up)])
        if times > 1:
            time.sleep(0.06)
    kind = {"left": "ЛКМ", "right": "ПКМ", "middle": "СКМ"}.get(button, button)
    return f"клик {kind}{'' if not double else ' (двойной)'} в ({x},{y})"


def type_text(text: str) -> str:
    """Вводит текст в текущее фокусное поле через SendInput (кириллица тоже)."""
    if not text:
        return "нечего вводить"
    encoded = text.encode("utf-16-le")
    inputs: list[_INPUT] = []
    for i in range(0, len(encoded), 2):
        code = int.from_bytes(encoded[i:i + 2], "little")
        inputs.append(_key_input(0, code, KEYEVENTF_UNICODE))
        inputs.append(_key_input(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    sent = _send(inputs)
    return f"введено {len(text)} символов (событий клавиатуры отправлено: {sent})"


def parse_combo(combo: str) -> list[int] | None:
    """'ctrl+shift+s' / 'enter' -> список VK-кодов (модификаторы первыми)."""
    parts = [p.strip().lower() for p in str(combo).replace(" ", "").split("+") if p.strip()]
    if not parts:
        return None
    codes: list[int] = []
    for part in parts:
        if part in _VK:
            codes.append(_VK[part])
        elif len(part) == 1:
            codes.append(ord(part.upper()))
        else:
            return None
    return codes


def press_key(combo: str) -> str:
    """Нажимает комбинацию или одиночную клавишу (например 'ctrl+s', 'enter')."""
    codes = parse_combo(combo)
    if not codes:
        return f"неизвестная клавиша/комбинация: {combo!r}"
    down = [_key_input(vk, 0, 0) for vk in codes]
    up = [_key_input(vk, 0, KEYEVENTF_KEYUP) for vk in reversed(codes)]
    _send(down + up)
    return f"нажато: {combo}"


# -------------------------------------------------------------- UIA-элементы


def _element_at(physical_x: float, physical_y: float):
    """Возвращает (элемент, рамка) наименьшего UIA-элемента под точкой."""
    from . import uia as _u
    if not _u._ensure_thread_com():
        return None, None
    automation = _u._get_automation()
    if automation is None:
        return None, None
    x, y = int(physical_x), int(physical_y)
    try:
        class _P(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        hwnd = user32.WindowFromPoint(_P(x, y))
        if not hwnd:
            return None, None
        root_hwnd = user32.GetAncestor(wt.HWND(hwnd), 2) or hwnd
        try:
            root = automation.ElementFromHandle(wt.HWND(int(root_hwnd) & 0xFFFFFFFF))
        except Exception:
            return None, None
        if root is None or not bool(root):
            return None, None
        walker = automation.RawViewWalker
        current, best = root, _u._rect_of(root)
        if best is None or not _u._rect_contains_xy(best, x, y):
            return None, None
        for _ in range(7):
            chosen, area = None, None
            for child in _u._children(walker, current):
                rect = _u._rect_of(child)
                if rect is None or not _u._rect_contains_xy(rect, x, y):
                    continue
                size = (rect[2] - rect[0]) * (rect[3] - rect[1])
                if area is None or size < area:
                    chosen, area, current_child = child, size, child
            if chosen is None or area is None:
                break
            cur_area = (best[2] - best[0]) * (best[3] - best[1])
            if area >= cur_area:
                break
            best = _u._rect_of(chosen)
            if best is None:
                break
            current = chosen
        return current, best
    except Exception:
        return None, None


def _name_and_type(element) -> tuple[str, str]:
    try:
        name = element.CurrentName or ""
    except Exception:
        name = ""
    try:
        ctype = element.CurrentLocalizedControlType or ""
    except Exception:
        ctype = ""
    return name, ctype


def _has_activatable(element) -> bool:
    """Есть ли у элемента любой «боевой» паттерн (Invoke/Expand/Toggle/Select)."""
    for pid in (_UIA_INVOKE_ID, _UIA_EXPAND_ID, _UIA_TOGGLE_ID, _UIA_SELECTITEM_ID):
        try:
            pat = element.GetCurrentPattern(pid)
            if pat is not None and bool(pat):
                return True
        except Exception:
            pass
    return False


def _click_async(x: float, y: float, button: str = "left",
                 double: bool = False) -> None:
    """Клик мышью в отдельном короткоживущем потоке.

    SendInput после UIA-обзора (COM STA) в том же потоке «мёртв»: сообщение
    не доходит до XAML-приложений (Win11-блокнот: клик по View молча
    пропадает). Чистый поток без COM доставляет клик как рукой. Так же
    устроен drive оригинала: действия мышью идут своим контуром.
    """
    import threading

    threading.Thread(target=click, args=(x, y, button, double),
                     daemon=True).start()


def _activate(element, label: str) -> tuple[bool, str]:
    """Пытается «нажать» элемент доступным ему UIA-паттерном.

    Порядок важен: у пункта меню (menu item) бывает и Invoke, и ExpandCollapse.
    Invoke «срабатывает» без ошибки, но XAML-флайаут не раскрывает (Win11-блокнот:
    View молча ничего не делает). Поэтому для пунктов меню Expand пробуем ПЕРВЫМ,
    и только если его нет — Invoke.
    """
    try:
        from comtypes.gen import UIAutomationClient as gen
    except Exception as error:
        return False, f"UIA недоступен: {error.__class__.__name__}"
    label = label or "элемент"
    is_menu = False
    try:
        ctype = (element.CurrentLocalizedControlType or "").lower()
        is_menu = "menu" in ctype
    except Exception:
        pass
    order = [_UIA_EXPAND_ID, _UIA_INVOKE_ID] if is_menu \
        else [_UIA_INVOKE_ID, _UIA_EXPAND_ID]
    if _UIA_EXPAND_ID in order:
        try:
            pat = element.GetCurrentPattern(_UIA_EXPAND_ID)
            if pat is not None and bool(pat):
                pat.QueryInterface(
                    gen.IUIAutomationExpandCollapsePattern).Expand()
                return True, f"развернул «{label}» (меню)"
        except Exception:
            pass
    if _UIA_INVOKE_ID in order:
        try:
            pat = element.GetCurrentPattern(_UIA_INVOKE_ID)
            if pat is not None and bool(pat):
                pat.QueryInterface(gen.IUIAutomationInvokePattern).Invoke()
                return True, f"нажал «{label}» (Invoke)"
        except Exception:
            pass
    try:
        pat = element.GetCurrentPattern(_UIA_TOGGLE_ID)
        if pat is not None and bool(pat):
            pat.QueryInterface(gen.IUIAutomationTogglePattern).Toggle()
            return True, f"переключил «{label}» (Toggle)"
    except Exception:
        pass
    try:
        pat = element.GetCurrentPattern(_UIA_SELECTITEM_ID)
        if pat is not None and bool(pat):
            pat.QueryInterface(gen.IUIAutomationSelectionItemPattern).Select()
            return True, f"выбрал «{label}»"
    except Exception:
        pass
    return False, f"«{label}» не умеет Invoke/Expand/Toggle/Select"


def invoke(physical_x: float, physical_y: float) -> tuple[bool, str]:
    """«Нажимает» UIA-элемент под точкой любым доступным способом.

    Пробует Invoke, ExpandCollapse (пункты меню), Toggle, SelectionItem. Если у
    элемента прямо под точкой нет ни одного такого паттерна (например, попали во
    внутреннюю подпись кнопки), поднимаемся к предкам — так клик по надписи кнопки
    всё равно «нажимает» саму кнопку.

    Выполняется в отдельном короткоживущем потоке: после UIA-обзора (COM STA)
    в этом же потоке SendInput-клик до XAML-приложений не доходит.
    """
    import threading

    result: dict = {}

    def _run() -> None:
        result["r"] = _invoke_impl(physical_x, physical_y)

    thread = threading.Thread(target=_run)
    thread.start()
    thread.join(timeout=10)
    return result.get("r", (False, "клик не выполнился"))


def _invoke_impl(physical_x: float, physical_y: float) -> tuple[bool, str]:
    element, _rect = _element_at(physical_x, physical_y)
    if element is None:
        return False, "под точкой нет элемента"
    from . import uia as _u
    automation = _u._get_automation()
    walker = automation.RawViewWalker if automation is not None else None
    current = element
    last_label = ""
    for _ in range(6):
        name, ctype = _name_and_type(current)
        last_label = name or ctype or last_label
        # пункты меню XAML молчат на Invoke/Expand — открываем настоящим
        # кликом, как человек (оригинальный drive так и делает); мы и так
        # в чистом потоке (обёртка invoke) — кликаем напрямую
        if "menu" in (ctype or "").lower():
            click(physical_x, physical_y)
            return True, f"кликнул «{last_label}» (меню)"
        ok, message = _activate(current, name or ctype)
        if ok:
            return True, message
        if walker is None:
            break
        try:
            parent = walker.GetParentElement(current)
            if parent is None or not bool(parent):
                break
            current = parent
        except Exception:
            break
    return False, f"«{last_label}» не умеет Invoke/Expand/Toggle/Select"


def invoke_by_name(name: str, hwnd: int | None = None) -> tuple[bool, str]:
    """Находит элемент по (части) имени и сразу его «нажимает» — без координат.

    Надёжнее координатного invoke_element: не зависит от DPI и перекрытия окон.
    Ищет в окне hwnd (или в переднем), берёт первый элемент с паттерном действия.

    ВАЖНО: выполняется в отдельном короткоживущем потоке. Если поток уже
    «трогал» UIA (COM STA), SendInput-клик из него молча не доходит до
    XAML-приложений (Win11-блокнот: меню View не раскрывается). Чистый поток
    без COM-истории доставляет клик всегда.
    """
    import threading

    result: dict = {}

    def _run() -> None:
        result["r"] = _invoke_by_name_impl(name, hwnd)

    thread = threading.Thread(target=_run)
    thread.start()
    thread.join(timeout=10)
    return result.get("r", (False, "клик не выполнился"))


def _invoke_by_name_impl(name: str, hwnd: int | None = None) -> tuple[bool, str]:
    if not name:
        return False, "пустое имя элемента"
    from . import uia as _u

    if not _u._ensure_thread_com():
        return False, "UIA недоступен"
    automation = _u._get_automation()
    if automation is None:
        return False, "UIA недоступен"
    target = hwnd
    if not target:
        from .context import frontmost
        front = frontmost()
        target = front.get("hwnd") if front else None
    if not target:
        return False, "не удалось определить окно"
    try:
        root = automation.ElementFromHandle(wt.HWND(int(target) & 0xFFFFFFFF))
    except Exception:
        return False, "окно недоступно через UIA"
    if root is None or not bool(root):
        return False, "окно недоступно через UIA"
    needle = name.strip().lower()
    walker = automation.RawViewWalker
    queue: list[tuple] = [(root, 0)]
    seen = 0
    matched_unactivatable = False
    while queue and seen < 15000:
        element, depth = queue.pop(0)
        seen += 1
        if element is None or not bool(element):
            continue
        el_name, _ctype = _name_and_type(element)
        if el_name and needle in el_name.lower():
            if _has_activatable(element):
                # Пункты меню XAML (Win11-блокнот и др.) молчат на Invoke и
                # Expand: паттерн «срабатывает», а флайаут не выпадает. Как в
                # оригинале (drive-режим водит мышью как человек), меню
                # надёжнее открывать настоящим кликом по центру пункта —
                # и клик идёт отдельным потоком (COM-поток глушит SendInput).
                ctype_l = (_ctype or "").lower()
                if "menu" in ctype_l:
                    rect = _u._rect_of(element)
                    if rect:
                        cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
                        # мы и так в чистом потоке (обёртка invoke_by_name) —
                        # кликаем напрямую
                        click(cx, cy)
                        return True, f"кликнул «{el_name}» (меню)"
                return _activate(element, el_name)
            matched_unactivatable = True
        if depth < 16:
            for child in _u._children(walker, element, limit=200):
                queue.append((child, depth + 1))
    if matched_unactivatable:
        return False, f"элемент «{name}» найден, но не поддерживает действие"
    return False, f"элемент «{name}» не найден в окне"


def set_text(physical_x: float, physical_y: float, text: str) -> tuple[bool, str]:
    """Пишет текст в поле под точкой через UIA ValuePattern (без фокуса)."""
    element, _rect = _element_at(physical_x, physical_y)
    if element is None:
        return False, "под точкой нет элемента"
    name, ctype = _name_and_type(element)
    try:
        pattern = element.GetCurrentPattern(_UIA_VALUE_ID)
        if pattern is None or not bool(pattern):
            return False, f"поле «{name or ctype}» не поддерживает Value"
        from comtypes.gen import UIAutomationClient as gen
        value_pat = pattern.QueryInterface(gen.IUIAutomationValuePattern)
        value_pat.SetValue(str(text))
        return True, f"в поле «{name or ctype}» записано: {str(text)[:80]}"
    except Exception as error:
        return False, f"set_text не удался: {error.__class__.__name__}"


def find_element(name: str, limit: int = 8, hwnd: int | None = None) -> list[dict]:
    """Ищет элементы с именем, содержащим name, и отдаёт их центры.

    По умолчанию — в переднем окне; если передан hwnd, ищем именно в этом окне
    (например, в панели задач Shell_TrayWnd).
    """
    if not name:
        return []
    from . import uia as _u

    if not _u._ensure_thread_com():
        return []
    automation = _u._get_automation()
    if automation is None:
        return []
    target_hwnd = hwnd
    if not target_hwnd:
        from .context import frontmost
        front = frontmost()
        target_hwnd = front.get("hwnd") if front else None
    if not target_hwnd:
        return []
    try:
        root = automation.ElementFromHandle(wt.HWND(int(target_hwnd) & 0xFFFFFFFF))
    except Exception:
        return []
    if root is None or not bool(root):
        return []
    needle = name.strip().lower()
    # XAML-приложения Win11 отдают именованное дерево по RawView; ControlView пуст.
    walker = automation.RawViewWalker
    found: list[dict] = []
    queue: list[tuple] = [(root, 0)]
    visited = 0
    while queue and visited < 15000 and len(found) < limit:
        element, depth = queue.pop(0)
        visited += 1
        el_name, el_type = _name_and_type(element)
        rect = _u._rect_of(element)
        if el_name and needle in el_name.lower() and rect is not None:
            invokable = _has_activatable(element)
            found.append({
                "name": el_name,
                "type": el_type,
                "x": (rect[0] + rect[2]) // 2,
                "y": (rect[1] + rect[3]) // 2,
                "frame": rect,
                "invokable": invokable,
            })
        if depth < 16:
            for child in _u._children(walker, element, limit=200):
                queue.append((child, depth + 1))
    return found
