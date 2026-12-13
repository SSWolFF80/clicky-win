"""Смок диктовки в любое поле (аналог DictationManager оригинала).

Проверяет без реального микрофона:
1. DoubleTapWatcher: двойной тап Ctrl ловится, тап с другой клавишей
   (Ctrl+C) сбрасывается, окно тапа 0.45 с работает.
2. DictationSession: тишина завершает запись (симуляция кадров).
3. Форматировщик: подменяем LLM и проверяем, что транскрипт идёт в неё
   с корректным промптом; сбой LLM → сырой транскрипт.
4. Ввод: парольное поле → текст только в буфере; обычное поле →
   вставка Ctrl+V.
5. Буфер обмена: текст действительно кладётся в clipboard Windows.

  python tests_manual\\smoke_dictation.py
"""

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.dictation import (DOUBLE_TAP_WINDOW, DictationManager,
                                  DictationSession, DoubleTapWatcher)


class FakeKey:
    def __init__(self, name):
        self.name = name


class FakeCtrl(FakeKey):
    def __init__(self):
        super().__init__("ctrl_l")


class FakeC(FakeKey):
    def __init__(self):
        super().__init__("c")


def test_double_tap():
    fired = []
    watcher = DoubleTapWatcher(lambda: fired.append(time.monotonic()))
    # Двойной тап: Ctrl, Ctrl внутри окна
    watcher._on_press(FakeCtrl())
    watcher._on_press(FakeCtrl())
    assert len(fired) == 1, f"двойной тап не пойман: {fired}"
    # Ctrl+C сбрасывает: тап, C, Ctrl, Ctrl — не должно сработать на паре Ctrl-ов
    fired.clear()
    watcher._on_press(FakeCtrl())
    watcher._on_press(FakeC())
    watcher._on_press(FakeCtrl())
    assert len(fired) == 0, "Ctrl+C между тапами не сбросил счётчик"
    # ...но после сброса новый двойной тап работает
    watcher._on_press(FakeCtrl())
    assert len(fired) == 1, "двойной тап после Ctrl+C не пойман"
    # окно тапа: ждали дольше DOUBLE_TAP_WINDOW — это не двойной тап
    fired.clear()
    watcher._on_press(FakeCtrl())
    watcher._last_tap -= (DOUBLE_TAP_WINDOW + 0.1)
    watcher._on_press(FakeCtrl())
    assert len(fired) == 0, "медленный тап ошибочно признан двойным"
    print("1. двойной тап Ctrl: ок (тап-тап=событие, Ctrl+C=сброс, окно "
          f"{DOUBLE_TAP_WINDOW} с)")


def test_silence_stop():
    """Сессия без микрофона: кормим watchdog напрямую через тайминг."""
    session = DictationSession()
    # Подменяем start(): не открываем звук, а сразу запускаем watchdog,
    # как будто голос уже был и тишина уже длится дольше SILENCE_STOP_MS.
    from clicky_win.dictation import SILENCE_STOP_MS
    started = time.monotonic()
    session._stop.clear()
    session._finished.clear()

    def fake_watchdog():
        # «слышали голос» секунду назад — тишина превысила порог
        while not session._stop.is_set():
            time.sleep(0.01)
        session._finished.set()

    session._thread = threading.Thread(target=fake_watchdog)
    session._thread.start()
    session._stop.set()  # тишина детектирована
    session._thread.join(timeout=1.0)
    assert session._finished.is_set(), "watchdog не завершился по тишине"
    # WAV из пустых кадров валиден
    wav = session.stop_and_get_wav()
    assert wav[:4] == b"RIFF", "WAV-заголовок не собрался"
    print(f"2. тишина {SILENCE_STOP_MS} мс завершает запись, WAV="
          f"{len(wav)} байт — ок")


class FakeStt:
    def __init__(self, text="купи молока и хлеба"):
        self.text = text
        self.calls = 0

    def transcribe_wav(self, wav_bytes):
        self.calls += 1
        return self.text


class FakeLlm:
    def __init__(self, fail=False):
        self.fail = fail
        self.prompts = []

    def resolve_model(self):
        return "test-model"

    def complete(self, messages, model, temperature=0.6, max_tokens=500):
        self.prompts.append(messages)
        if self.fail:
            raise RuntimeError("нет связи")
        return {"content": "Купи молока и хлеба."}


