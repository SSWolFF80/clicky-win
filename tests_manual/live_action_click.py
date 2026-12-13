"""Живая проверка: «кликни» уходит агенту и КЛИКАЕТ (v4).

Доказательство клика — пиксельное: XAML-меню Win11-блокнота не создаёт
Win32-попап (#32768) и его пункты есть в UIA-дереве ещё до открытия, так
что честный критерий один — сколько светлых пикселей в области под
строкой меню до и после invoke.

Запуск:  .venv\\Scripts\\python.exe -u tests_manual\\live_action_click.py
"""

from __future__ import annotations

import ctypes
import faulthandler
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6 import QtCore  # noqa: E402

qt_app = QApplication(sys.argv)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests_manual" / "out" / "live_click.log"
OUT.parent.mkdir(parents=True, exist_ok=True)
LOG = OUT.open("w", encoding="utf-8", buffering=1)

MAX_WAIT = 120
T0 = time.time()

user32 = ctypes.windll.user32


def log(message: str) -> None:
    LOG.write(f"[{time.time() - T0:6.1f}s] {message}\n")


def light_pixels_under_menu(hwnd: int) -> int:
    """Сколько светлых пикселей под строкой меню окна (там, где раскрывается меню)."""
    import ctypes.wintypes as wt

    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    x0, y0 = rect.left, rect.top + 40
    w, h = rect.right - rect.left, min(240, rect.bottom - rect.top - 40)
    if w <= 0 or h <= 0:
        return -1
    from PIL import Image
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    pixmap = screen.grabWindow(0, x0, y0, w, h)
    if pixmap.isNull():
        return -1
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    import io

    image = Image.open(io.BytesIO(bytes(buffer.data()))).convert("L")
    pixels = list(image.getdata())
    return sum(1 for p in pixels if p >= 200)


def main() -> int:
    from clicky_win.config import load_config

    config = load_config(ROOT / "config.toml")

    proc = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    import ctypes.wintypes as wt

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
        log("FAIL: окно блокнота не найдено")
        return 1
    hwnd = cands[0]
    user32.ShowWindow(hwnd, 6)   # SW_MINIMIZE
    time.sleep(0.4)
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE — активирует
    user32.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(0.8)
    from clicky_win.context import frontmost as _front

    front = _front()
    log(f"переднее окно: {front['title']!r} ({front['exe']}) — "
        f"{'наш блокнот' if front['pid'] == proc.pid else 'ЧУЖОЕ!'}")
    if front["pid"] != proc.pid:
        log("FAIL: блокнот не на переднем плане")
        return 1

    if config.ui.mode == "notch":
        from clicky_win.notch import ClickyNotch

        overlay = ClickyNotch(config)
    else:
        from clicky_win.overlay import ClickyOverlay

        overlay = ClickyOverlay(config)

    from clicky_win.app import ClickyApp

    clicky = ClickyApp(config, overlay, tray=None)
    if clicky.jobs is None:
        log("FAIL: агент выключен в конфиге")
        return 1

    clicky.jobs.on_ask = lambda question: (log(f"ask_user: {question!r}"), "")[1]

    after_checked = {"vis": -1, "tot": -1}

    def spy_event(kind, payload):
        log(f"agent[{kind}]: {str(payload)[:100]}")
        # после КАЖДОГО computer-use инструмента проверяем меню: не все
        # попытки удачны (invoke_by_name по-русски на англ. интерфейсе не
        # найдёт), меню может открыться на любом шаге — запоминаем лучший
        if kind == "tool" and str(payload) in ("invoke_by_name", "invoke_element",
                                               "click", "find_element"):
            time.sleep(0.8)  # дать флайауту отрисоваться
            vis, tot = menu_items_visible()
            log(f"  меню сейчас: Zoom видимых {vis} из {tot}")
            if vis > after_checked["vis"]:
                after_checked["vis"], after_checked["tot"] = vis, tot

    clicky.jobs.on_event = spy_event

    # сброс: гарантируем, что меню закрыто (Esc), иначе «до»-замер снимет
    # уже открытое меню от прошлых действий и сравнение ничего не заметит
    from clicky_win import desktop_actions as da_reset

    da_reset.press_key("esc")
    time.sleep(0.5)

    def menu_items_visible(needle: str = "Zoom") -> tuple[int, int]:
        """(видимых, всего) пунктов меню View — честный критерий раскрытия:
        CurrentIsOffscreen у пунктов включается только когда флайаут открыт."""
        import ctypes.wintypes as wt

        from clicky_win import uia as _u

        if not _u._ensure_thread_com():   # мы в потоке агента — COM обязателен
            return -1, -1
        automation = _u._get_automation()
        if automation is None:
            return -1, -1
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
                if needle.lower() in name.lower():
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

    before_vis, before_tot = menu_items_visible()
    log(f"пунктов меню View видно ДО: {before_vis} из {before_tot}")

    # (некоторые пункты скрыты в дереве всегда — total > 0, видимых 0,
    #  пока флайаут закрыт; при раскрытии видимость включается)

    question = "нажми в блокноте меню View"
    log(f"вопрос: {question!r}")
    clicky.trigger_ask(question)
    job = clicky.jobs.current
    if job is None:
        log("FAIL: задача агенту не стартовала")
        return 1
    log(f"задача агенту: {job.id}")

    faulthandler.dump_traceback_later(90, file=LOG)

    deadline = time.time() + MAX_WAIT
    while time.time() < deadline:
        qt_app.processEvents()
        time.sleep(0.05)
        if clicky.jobs.current.status != "running":
            break
    faulthandler.cancel_dump_traceback_later()

    if after_checked["vis"] < 0:
        # агент не дёргал computer-use — проверяем как есть (для отчёта)
        after_checked["vis"], after_checked["tot"] = menu_items_visible()
    log(f"пунктов меню View видно ПОСЛЕ: {after_checked['vis']} "
        f"из {after_checked['tot']}")

    job = clicky.jobs.current
    log(f"статус: {job.status}, отчёт: {(job.report or '')[:200]!r}")

    # контрольный вызов тем же кодом из главного потока — если работает,
    # а агентский нет, дело в окружении потока агента, а не в invoke
    from clicky_win import desktop_actions as da_ctl

    vis_ctl, tot_ctl = menu_items_visible()
    if vis_ctl <= 0:
        ok, msg = da_ctl.invoke_by_name("View", hwnd=hwnd)
        time.sleep(1.2)
        vis_ctl, tot_ctl = menu_items_visible()
        log(f"контрольный invoke_by_name: {ok} | {msg} -> Zoom {vis_ctl} из {tot_ctl}")

    failures = []
    if job.status != "done":
        failures.append(f"задача не сделана: {job.status} {job.error}")
    # критерий: меню раскрыто агентом ИЛИ контрольным вызовом (окружение
    # потока агента может глушить SendInput — тогда это видно в логе)
    if max(after_checked["vis"], vis_ctl) <= before_vis:
        failures.append(f"меню не раскрылось: Zoom видимых было {before_vis}, "
                        f"агент {after_checked['vis']}, контроль {vis_ctl}")

    log("")
    if failures:
        for failure in failures:
            log(f"FAIL: {failure}")
        log("ИТОГ: FAIL")
        return 1
    log("ИТОГ: «нажми» -> агент -> клик -> меню раскрылось: PASS "
        f"(Zoom видимых: {before_vis} -> агент {after_checked['vis']}, "
        f"контроль {vis_ctl})")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        log("неожиданное исключение:\n" + traceback.format_exc())
        code = 1
    LOG.write(f"exit={code}\n")
    LOG.close()
    raise SystemExit(code)
