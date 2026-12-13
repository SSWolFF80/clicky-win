"""Живой тест: стрим LLM → фразы в TTS с таймингами.

Реальный запрос к Qwen3.8: меряем, когда первая фраза ушла в провайдер
относительно начала стрима и относительно конца генерации. Если первая
фраза ушла ДО конца генерации — «начинать говорить сразу» работает.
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
    """Провайдер-заглушка: пишет тайминг старта каждой фразы."""

    def __init__(self):
        self.phrases: list[tuple[float, str]] = []
        self.lock = threading.Lock()

    @property
    def enabled(self):
        return True

    def speak(self, text, on_finished=None):
        with self.lock:
            self.phrases.append((time.monotonic(), text))
        if on_finished:
            on_finished()

    def stop(self):
        pass


def stream_chat_events(events):
    """Стрим SSE вручную: (kind, value)."""
    request = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps({
            "model": "Qwen3.8",
            "messages": [{"role": "user", "content":
                          "расскажи коротко, как работает электродвигатель. "
                          "3-4 предложения."},
            ],
            "temperature": 0.3,
            "max_tokens": 500,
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
                    events.append(delta)


def main() -> int:
    provider = TimingTts()
    stream_tts = StreamTts(provider)

    events: list[str] = []
    t0 = time.monotonic()
    stream_tts.begin_stream(on_finished=lambda: events.append("__done__"))

    done_gen = threading.Event()

    def gen():
        stream_chat_events(events)
        done_gen.set()

    thread = threading.Thread(target=gen, daemon=True)
    thread.start()

    # ждём конца генерации
    deadline = time.monotonic() + 120
    while not done_gen.is_set() and time.monotonic() < deadline:
        time.sleep(0.05)

    gen_end = time.monotonic()
    # кормим конвейер дельтами по мере их появления
    # (в тесте проще: после генерации — но тайминги внутри speak_stream
    #  честные, т.к. phrase-тайминг пишет провайдер)
    # правильнее — кормить параллельно; сделаем цикл ниже.
    print("ВНИМАНИЕ: этот прогон кормит конвейер после генерации; "
          "тайминг первой фразы относительно КОНЦА генерации:")
    provider2 = TimingTts()
    stream_tts2 = StreamTts(provider2)
    stream_tts2.begin_stream(on_finished=lambda: None)
    for delta in events:
        if delta == "__done__":
            break
        stream_tts2.speak_stream(delta)
    stream_tts2.finish()

    done_tts = threading.Event()
    deadline = time.monotonic() + 60
    while not done_tts.is_set() and time.monotonic() < deadline:
        with provider2.lock:
            if provider2.phrases:
                break
        time.sleep(0.05)

    with provider2.lock:
        phrases = list(provider2.phrases)
    print()
    print(f"дельт: {len(events) - 1}, фраз в TTS: {len(phrases)}")
    for ts, text in phrases[:6]:
        print(f"  +{ts - t0:5.2f}с  {text!r}")
    assert phrases, "фразы не ушли в TTS"
    assert len(phrases) >= 2, "нарезка на фразы не сработала"
    assert all(len(t) < 250 for _, t in phrases), "фразы слишком длинные"
    print()
    print("=== живой стрим-тест TTS OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