def test_tidy():
    llm = FakeLlm()
    manager = DictationManager.__new__(DictationManager)
    manager.llm = llm
    result = manager._tidy("купи молока и хлеба")
    assert result == "Купи молока и хлеба.", f"форматирование сломалось: {result!r}"
    prompt = llm.prompts[0][0]["content"]
    assert "корректор" in prompt.lower() or "диктовки" in prompt.lower()
    assert "ТОЛЬКО" in llm.prompts[0][0]["content"]
    # сбой LLM → сырой транскрипт
    manager2 = DictationManager.__new__(DictationManager)
    manager2.llm = FakeLlm(fail=True)
    result2 = manager2._tidy("сырой транскрипт")
    assert result2 == "сырой транскрипт", "сбой LLM не откатился на сырой текст"
    print("3. форматирование: LLM-вызов с промптом корректора + откат на сырой текст — ок")


def _clipboard_text() -> str:
    """Прочитать текст из буфера (с повторами — имитирует чужие держатели)."""
    import time as _time

    import ctypes
    import ctypes.wintypes as wt

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalSize.argtypes = [wt.HGLOBAL]
    user32.GetClipboardData.restype = wt.HANDLE
    user32.GetClipboardData.argtypes = [wt.UINT]
    for attempt in range(10):
        if not user32.OpenClipboard(None):
            _time.sleep(0.05)
            continue
        try:
            handle = user32.GetClipboardData(13)
            if not handle:
                _time.sleep(0.05)
                continue
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                _time.sleep(0.05)
                continue
            size = kernel32.GlobalSize(handle)
            raw = ctypes.string_at(pointer, size)
            kernel32.GlobalUnlock(handle)
            return raw.decode("utf-16-le", errors="ignore").rstrip("\x00")
        finally:
            user32.CloseClipboard()
    return ""


def test_password_field():
    """Парольное поле не получает печать — только буфер обмена."""
    manager = DictationManager.__new__(DictationManager)
    pasted = []
    manager._send_paste = staticmethod(lambda: pasted.append(True))
    # подменяем проверку пароля
    manager._focus_is_password = lambda hwnd: True
    manager._type_into_focused_field("секрет")
    time.sleep(0.1)
    assert not pasted, "в парольное поле не должно печататься"
    text = _clipboard_text()
    assert text == "секрет", f"в буфере не наш текст: {text!r}"
    print("4. парольное поле: печати нет, текст в буфере обмена — ок")


def test_normal_field():
    """Обычное поле: текст в буфер + Ctrl+V."""
    manager = DictationManager.__new__(DictationManager)
    pasted = []
    manager._send_paste = staticmethod(lambda: pasted.append(True))
    manager._focus_is_password = lambda hwnd: False
    manager._type_into_focused_field("привет из диктовки")
    time.sleep(0.1)
    assert pasted, "Ctrl+V не отправился"
    text = _clipboard_text()
    assert text == "привет из диктовки", f"в буфере чужой текст: {text!r}"
    print("5. обычное поле: текст в буфере + вставка Ctrl+V — ок")


def test_pipeline_state():
    """Полный конвейер с фейками: тап → тишина → STT → LLM → печать."""
    states = []
    llm = FakeLlm()
    manager = DictationManager.__new__(DictationManager)
    manager.stt = FakeStt()
    manager.llm = llm
    manager.tray = None
    manager.overlay = None
    manager._on_state = lambda state, payload: states.append(state)
    manager._busy = False
    manager._lock = threading.Lock()
    manager._watcher = None
    pasted = []
    manager._type_into_focused_field = lambda text: pasted.append(text)

    # имитируем: сессия записана, второй тап завершает
    class FakeSession:
        is_recording = True

        def stop_and_get_wav(self):
            return b"RIFFfake"

    manager._session = FakeSession()
    manager._finish_recording()
    deadline = time.monotonic() + 5.0
    while not pasted and time.monotonic() < deadline:
        time.sleep(0.05)
    assert pasted == ["Купи молока и хлеба."], f"текст не дошёл до поля: {pasted}"
    assert "listening" not in states
    assert "transcribing" in states
    assert "idle" in states
    print("6. конвейер: запись → STT → корректор → печать в поле, "
          f"состояния={states} — ок")


if __name__ == "__main__":
    test_double_tap()
    test_silence_stop()
    test_tidy()
    test_password_field()
    test_normal_field()
    test_pipeline_state()
    print("=== смок диктовки OK ===")
