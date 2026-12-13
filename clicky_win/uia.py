"""UI Automation: точная рамка элемента под указателем (аналог DOM-подсветки).

Путь: WindowFromPoint -> ElementFromHandle (работ надёжно) -> спуск по
RawViewWalker к наименьшему дочернему элементу, накрывающему точку. Для
браузера это узел страницы (Chrome/Edge включают accessibility под UIA-запросом),
для обычных приложений — кнопка/поле/список. UIA недоступен/отказал — None,
оверлей рисует кольцо.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.windll.user32
ole32 = ctypes.oledll.ole32

_automation = None
_init_failed = False
_lock = threading.Lock()
_com = threading.local()


def _ensure_thread_com() -> bool:
    if getattr(_com, "ok", False):
        return True
    try:
        ole32.CoInitializeEx(None, 2)  # STA — UIA капризна к MTA
    except OSError:
        # уже инициализирован (в Qt-потоке так и есть) или RPC_E_CHANGED_MODE — не страшно:
        # любой реальный сбой COM проявится ниже и вернёт None (оверлей рисуется кольцом).
        pass
    except Exception:
        pass
    _com.ok = True
    return True


def _get_automation():
    global _automation, _init_failed
    with _lock:
        if _automation is not None or _init_failed:
            return _automation
        try:
            import comtypes
            try:
                from comtypes.gen import UIAutomationClient as gen
            except ImportError:
                import comtypes.client
                comtypes.client.GetModule("UIAutomationCore.dll")  # ген/кэш-код
                from comtypes.gen import UIAutomationClient as gen
            _automation = comtypes.CoCreateInstance(
                gen.CUIAutomation._reg_clsid_, interface=gen.IUIAutomation)
        except Exception:
            _init_failed = True
            _automation = None
        return _automation


def _rect_contains_xy(rect, x: int, y: int) -> bool:
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


def _children(walker, element, limit: int = 80):
    """Дети элемента; NULL COM-указатели/исключения завершают перебор."""
    try:
        child = walker.GetFirstChildElement(element)
    except Exception:
        return
    count = 0
    while count < limit:
        if child is None:
            return
        try:
            if not bool(child):  # NULL COM-указатель = конец
                return
        except Exception:
            return
        yield child
        count += 1
        try:
            child = walker.GetNextSiblingElement(child)
        except Exception:
            return


def _rect_of(element):
    try:
        rect = element.CurrentBoundingRectangle
        if rect is None:
            return None
        left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
        if right <= left or bottom <= top:
            return None
        return (left, top, right, bottom)
    except Exception:
        return None


def _window_at_point(x: int, y: int):
    """HWND видимого окна под точкой.

    WindowFromPoint в RDP/удалённых сессиях иногда возвращает служебное
    окно ввода (Input Capture Window) вместо реального окна под точкой —
    тогда перебираем видимые окна с рамками сами и берём верхнее
    накрывающее (z-порядок: от верхнего к нижнему).
    """
    class POINTW(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    point = POINTW(x, y)
    hwnd = user32.WindowFromPoint(point)
    if not hwnd:
        return None
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(wt.HWND(hwnd), cls, 64)
    title_len = user32.GetWindowTextLengthW(wt.HWND(hwnd))
    # служебные окна-перехватчики ввода: рамка не та, что у реального окна
    if cls.value in ("IHWindowClass", "TscShellContainerClass",
                     "Windows.UI.Composition.DesktopWindowContentBridge",
                     "ApplicationFrameWindow") and title_len == 0:
        found = []

        def enum_cb(handle, _lparam):
            if not user32.IsWindowVisible(handle):
                return True
            rect = wt.RECT()
            if not user32.GetWindowRect(handle, ctypes.byref(rect)):
                return True
            if rect.left <= x < rect.right and rect.top <= y < rect.bottom:
                found.append(int(handle))
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                          ctypes.c_void_p)
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        # EnumWindows идёт сверху вниз по z-порядку — первое и есть верхнее
        for candidate in found:
            cand_cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(wt.HWND(candidate), cand_cls, 64)
            # пропускаем сами служебные и невидимые каркасы
            if cand_cls.value in ("IHWindowClass", "TscShellContainerClass"):
                continue
            if candidate != int(hwnd):
                return candidate
    return int(hwnd)


def element_frame_at(physical_x: float, physical_y: float) -> tuple | None:
    """Точная рамка (left, top, right, bottom) элемента под физической точкой."""
    if not _ensure_thread_com():
        return None
    automation = _get_automation()
    if automation is None:
        return None
    x, y = int(physical_x), int(physical_y)
    try:
        hwnd = _window_at_point(x, y)
        if not hwnd:
            return None
        root_hwnd = user32.GetAncestor(wt.HWND(hwnd), 2)  # GA_ROOT
        if not root_hwnd:
            root_hwnd = hwnd
        try:
            root = automation.ElementFromHandle(wt.HWND(int(root_hwnd) & 0xFFFFFFFF))
        except Exception:
            return None
        if root is None or not bool(root):
            return None

        walker = automation.RawViewWalker
        current = root
        best_rect = _rect_of(root)
        if best_rect is None or not _rect_contains_xy(best_rect, x, y):
            return None

        for _ in range(9):  # спуск: наименьший накрывающий потомок
            chosen, chosen_area = None, None
            for child in _children(walker, current):
                rect = _rect_of(child)
                if rect is None or not _rect_contains_xy(rect, x, y):
                    continue
                area = (rect[2] - rect[0]) * (rect[3] - rect[1])
                if chosen_area is None or area < chosen_area:
                    chosen, chosen_area = child, area
            if chosen is None or chosen_area is None:
                break
            cur_area = (best_rect[2] - best_rect[0]) * (best_rect[3] - best_rect[1])
            if chosen_area >= cur_area:  # глубже уже не мельче
                break
            best_rect = _rect_of(chosen)
            if best_rect is None:
                break
            current = chosen
        width = best_rect[2] - best_rect[0]
        height = best_rect[3] - best_rect[1]
        if width < 12 or height < 8 or width > 6000 or height > 4000:
            return None
        return best_rect
    except Exception:
        return None
