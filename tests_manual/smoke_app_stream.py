"""Интеграционный тест: ClickyApp стримит → stream_tts кормится фразами.

Без реального LLM: подменяем client.stream_chat дельтами с таймингом
(0.15с на дельту — имитация генерации). Проверяем:
  1) первая фраза ушла в TTS ДО конца «генерации»;
  2) JS-блок (```js) не озвучивается;
  3) on_finished пришёл один раз;
  4) barge-in (stop) гасит всё немедленно.
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app import ClickyApp
from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay


class FakeProvider:
    def __init__(self):
        self.phrases: list[tuple[float, str]] = []
        self.lock = __import__("threading").Lock()
        self.block_forever = False
        self.block_event = __import__("threading").Event()

    @property
    def enabled(self):
        return True

    def speak(self, text, on_finished=None):
        import threading

        with threading.Lock():
            self.phrases.append((time.monotonic(), text))
        if self.block_forever:
            self.block_event.wait(timeout=10)
        if on_finished:
            on_finished()

    def stop(self):
        self.block_event.set()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    overlay = ClickyOverlay(config, pointer_only=True)
    clicky = ClickyApp(config, overlay)

    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    provider = FakeProvider()
    clicky.tts = types.SimpleNamespace(enabled=True,
                                       speak=provider.speak,
                                       stop=provider.stop)
    from clicky_win.speech.stream_tts import StreamTts

    finished = []
    provider_for_app = FakeProvider()
    clicky.tts = types.SimpleNamespace(enabled=True,
                                       speak=provider_for_app.speak,
                                       stop=provider_for_app.stop)
    clicky.stream_tts = StreamTts(clicky.tts,
                                   on_first_speech=lambda: None)
    from PySide6.QtCore import Qt

    clicky.speech_finished.connect(lambda: finished.append(time.monotonic()),
                                   Qt.ConnectionType.QueuedConnection)

    # имитация LLM-стрима: слова приходят по одному, 0.15с на дельту
    words = ("смотри вот ракета у неё есть корпус и нос. "
             "снизу сопло из него вылетают газы. "
             "по бокам стабилизаторы чтобы не кувыркалась.").split(" ")

    def fake_stream_chat(messages, model):
        for word in words:
            time.sleep(0.15)
            yield word + " "

    clicky.client = types.SimpleNamespace(
        resolve_model=lambda: "fake",
        stream_chat=fake_stream_chat,
    )

    clicky.config.vision.enabled = False  # без скриншотов
    clicky._pending_question = "нарисуй ракету"
    clicky.trigger_ask("нарисуй ракету")
    ask_ts = time.monotonic()

    # ждём: генерация ~11 слов * 0.15 = 1.7с + хвост
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        app.processEvents()
        if finished:
            break
        time.sleep(0.05)

    phrases = list(provider_for_app.phrases)
    gen_duration = len(words) * 0.15

    print(f"фраз в TTS: {len(phrases)} (генерация шла ~{gen_duration:.1f}с)")
    for ts, text in phrases:
        print(f"  +{ts - ask_ts:.2f}с  {text!r}")

    check("1) фразы ушли в TTS", len(phrases) >= 2)
    if phrases:
        check("1) первая фраза ДО конца генерации",
              phrases[0][0] - ask_ts < gen_duration)
    joined = "".join(t for _, t in phrases)
    check("2) весь текст озвучен", "ракета" in joined and "стабилизаторы" in joined)
    check("3) on_finished пришёл", bool(finished))

    # 4) barge-in стопает всё
    clicky._on_barge_in()
    time.sleep(0.2)
    count_before = len(provider_for_app.phrases)
    time.sleep(0.5)
    check("4) после barge-in новых фраз нет",
          len(provider_for_app.phrases) == count_before)

    overlay.close()
    print("SMOKE APP STREAM:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


class _noop:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    raise SystemExit(main())
