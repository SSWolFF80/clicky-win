"""Живой тест 2: честный параллельный стрим → TTS-тайминги.

SSE читается в своём треде; каждая дельта НЕМЕДЛЕННО кормит конвейер.
Меряем: t(первая фраза в TTS) vs t(конец генерации). Если первая фраза
ушла в провайдер ДО конца генерации — «начинать говорить сразу» работает.
"""

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.speech.stream_tts import StreamTts

BASE_URL = "http://10.10.90.101:8000/v1"


class TimingTts:
    def __init__(self):
        self.phrases: list[tuple[float, str]] = []
        self.lock = threading.Lock()

    @property
    def enabled(self):
        return True

    def speak(self, text, on_finished=None):
        with self.lock:
            self.phrases.append((time.monotonic(), text))
        time.sleep(0.4)  # имитация проигрывания фразы ~2 слова/с… быстрее: 0.4с
        if on_finished:
            on_finished()

    def stop(self):
        pass


def main() -> int:
    provider = TimingTts()
    stream_tts = StreamTts(provider)
    t0 = time.monotonic()

    first_token_ts: list[float] = []
    finished = threading.Event()

    def speak_deltas():
        request = urllib.request.Request(
            BASE_URL + "/chat/completions",
            data=json.dumps({
                "model": "Qwen3.8",
                "messages": [{"role": "user", "content":
                              "объясни двумя-тремя предложениями, "
                              "почему небо голубое."},
                ],
                "temperature": 0.3,
                "max_tokens": 400,
                "stream": True,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            buffer = ""
            while True:
                chunk = response.read(1).decode("utf-8", "replace")
                if not chunk:
                    break
                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        stream_tts.finish()
                        return
                    try:
                        record = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    choices = record.get("choices") or []
                    if not choices:
                        continue
                    delta = (choices[0].get("delta") or {}).get("content") or ""
                    if delta:
                        if not first_token_ts:
                            first_token_ts.append(time.monotonic())
                        stream_tts.speak_stream(delta)

    stream_tts.begin_stream(on_finished=lambda: finished.set())
    thread = threading.Thread(target=speak_deltas, daemon=True)
    thread.start()
    thread.join(timeout=120)
    gen_end = time.monotonic()

    # дождаться проигрывания всех фраз
    deadline = time.monotonic() + 60
    while not finished.is_set() and time.monotonic() < deadline:
        time.sleep(0.05)

    with provider.lock:
        phrases = list(provider.phrases)

    print(f"первый токен: +{first_token_ts[0] - t0:.2f}с" if first_token_ts
          else "нет токенов")
    print(f"конец генерации: +{gen_end - t0:.2f}с")
    print(f"фраз в TTS: {len(phrases)}")
    for ts, text in phrases:
        early = " (ДО конца генерации!)" if ts < gen_end else ""
        print(f"  +{ts - t0:5.2f}с {early}")
        print(f"        {text!r}")

    assert phrases, "фразы не ушли в TTS"
    first_ts = phrases[0][0]
    assert first_ts < gen_end, \
        f"первая фраза ушла ПОСЛЕ конца генерации (+{first_ts - t0:.2f} vs +{gen_end - t0:.2f})"
    gain = gen_end - first_ts
    print()
    print(f"выигрыш: голос начал говорить на {gain:.2f}с раньше конца генерации")
    print("=== живой параллельный стрим-тест OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
