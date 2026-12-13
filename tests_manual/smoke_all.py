"""Ручная smoke-проверка всех вех M1–M5 без настоящего LLM-сервера и микрофона.

Мок-SSE-сервер + offscreen Qt + синтетический экран + фейковые микрофон/Whisper.
Проверяет: стриминг и бабл, разбор [POINT:], перевод координат, перелёт
указателя по дуге, голосовой путь (запись -> транскрипт -> вопрос), озвучку none.

Запуск:  .venv\\Scripts\\python.exe tests_manual\\smoke_all.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

ANSWER_CHUNKS = [
    "привет! ",
    "это твоё меню ",
    "пуск — нажми вин, ",
    "там поиск и все программы. ",
    "[POINT:120,80:меню пуск]",
]
VOICE_QUESTION = "как открыть меню пуск?"


class MockSseHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            body = json.dumps({"data": [{"id": "mock-vision-7b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        assert payload.get("stream") is True, "ожидался stream=True"
        MockSseHandler.saw_images = any(
            part.get("type") == "image_url"
            for message in payload.get("messages", [])
            if isinstance(message.get("content"), list)
            for part in message["content"]
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in ANSWER_CHUNKS:
            event = json.dumps({"choices": [{"delta": {"content": chunk}}]},
                               ensure_ascii=False).encode("utf-8")
            self.wfile.write(b"data: " + event + b"\n\n")
            self.wfile.flush()
            time.sleep(0.02)
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class FakeStt:
    loaded = True
    load_error = None

    def transcribe_wav(self, wav_bytes: bytes) -> str:
        return VOICE_QUESTION


class FakeRecorder:
    def __init__(self):
        self.is_recording = False

    def start(self):
        self.is_recording = True

    def stop_and_get_wav(self) -> bytes:
        self.is_recording = False
        return b"fake-wav"


def make_synthetic_screens():
    from clicky_win.capture import ScreenShot
    return [ScreenShot(index=1, is_primary=True, origin_x=0, origin_y=0,
                       width=800, height=600, capture_width=800,
                       capture_height=600, jpeg_bytes=b"")]


def pump(qt_app, seconds: float) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        qt_app.processEvents()
        time.sleep(0.02)


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 9099), MockSseHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    from PySide6.QtWidgets import QApplication

    qt_app = QApplication(sys.argv)

    from clicky_win import app as app_module
    from clicky_win.config import AppConfig
    from clicky_win.app import ClickyApp
    from clicky_win.overlay import ClickyOverlay, VoiceState
    from clicky_win.pointing import parse_point_tag, resolve_point_to_screen

    # Синтетический экран вместо реального захвата (в service-сессии экранов нет).
    original_capture = app_module.capture_all_screens
    app_module.capture_all_screens = lambda max_width, quality: make_synthetic_screens()

    config = AppConfig()
    config.llm.base_url = "http://127.0.0.1:9099/v1"
    config.llm.model = "mock-vision-7b"
    config.ui.bubble_hide_seconds = 300
    config.speech.tts_provider = "none"  # в service-сессии SAPI может не быть
    config.ui.show_text = True  # смок проверяет бабл с текстом ответа

    overlay = ClickyOverlay(config)
    clicky = ClickyApp(config, overlay, tray=None)

    # ---- путь 1: обычный вопрос (триггер из трея) ----
    clicky.trigger_ask("как открыть меню пуск?")
    deadline = time.time() + 20
    while time.time() < deadline and clicky.busy:
        qt_app.processEvents()
        time.sleep(0.03)
    pump(qt_app, 0.3)

    failures: list[str] = []
    expected_text = "привет! это твоё меню пуск — нажми вин, там поиск и все программы."
    if overlay.response_text.strip() != expected_text:
        failures.append(f"текст бабла не совпал: {overlay.response_text!r}")
    if clicky.history[-1]["content"] != expected_text:
        failures.append(f"история не записалась: {clicky.history!r}")
    if not MockSseHandler.saw_images:
        failures.append("запрос к серверу не содержал скриншот")

    # ---- путь 2: полёт указателя (M4) ----
    if overlay._point_center is None and overlay._flight is None:
        failures.append("после ответа не ни указателя, ни полёта")
    if overlay._flight is not None:
        print("smoke: указатель в полёте, ждём прилёта…")
        pump(qt_app, 1.2)
    if overlay._point_center is None:
        failures.append("полёт не завершился кольцом на цели")
    else:
        print(f"smoke: кольцо-указатель в {overlay._point_center}, метка {overlay._point_label!r}")

    # ---- путь 3: голос (M2): запись -> транскрипт -> вопрос ----
    clicky.stt = FakeStt()
    clicky.recorder = FakeRecorder()
    if not clicky.start_voice():
        failures.append("start_voice вернул False")
    if overlay.state != VoiceState.LISTENING:
        failures.append(f"во время записи состояние {overlay.state}, ждали LISTENING")
    overlay.set_voice_level(0.7)  # ореол уровня микрофона не должен ронять отрисовку
    clicky.finish_voice()
    deadline = time.time() + 20
    while time.time() < deadline and clicky.busy:
        qt_app.processEvents()
        time.sleep(0.03)
    pump(qt_app, 0.3)
    if len(clicky.history) < 4 or clicky.history[2]["content"] != VOICE_QUESTION:
        failures.append(f"голосовой вопрос не ушёл в историю: {clicky.history!r}")

    # ---- путь 4: отмена короткого касания (M5-логика) ----
    clicky.start_voice()
    clicky.cancel_voice()
    if clicky.busy:
        failures.append("cancel_voice не освободил состояние")

    # ---- юнит: разбор POINT и координаты (M4 математика) ----
    screens = make_synthetic_screens()
    parsed = parse_point_tag("вот меню. [POINT:120,80:меню пуск]")
    _, physical = resolve_point_to_screen(parsed, screens)
    if physical is None:
        failures.append("resolve_point_to_screen вернул None")
    elif ClickyOverlay.physical_to_logical_global(*physical) is None:
        failures.append("physical_to_logical_global вернул None (offscreen-экран?)")

    overlay.grab().save(str(REPO_ROOT / "tests_manual" / "out" / "smoke_overlay.png"))

    # ---- SAPI: только фиксируем доступность, не требуем ----
    try:
        import pyttsx3

        engine = pyttsx3.init()
        engine.say("проверка")
        engine.runAndWait()
        print("smoke: SAPI озвучка доступна")
    except Exception as error:
        print(f"smoke: SAPI недоступен в этой сессии ({error.__class__.__name__}) — не критично")

    app_module.capture_all_screens = original_capture
    server.shutdown()

    print("smoke: финальный бабл:", repr(overlay.response_text[:80]))
    if failures:
        for failure in failures:
            print("SMOKE FAIL:", failure)
        return 1
    print("SMOKE PASS (M1–M5)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
