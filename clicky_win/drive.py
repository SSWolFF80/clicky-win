"""Режим drive — «HeyClicky ведёт мышью» из оригинала.

В оригинале агентская задача может перейти в режим «heyclickyIsDriving»:
Clicky сам кликает и печатает в приложениях, а строка состояния честно
предупреждает «Steuert … Mit esc übernimmst du wieder» («веду… esc —
и снова ты»). Esc — это перехват управления у агента.

Здесь тот же контур, локально:
- DriveMode.enter() — включить: перехват Esc через глобальный
  pynput-хук (Esc, нажатый ЧЕЛОВЕКОМ во время drive, останавливает
  управление), индикация в нотче «веду… esc — перехватишь»;
- DriveMode.mute_cursor_moves() — пока агент ведёт мышью, «ты двинул
  мышь сам» (в оригинале: youMovedTheMouse — я продолжаю, но рисунки
  убираю, чтобы не мешали);
- DriveMode.exit() — выключить и вернуть индикацию.

Перехват Esc не мешает Esc-обработке оверлея (убрать рисунок): drive
перехватывает только своё состояние. Возврат: drive_exit() из трея или
Esc.
"""

from __future__ import annotations

import threading

from pynput import keyboard

DRIVE_HINT = "веду… esc — перехватишь управление"


class DriveMode:
    """Состояние «Clicky ведёт мышью»: esc = перехват человеком."""

    def __init__(self, on_enter=None, on_exit=None, on_user_mouse=None):
        self._on_enter = on_enter
        self._on_exit = on_exit
        self._on_user_mouse = on_user_mouse
        self._active = False
        self._listener = None
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self._active

    def enter(self) -> bool:
        """Включить режим. True, если включился."""
        with self._lock:
            if self._active:
                return True
            self._active = True
        self._start_esc_watch()
        if self._on_enter is not None:
            try:
                self._on_enter()
            except Exception:
                pass
        return True

    def exit(self, reason: str = "") -> None:
        """Выключить режим (esc/трей/задача кончилась)."""
        with self._lock:
            if not self._active:
                return
            self._active = False
        self._stop_esc_watch()
        if self._on_exit is not None:
            try:
                self._on_exit(reason)
            except Exception:
                pass

    # ------------------------------------------------------------ Esc-хук

    def _start_esc_watch(self) -> None:
        def on_press(key):
            if not self._active:
                return
            name = getattr(key, "name", None)
            if name and name.lower() in ("esc", "escape"):
                # Esc в режиме drive = «человек перехватывает»
                # Снимаем режим и НЕ прокидываем дальше в этом же хуке —
                # оверлей рисует своё, drive — своё.
                self.exit(reason="esc: человек перехватил управление")

        try:
            self._listener = keyboard.Listener(on_press=on_press)
            self._listener.daemon = True
            self._listener.start()
        except Exception as error:
            print(f"[clicky] drive: esc-хук не встал: {error}")
            self._listener = None

    def _stop_esc_watch(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    # ------------------------------------------------------------ сигнал «человек двинул мышь»

    def note_user_mouse_move(self) -> None:
        """Человек двинул мышь во время drive (в оригинале: youMovedTheMouse).

        Агент продолжает вести, но эта заметка уходит в callback — индикация
        обновляется («ты двинул мышь — я продолжаю»).
        """
        if not self._active or self._on_user_mouse is None:
            return
        try:
            self._on_user_mouse()
        except Exception:
            pass
