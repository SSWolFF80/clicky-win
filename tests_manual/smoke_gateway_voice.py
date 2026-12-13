"""Смоук голосового шлюза (gateway.py): мок-шлюз + проверка резервного пути.

Проверяет: health/ready, ASR с Bearer, парсинг {text}, TTS->wav, откат на
локальный стт/тts при сетевой ошибке. Реального звука не играем.
"""

from __future__ import annotations

import json
import struct
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clicky_win.config import SpeechConfig  # noqa: E402
from clicky_win.speech.gateway import GatewayStt, GatewayTts  # noqa: E402

PORT = 9097
TOKEN = "test-tok"
WAV = b"RIFF\x00\x00\x00\x00WAVEfmt " + b"\x00" * 36

seen: dict = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_a) -> None:
        pass

    def do_GET(self):
        if self.path == "/v1/health/ready":
            body = json.dumps({"status": "ready", "backends": {"asr": True, "tts": True}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        auth = self.headers.get("Authorization", "")
        if self.path == "/v1/asr":
            seen["asr_auth"] = auth
            seen["asr_has_audio"] = b"speech.wav" in raw
            if auth != f"Bearer {TOKEN}":
                self.send_error(401)
                return
            body = json.dumps({"text": "привет кликка", "language": "ru",
                               "duration_ms": 42.0}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/v1/tts":
            if "невалидный" in raw.decode("utf-8", "replace"):
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"not audio")
            else:
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(WAV)
        else:
            self.send_error(404)


class FallbackStt:
    def transcribe_wav(self, wav: bytes) -> str:
        return "локальный резерв"


class FallbackTts:
    def __init__(self):
        self.spoken = []

    def speak(self, text, on_finished=None):
        self.spoken.append(text)
        if on_finished:
            on_finished()

    def stop(self):
        pass


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    config = SpeechConfig()
    config.gateway_url = f"http://127.0.0.1:{PORT}"
    config.gateway_token = TOKEN

    fails: list[str] = []

    def check(label: str, ok: bool) -> None:
        print(("ok   " if ok else "FAIL ") + label)
        if not ok:
            fails.append(label)

    stt = GatewayStt(config, fallback=FallbackStt())
    stt.ensure_loaded()
    check("health/ready пройден", "gateway" in stt.device_used)
    check("ASR вернул текст шлюза", stt.transcribe_wav(b"RIFFfake") == "привет кликка")
    check("Bearer ушёл в ASR", seen.get("asr_auth") == f"Bearer {TOKEN}")
    check("multipart с audio прошёл", seen.get("asr_has_audio") is True)

    dead = SpeechConfig()
    dead.gateway_url = "http://127.0.0.1:1"  # заведомо мертвый порт
    dead.gateway_token = TOKEN
    stt2 = GatewayStt(dead, fallback=FallbackStt())
    check("ASR: сеть легла -> локальный резерв",
          stt2.transcribe_wav(b"x") == "локальный резерв")
    check("причина отката записана в device_note", "транскрибирую локально" in stt2.device_note)

    tts = GatewayTts(config, fallback=FallbackTts())
    wav = tts._synthesize("нормальный текст")
    check("TTS вернул wav-магик", wav[:4] == b"RIFF")

    bad = GatewayTts(config, fallback=FallbackTts())
    done = []
    bad.speak("невалидный текст для tts", on_finished=lambda: done.append(True))
    import time
    deadline = time.monotonic() + 5
    while not done and time.monotonic() < deadline:
        time.sleep(0.05)
    check("TTS: не-audio ответ -> резерв SAPI", done and bad._fallback.spoken == ["невалидный текст для tts"])

    server.shutdown()
    print("SMOKE GATEWAY VOICE:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
