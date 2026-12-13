"""Диктовка в любое поле — аналог DictationManager оригинального HeyClicky.

В оригинале: двойной тап Ctrl → слушаем → «приносим сказанное в форму» →
печатаем в сфокусированное текстовое поле любого приложения. Если поле
не найдено (или это пароль) — текст кладётся в буфер обмена.

Здесь тот же конвейер, полностью локально:
1. DoubleTapCtrlWatcher (поток pynput) ловит двойное нажатие Ctrl без
   других клавиш между ними.
2. Диктовочная сессия: микрофон пишет, пока не наступит тишина ~1.2 с
   (hands-free) либо пока Ctrl не нажмут ещё раз.
3. STT: тот же провайдер, что и у голоса (gateway GigaAM / whisper).
4. Форматирование: один короткий вызов LLM приводит сырой транскрипт
   к чистому тексту (пунктуация, регистр, без слов-паразитов), НЕ меняя
   смысл. При сбое — транскрипт как есть.
5. Ввод: caret-позиция сфокусированного элемента через UIA TextPattern;
   вставка клавишами Ctrl+V из буфера (как «paste» в оригинале), чтобы
   работал любой редактор. Поля, которые не принимают ввод, получают
   текст в буфер обмена.

Пароли не печатаем никогда: если сфокусирован элемент с
IsPassword = True — только буфер обмена.
"""

from __future__ import annotations

import threading
import time

import numpy as np

from .config import SpeechConfig

# ------------------------------------------------------------------ слушатель

DOUBLE_TAP_WINDOW = 0.45   # сек между двумя нажатиями Ctrl
SESSION_MAX_SECONDS = 120.0
SILENCE_STOP_MS = 1400     # тишина, после которой диктовка считается оконченной
SILENCE_LEVEL = 0.012      # RMS-порог тишины (мягче, чем у barge-in: говорим чётко)
MIN_LEVEL = 0.008          # ниже — вообще молчание (не начинаем отсчёт тишины)


class DoubleTapWatcher:
    """Ловит двойное нажатие Ctrl (или другого модификатора) глобально.

    Работает в потоке pynput; наружу отдаёт только callback.
    Одиночный Ctrl-«хлопок» (нажатие с другой клавишей, например Ctrl+C)
    сбрасывает счётчик тапов: двойной тап — это два «голых» нажатия Ctrl.
    """

    def __init__(self, on_double_tap, key_name: str = "ctrl"):
        self._on_double_tap = on_double_tap
        self._key_name = key_name
        self._listener = None
        self._last_tap = 0.0
        self._lock = threading.Lock()

    def start(self) -> None:
        from pynput import keyboard

        self._listener = keyboard.Listener(
            on_press=self._on_press, on_release=self._on_release)
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # --- поток pynput ---

    def _is_target(self, key) -> bool:
        name = getattr(key, "name", None)
        if name is None:
            return False
        name = name.lower()
        if self._key_name == "ctrl":
            return name in ("ctrl_l", "ctrl_r", "ctrl")
        if self._key_name == "shift":
            return name in ("shift_l", "shift_r", "shift")
        if self._key_name == "alt":
            return name in ("alt_l", "alt_r", "alt_gr", "alt")
        return name == self._key_name

    def _on_press(self, key) -> None:
        if self._is_target(key):
            with self._lock:
                now = time.monotonic()
                if now - self._last_tap <= DOUBLE_TAP_WINDOW:
                    self._last_tap = 0.0
                    try:
                        self._on_double_tap()
                    except Exception as error:
                        print(f"[clicky] диктовка: двойной тап не отработал: {error}")
                else:
                    self._last_tap = now
            return
        # любая другая клавиша между тапами ломает «двойное нажатие»
        with self._lock:
            self._last_tap = 0.0

    def _on_release(self, key) -> None:
        pass


# ------------------------------------------------------------------- сессия

