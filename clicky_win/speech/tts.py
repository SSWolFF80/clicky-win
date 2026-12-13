"""Озвучка ответов: локальный SAPI через pyttsx3 (аналог ElevenLabsTTSClient.swift).

В Windows голоса есть из коробки и работают офлайн. Piper — опция на будущее.
"""

from __future__ import annotations

import threading

from ..config import SpeechConfig


class LocalTts:
    """pyttsx3/SAPI в отдельном потоке, чтобы не блокировать GUI во время речи."""

    def __init__(self, config: SpeechConfig):
        self.config = config
        self._lock = threading.Lock()
        self._engine = None
        self.is_playing = False
        self._stop_requested = threading.Event()
        self.enabled = config.tts_provider.lower() in ("sapi", "windows", "pyttsx3")
        self.last_error: str | None = None

    def _make_engine(self):
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", int(self.config.tts_rate))
        wanted_voice = self.config.tts_voice.strip().lower()
        if wanted_voice:
            for voice in engine.getProperty("voices"):
                haystack = f"{voice.id} {getattr(voice, 'name', '')} {getattr(voice, 'languages', '')}".lower()
                if wanted_voice in haystack:
                    engine.setProperty("voice", voice.id)
                    break
        return engine

    def speak(self, text: str, on_finished=None) -> None:
        """Озвучить текст. on_finished() — в GUI-потоке после окончания речи."""
        text = (text or "").strip()
        if not self.enabled or not text:
            if on_finished is not None:
                on_finished()
            return

        def worker():
            with self._lock:
                self.is_playing = True
                self._stop_requested.clear()
                try:
                    if self._engine is None:
                        self._engine = self._make_engine()
                    self._engine.say(text)
                    self._engine.runAndWait()
                    self.last_error = None
                except Exception as error:
                    self.last_error = f"озвучка не удалась: {error}"
                    print(f"[clicky] {self.last_error}")
                finally:
                    self.is_playing = False
                    if on_finished is not None:
                        try:
                            on_finished()
                        except Exception:
                            pass

        threading.Thread(target=worker, daemon=True).start()

    def stop(self) -> None:
        self._stop_requested.set()
        engine = self._engine
        if engine is not None and self.is_playing:
            try:
                engine.stop()
            except Exception:
                pass
