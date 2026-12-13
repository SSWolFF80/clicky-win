"""Глобальные горячие клавиши через pynput (аналог GlobalPushToTalkShortcutMonitor.swift).

Два режима:
- push_to_talk: зажата комбинация модификаторов (ctrl+alt) -> идёт запись,
  отпустил -> транскрипт уходит в модель;
- oneshot: одиночное нажатие (ctrl+alt+space) -> быстрый вопрос про экран.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Signal

MODIFIER_TOKENS = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt",
                   "shift": "shift", "win": "cmd", "cmd": "cmd", "super": "cmd",
                   "meta": "cmd", "space": "space", "enter": "enter", "tab": "tab",
                   "esc": "esc", "escape": "esc"}

MODIFIER_KEY_NAMES = {
    "ctrl_l": "ctrl", "ctrl_r": "ctrl",
    "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "shift_l": "shift", "shift_r": "shift",
    "cmd": "cmd", "windows": "cmd",
}


def normalize_hotkey(hotkey_spec: str) -> str:
    """'ctrl+alt+space' -> '<ctrl>+<alt>+<space>' в синтаксисе pynput GlobalHotKeys."""
    raw_tokens = [token.strip().lower() for token in hotkey_spec.replace(" ", "+").split("+")]
    formatted_tokens = []
    for token in raw_tokens:
        if not token:
            continue
        modifier = MODIFIER_TOKENS.get(token)
        formatted_tokens.append(f"<{modifier}>" if modifier else token)
    return "+".join(formatted_tokens)


def parse_modifier_combo(hotkey_spec: str) -> set[str]:
    """'ctrl+alt' -> {'ctrl', 'alt'} — набор модификаторов для push-to-talk."""
    tokens = [token.strip().lower() for token in hotkey_spec.replace(" ", "+").split("+") if token.strip()]
    return {MODIFIER_TOKENS[token] for token in tokens if token in MODIFIER_TOKENS}


class HotkeyBridge(QObject):
    """Слушатель pynput живёт в своём потоке; в GUI поток попадает через Qt-сигнал."""

    pressed = Signal()

    def start(self, hotkey_spec: str) -> None:
        from pynput import keyboard

        combo = normalize_hotkey(hotkey_spec)
        self._listener = keyboard.GlobalHotKeys({combo: self._on_hotkey})
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        listener = getattr(self, "_listener", None)
        if listener is not None:
            listener.stop()

    def _on_hotkey(self) -> None:
        # Вызывается из потока pynput — Signal сам поставит событие в очередь GUI.
        self.pressed.emit()


class PushToTalkBridge(QObject):
    """Держишь модификаторы — говорит Clicky; отпустил — вопрос отправляется.

    Слушаем «голые» нажатия модификаторов через keyboard.Listener: GlobalHotKeys
    умеет только срабатывать на финальную комбинацию с обычным ключом.
    """

    started = Signal()
    finished = Signal()
    cancelled = Signal()

    def __init__(self, required_modifiers: set[str], hold_grace_seconds: float = 0.15):
        super().__init__()
        self.required_modifiers = required_modifiers
        self.hold_grace_seconds = hold_grace_seconds
        self._held_modifiers: set[str] = set()
        self._active = False
        self._press_time = 0.0
        self._listener = None

    def start(self) -> None:
        from pynput import keyboard

        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # Всё ниже крутится в потоке pynput; в GUI — только через Signals.
    def _key_name(self, key) -> str | None:
        name = getattr(key, "name", None)
        if name is not None:
            return MODIFIER_KEY_NAMES.get(name.lower())
        return None

    def _on_press(self, key) -> None:
        modifier = self._key_name(key)
        if modifier:
            self._held_modifiers.add(modifier)
            if (self.required_modifiers
                    and self.required_modifiers.issubset(self._held_modifiers)
                    and not self._active):
                self._active = True
                self._press_time = time.monotonic()
                self.started.emit()
        elif self._active:
            # Пользователь набрал букву, пока держит модификаторы — это хоткей
            # приложения (ctrl+alt+X), а не речь: отменяем запись.
            self._active = False
            self.cancelled.emit()

    def _on_release(self, key) -> None:
        modifier = self._key_name(key)
        if not modifier:
            return
        self._held_modifiers.discard(modifier)
        if self._active and not self.required_modifiers.issubset(self._held_modifiers):
            self._active = False
            if time.monotonic() - self._press_time < self.hold_grace_seconds:
                # Случайное короткое касание — не отправляем пустой вопрос.
                self.cancelled.emit()
            else:
                self.finished.emit()