class DictationSession:
    """Hands-free запись: тишина 1.4 с завершает диктовку.

    Отдаёт WAV-байты. level_callback используется для индикации в нотче.
    """

    def __init__(self, level_callback=None):
        self._level_callback = level_callback
        self._stream = None
        self._frames: list = []
        self._stop = threading.Event()
        self._finished = threading.Event()
        self._thread = None

    @property
    def is_recording(self) -> bool:
        return self._thread is not None and not self._finished.is_set()

    def start(self, sample_rate: int = 16_000) -> None:
        """Запустить запись; вернётся сразу, запись идёт в фоне."""
        import sounddevice as sd

        self._frames = []
        self._stop.clear()
        self._finished.clear()
        state = {
            "last_voice": time.monotonic(),
            "heard_voice": False,
            "level": 0.0,
        }

        def on_audio(indata, frame_count, time_info, stream_status):
            self._frames.append(indata.copy())
            samples = indata[:, 0].astype("float32") / 32768.0
            rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
            state["level"] = rms
            if self._level_callback is not None:
                self._level_callback(min(1.0, rms * 12.0))
            now = time.monotonic()
            if rms >= SILENCE_LEVEL:
                state["last_voice"] = now
                state["heard_voice"] = True
            if state["heard_voice"] and (now - state["last_voice"]) * 1000.0 >= SILENCE_STOP_MS:
                self._stop.set()

        self._stream = sd.InputStream(samplerate=sample_rate, channels=1,
                                       dtype="int16", callback=on_audio)
        self._stream.start()

        def watchdog():
            deadline = time.monotonic() + SESSION_MAX_SECONDS
            while not self._stop.is_set() and time.monotonic() < deadline:
                time.sleep(0.05)
            self._stop.set()
            self._finished.set()

        self._thread = threading.Thread(target=watchdog, daemon=True)
        self._thread.start()

    def stop_and_get_wav(self) -> bytes:
        """Остановить (тишина/повторный тап/лимит) и собрать WAV."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._finished.set()

        import io
        import wave

        if not self._frames:
            samples = np.zeros(1, dtype="int16")
        else:
            samples = np.concatenate(self._frames)[:, 0]
        self._frames = []

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16_000)
            wav_file.writeframes(samples.tobytes())
        return buffer.getvalue()


# --------------------------------------------------------------- менеджер

class DictationManager:
    """Диктовка «в любое поле»: двойной тап Ctrl → речь → текст в поле.

    Использует те же STT/TTS-провайдеры, что и голос Clicky, и локальную
    LLM для приведения транскрипта в форму. Всё локально.
    """

    def __init__(self, config: SpeechConfig, stt, llm_client, tray=None,
                 overlay=None, on_state=None):
        from .config import AppConfig  # noqa: F401 — тип только для документа

        self.config = config
        self.stt = stt
        self.llm = llm_client
        self.tray = tray
        self.overlay = overlay
        self._on_state = on_state
        self._watcher: DoubleTapWatcher | None = None
        self._session: DictationSession | None = None
        self._busy = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------ запуск/стоп

    def start_watcher(self) -> None:
        if self._watcher is not None:
            return
        self._watcher = DoubleTapWatcher(self._begin)
        try:
            self._watcher.start()
        except Exception as error:
            print(f"[clicky] диктовка не запустилась: {error}")
            self._watcher = None

    def stop_watcher(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None

    @property
    def active(self) -> bool:
        return self._busy or (self._session is not None
                              and self._session.is_recording)

    # ------------------------------------------------------------ конвейер

    def _begin(self) -> None:
        """Двойной тап пойман: начать сессию. Второй тап во время сессии — стоп."""
        with self._lock:
            if self._session is not None and self._session.is_recording:
                self._finish_recording()
                return
            if self._busy:
                return  # уже расшифровываем прошлую диктовку
        try:
            self._session = DictationSession(
                level_callback=(self._on_state and self._state_level) or None)
            self._session.start()
        except Exception as error:
            self._session = None
            self._report_error(f"микрофон недоступен: {error.__class__.__name__}")
            return
        self._set_state("listening")

    def _state_level(self, level: float) -> None:
        if self._on_state is not None:
            try:
                self._on_state("level", level)
            except Exception:
                pass

    def _finish_recording(self) -> None:
        session = self._session
        if session is None:
            return
        self._set_state("transcribing")
        wav = session.stop_and_get_wav()
        self._session = None
        self._busy = True
        threading.Thread(target=self._run, args=(wav,), daemon=True).start()

    def _run(self, wav: bytes) -> None:
        try:
            transcript = self.stt.transcribe_wav(wav).strip()
        except Exception as error:
            self._busy = False
            self._report_error(f"не распознал: {error.__class__.__name__}")
            self._set_state("idle")
            return
        if not transcript:
            self._busy = False
            self._set_state("idle")
            return
        text = self._tidy(transcript)
        self._type_into_focused_field(text)
        self._busy = False
        self._set_state("idle")

    # ---------------------------------------------------------- форматирование

    _TIDY_PROMPT = (
        "Ты — корректор диктовки. Приведи сырой текст распознавания речи в чистый "
        "печатный вид: расставь пунктуацию и заглавные буквы, убери слова-паразиты "
        "и повторы-оговорки («ээ», «ну вот», «короче»), склей обрывки фраз. "
        "НЕ добавляй ничего от себя, НЕ отвечай на текст, НЕ переводи, смысл и "
        "язык сохраняй дословно. Верни ТОЛЬКО готовый текст, без пояснений."
    )

    def _tidy(self, transcript: str) -> str:
        """Один вызов LLM: сырой транскрипт → чистый текст. Сбой → как есть."""
        try:
            model = self.llm.resolve_model()
            reply = self.llm.complete(
                [
                    {"role": "system", "content": self._TIDY_PROMPT},
                    {"role": "user", "content": transcript},
                ],
                model, temperature=0.1, max_tokens=max(120, len(transcript) + 200))
            text = str(reply.get("content") or "").strip()
            if text:
                return text
        except Exception as error:
            print(f"[clicky] диктовка: форматирование не удалось ({error.__class__.__name__})")
        return transcript

    # ---------------------------------------------------------------- ввод

    def _type_into_focused_field(self, text: str) -> None:
        """Напечатать текст в сфокусированное поле; иначе — в буфер обмена."""
        import ctypes

        user32 = ctypes.windll.user32
        focus = user32.GetGUIThreadInfo(0, None)  # прогрев: функция реально нужна ниже
        del focus

        class _GUITHREADINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong),
                        ("flags", ctypes.c_ulong),
                        ("hwndActive", ctypes.c_void_p),
                        ("hwndFocus", ctypes.c_void_p),
                        ("hwndCapture", ctypes.c_void_p),
                        ("hwndMenuOwner", ctypes.c_void_p),
                        ("hwndMoveSize", ctypes.c_void_p),
                        ("hwndCaret", ctypes.c_void_p),
                        ("rcCaret", ctypes.c_long * 4)]

        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(_GUITHREADINFO)
        try:
            ok = bool(user32.GetGUIThreadInfo(0, ctypes.byref(info)))
        except Exception:
            ok = False
        hwnd_focus = int(info.hwndFocus or 0) if ok else 0
        if not hwnd_focus:
            self._clipboard(text, note="не нашёл активного поля")
            return
        if self._focus_is_password(hwnd_focus):
            self._clipboard(text, note="поле похоже на пароль — не печатаю")
            return
        # Вставка через буфер: работает в любом редакторе, включая консоли,
        # терминалы и веб-поля. (SendInput-посимвольная печать медленная и
        # обрезается некоторыми полями; оригинал тоже вставляет paste-ом.)
        self._clipboard(text)
        self._send_paste()

    def _focus_is_password(self, hwnd: int) -> bool:
        """ES_PASSWORD-стиль фокуса или UIA IsPassword — не печатаем."""
        import ctypes

        user32 = ctypes.windll.user32
        try:
            style = user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
            if style & 0x20:  # ES_PASSWORD
                return True
        except Exception:
            pass
        try:
            from . import uia as _u

            if not _u._ensure_thread_com():
                return False
            automation = _u._get_automation()
            if automation is None:
                return False
            element = automation.ElementFromHandle(
                ctypes.c_void_p(hwnd))
            if element is not None:
                try:
                    return bool(element.CurrentIsPassword)
                except Exception:
                    return False
        except Exception:
            return False
        return False

    @staticmethod
    def _send_paste() -> None:
        """Ctrl+V в сфокусированное окно (SendInput)."""
        from .desktop_actions import press_key

        press_key("ctrl+v")

    @staticmethod
    def _clipboard(text: str, note: str = "") -> None:
        import ctypes
        import ctypes.wintypes as wt

        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        kernel32.GlobalAlloc.restype = wt.HGLOBAL
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
        kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
        user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
        user32.SetClipboardData.restype = wt.HANDLE
        # буфер — общий ресурс: терминал/клипборд-менеджер может держать его
        # доли секунды, поэтому открываем с повторами
        opened = False
        for attempt in range(6):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.03)
        if not opened:
            print("[clicky] диктовка: буфер обмена занят — текст не вставлен")
            return
        try:
            user32.EmptyClipboard()
            data = text.encode("utf-16-le") + b"\x00\x00"
            handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                return
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                kernel32.GlobalFree(handle)
                return
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            user32.SetClipboardData(CF_UNICODETEXT, handle)
        finally:
            user32.CloseClipboard()
        if note:
            print(f"[clicky] диктовка: {note}, текст в буфере обмена")

    # ------------------------------------------------------------ индикация

    def _set_state(self, state: str) -> None:
        if self._on_state is not None:
            try:
                self._on_state(state, None)
            except Exception:
                pass

    def _report_error(self, message: str) -> None:
        print(f"[clicky] диктовка: {message}")
        if self.tray is not None:
            try:
                self.tray.notify("Clicky — диктовка", message)
            except Exception:
                pass
        self._set_state("error")
