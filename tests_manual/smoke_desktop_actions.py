"""Юнит-смок computer-use: парсер клавиш и построение событий мыши/клавиатуры.

Реальный SendInput подменён — ничего на экране не происходит; проверяем только,
что правильные INPUT-структуры собираются. UIA-часть (invoke/find) покрывается
живым доказательством live_computer_use_proof.py.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win import desktop_actions as da  # noqa: E402


class _FakeUser32:
    def __init__(self):
        self.cursor = None

    def SetCursorPos(self, x, y):
        self.cursor = (x, y)
        return 1

    def SendInput(self, n, ptr, size):  # не вызывается: _send подменён
        return n


fails: list[str] = []


def check(label: str, condition: bool) -> None:
    print(("ok   " if condition else "FAIL ") + label)
    if not condition:
        fails.append(label)


def _mouse_flags(inputs):
    return [i.union.mi.dwFlags for i in inputs if i.type == da.INPUT_MOUSE]


def _key_events(inputs):
    return [(i.union.ki.wVk, i.union.ki.wScan, i.union.ki.dwFlags)
            for i in inputs if i.type == da.INPUT_KEYBOARD]


def main() -> int:
    sent: list = []

    def fake_send(inputs):
        sent.extend(inputs)
        return len(inputs)

    da._send = fake_send
    da.user32 = _FakeUser32()

    # 1) парсер комбинаций
    check("ctrl+s -> [VK_CONTROL, S]", da.parse_combo("ctrl+s") == [0x11, ord("S")])
    check("Enter -> [VK_RETURN]", da.parse_combo("enter") == [0x0D])
    check("alt+tab -> [VK_MENU, VK_TAB]", da.parse_combo("alt+tab") == [0x12, 0x09])
    check("неизвестное имя -> None", da.parse_combo("foobar") is None)

    # 2) одиночный клик ЛКМ
    sent.clear()
    da.user32.cursor = None
    msg = da.click(137, 205)
    flags = _mouse_flags(sent)
    check("SetCursorPos в (137,205)", da.user32.cursor == (137, 205))
    check("MOVE+LEFTDOWN+LEFTUP",
          da.MOUSEEVENTF_MOVE in flags and da.MOUSEEVENTF_LEFTDOWN in flags
          and da.MOUSEEVENTF_LEFTUP in flags)
    check("отчёт про ЛКМ", "ЛКМ" in msg and "(137,205)" in msg)

    # 3) правый клик
    sent.clear()
    da.click(50, 60, button="right")
    flags = _mouse_flags(sent)
    check("RIGHTDOWN+RIGHTUP", da.MOUSEEVENTF_RIGHTDOWN in flags
          and da.MOUSEEVENTF_RIGHTUP in flags)

    # 4) набор текста (кириллица) — по паре Unicode-событий на символ
    sent.clear()
    da.type_text("Ябло")
    keys = _key_events(sent)
    down = [k for k in keys if not (k[2] & da.KEYEVENTF_KEYUP)]
    up = [k for k in keys if k[2] & da.KEYEVENTF_KEYUP]
    codes = [k[1] for k in down]
    check("4 символа -> 4 нажатия+4 отпускания", len(down) == 4 and len(up) == 4)
    check("коды UTF-16 верны", codes == [ord(c) for c in "Ябло"])
    check("флаг UNICODE стоит", all(k[2] & da.KEYEVENTF_UNICODE for k in keys))

    # 5) комбинация: вниз модификатор, вниз клавиша, вверх в обратном порядке
    sent.clear()
    da.press_key("ctrl+k")
    keys = _key_events(sent)
    seq = [(k[0], bool(k[2] & da.KEYEVENTF_KEYUP)) for k in keys]
    check("ctrl+k -> ctrl↓ k↓ k↑ ctrl↑",
          seq == [(0x11, False), (ord("K"), False), (ord("K"), True), (0x11, True)])

    print("SMOKE DESKTOP ACTIONS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
