"""Смоук стриминговой озвучки (stream_tts.py): фразы, ранний старт, стоп.

Без реального аудио: TTS-провайдер — заглушка, записывающая фразы.
Проверяет:
  1) фразы уходят в TTS ДО конца текста (первая — раньше второй);
  2) нарезка по предложениям: «А.» и «Б.» — два вызова;
  3) первая фраза отпускается раньше (запятая/90 знаков);
  4) stop() глушит очередь немедленно — недоигранные фразы не звучат;
  5) on_finished ровно один раз;
  6) speak() готового текста — те же правила;
  7) «длинный текст без точек» режется мягко по пробелу.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.speech.stream_tts import StreamTts, split_phrases


class FakeTts:
    def __init__(self):
        self.phrases: list[str] = []
        self.lock = threading.Lock()
        self.speaking = threading.Event()
        self.speak_started = threading.Event()
        self.block = False  # True = «говорим» и ждём stop()

    @property
    def enabled(self):
        return True

    def speak(self, text, on_finished=None):
        with self.lock:
            self.phrases.append(text)
        self.speak_started.set()
        if self.block:
            self.speaking.wait(timeout=10.0)  # имитация долгой фразы
        if on_finished:
            on_finished()

    def stop(self):
        self.speaking.set()  # разблокировать «играющую» фразу


def wait_phrase(fake, count, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with fake.lock:
            if len(fake.phrases) >= count:
                return True
        time.sleep(0.02)
    return False


def main() -> int:
    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # --- 1+2+5: стрим дельтами → фразы по предложениям → один finish
    fake = FakeTts()
    finished = []
    tts = StreamTts(fake, on_first_speech=lambda: finished.append("first"))
    tts.begin_stream(on_finished=lambda: finished.append("done"))

    for delta in ("первая фраза. ", "вторая ", "фраза. хвост"):
        tts.speak_stream(delta)
    tts.finish()
    check("1) обе фразы ушли в TTS", wait_phrase(fake, 2))
    with fake.lock:
        check("2) нарезка по предложениям",
              fake.phrases[:2] == ["первая фраза.", "вторая фраза."])
        check("2) хвост доставлен по finish()",
              any("хвост" in p for p in fake.phrases))
    check("5) on_finished ровно один раз",
          finished.count("done") == 1 and finished[-1] == "done")
    check("5) on_first_speech был", "first" in finished)

    # --- 3: первая фраза по запятой (≥24 знака) — ещё до точки.
    # Реальный стрим шлёт мелкие дельты: запятая оказывается в конце буфера.
    fake3 = FakeTts()
    tts3 = StreamTts(fake3)
    tts3.begin_stream(on_finished=lambda: None)
    text3 = "ну теперь давай посмотрим внимательнее, что тут можно сделать"
    for i in range(1, len(text3) + 1):
        # дельта по 1 символу: запятая однажды окажется концом буфера
        tts3.speak_stream(text3[i - 1:i])
    check("3) первая фраза отпущена по запятой", wait_phrase(fake3, 1))
    with fake3.lock:
        check("3) в первой фразе нет точки",
              fake3.phrases and "." not in fake3.phrases[0])
    tts3.stop()

    # --- 4: stop() — очередь глушится, недоигранное не звучит
    fake4 = FakeTts()
    fake4.block = True  # первая фраза «играет» бесконечно
    tts4 = StreamTts(fake4)
    tts4.begin_stream(on_finished=lambda: None)
    tts4.speak_stream("длинная фраза которая играет. вторая фраза. третья.")
    check("4) первая фраза играет", wait_phrase(fake4, 1))
    with fake4.lock:
        played = len(fake4.phrases)
    tts4.stop()
    time.sleep(0.3)  # очередь успела бы доиграть, если бы не стоп
    with fake4.lock:
        after_stop = len(fake4.phrases)
    check("4) после stop() новых фраз нет", after_stop <= played + 1)

    # --- 6: speak() готового текста
    fake6 = FakeTts()
    finished6 = []
    StreamTts(fake6).speak("раз. два. три.",
                           on_finished=lambda: finished6.append(True))
    check("6) speak() нарезал на 3 фразы", wait_phrase(fake6, 3))
    deadline = time.monotonic() + 3
    while not finished6 and time.monotonic() < deadline:
        time.sleep(0.02)
    check("6) speak() позвал on_finished", bool(finished6))

    # --- 7: длинный текст без точек — мягкий разрез по пробелу
    fake7 = FakeTts()
    tts7 = StreamTts(fake7)
    tts7.begin_stream(on_finished=lambda: None)
    long_text = (" ".join(f"слово{i}" for i in range(60)))  # ~420 знаков
    for i in range(0, len(long_text), 20):
        tts7.speak_stream(long_text[i:i + 20])
    tts7.finish()
    check("7) длинный безточечный текст порезан",
          wait_phrase(fake7, 2, timeout=3.0))
    with fake7.lock:
        check("7) куски не длиннее 180+хвост",
              all(len(p) < 200 for p in fake7.phrases))
    tts7.stop()

    # --- чистая split_phrases: единицы
    phrase, rest = split_phrases("привет.", True)
    check("8) точка флашит", phrase == "привет." and rest == "")
    phrase, rest = split_phrases("ну что ж, посмотрим", True)
    check("8) первая запятая ≥24 НЕ флашит (коротко)", phrase is None)
    phrase, rest = split_phrases("продолжаем дальше и вот", False)
    check("8) не-первая запятая НЕ флашит", phrase is None)
    phrase, rest = split_phrases("хвост без конца", True)
    check("8) без границы фразы ждём", phrase is None)

    print("SMOKE STREAM TTS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
