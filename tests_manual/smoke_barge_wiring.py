"""Смок интеграции barge-in в ClickyApp (offscreen-Qt, без реального аудио).

Подменяем BargeInWatcher и tts заглушками и проверяем, что:
  * во время речи Clicky слушатель запущен, а озвучка стартовала;
  * по перебиванию (_on_barge_in) вызывается tts.stop();
  * _stop_barge_watch() гасит слушателя и сбрасывает ссылку;
  * при выключенном barge_in (_speak) слушатель НЕ запускается.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_barge_wiring.py
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay
from clicky_win.speech import barge_in


class FakeWatcher:
    last = None

    def __init__(self, detector, on_triggered, block_size: int = 512):
        self.detector = detector
        self.on_triggered = on_triggered
        self.started = False
        self.stopped = False
        FakeWatcher.last = self

    def start(self) -> bool:
        self.started = True
        return True

    def stop(self) -> None:
        self.stopped = True


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    barge_in.BargeInWatcher = FakeWatcher   # вместо реального микрофона

    config = load_config(app_dir() / "config.toml")
    overlay = ClickyOverlay(config, pointer_only=True)
    from clicky_win.app import ClickyApp

    clicky = ClickyApp(config, overlay)

    events: dict = {}

    def fake_speak(text, on_finished=None):
        events["spoke"] = text
        if on_finished:
            on_finished()

    def fake_stop():
        events["stopped"] = events.get("stopped", 0) + 1

    # новый пайплайн: провайдер живёт и сам по себе, и внутри stream_tts
    clicky.tts = types.SimpleNamespace(enabled=True, speak=fake_speak, stop=fake_stop)
    from clicky_win.speech.stream_tts import StreamTts

    clicky.stream_tts = StreamTts(clicky.tts)
    clicky._barge_in_on = True

    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # 1) речь -> слушатель запущен + озвучка пошла
    # (фраза идёт через конвейер — даём воркеру мгновение)
    clicky._speak("привет, это ответ")
    deadline = time.monotonic() + 3
    while not events.get("spoke") and time.monotonic() < deadline:
        time.sleep(0.02)
    check("1) barge-слушатель запущен во время речи",
          FakeWatcher.last is not None and FakeWatcher.last.started)
    check("1) речь передана в озвучку",
          events.get("spoke") in ("привет, это ответ", "привет, это ответ."))
    check("1) ссылка на слушателя живая", clicky._barge_watcher is FakeWatcher.last)

    # 2) перебивание -> tts.stop()
    before = events.get("stopped", 0)
    clicky._on_barge_in()
    check("2) по перебиванию вызван tts.stop()",
          events.get("stopped", 0) > before)

    # 3) остановка гасит слушателя и сбрасывает ссылку
    clicky._stop_barge_watch()
    check("3) слушатель остановлен", FakeWatcher.last.stopped)
    check("3) ссылка сброшена", clicky._barge_watcher is None)

    # 4) выключено -> слушатель не стартует
    clicky.set_barge_in(False)
    check("4) barge_in_enabled False", clicky.barge_in_enabled is False)
    FakeWatcher.last = None
    clicky._speak("ещё один ответ")
    check("4) при выключенном barge_in слушатель не создан", FakeWatcher.last is None)

    # 5) новый вопрос/запись гасят прежний слушатель
    clicky.set_barge_in(True)
    clicky._speak("третий")
    active = FakeWatcher.last
    check("5) при новом ответе слушатель активен", active and active.started)
    clicky._stop_barge_watch()   # как это делает start_voice/trigger_ask
    check("5) остановлен корректно", active.stopped)

    overlay.close()
    print("SMOKE BARGE WIRING:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
