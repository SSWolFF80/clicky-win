"""Голосовой контур «Зиночки» (шлюз personal-ai-assistant на 10.10.90.102:8000).

ASR: GigaAM-v3, TTS: OmniVoice — уже развёрнуты и работают; протокол —
POST /v1/asr (multipart audio -> {text}) и POST /v1/tts ({prompt} -> wav),
авторизация Bearer MODEL_API_KEY. Классы повторяют интерфейс локальных
WhisperStt/LocalTt (утиная типизация), поэтому ClickyApp ничего не меняет.
При сетевом сбое — честный откат на локальный Whisper/SAPI.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import uuid

import httpx

from .stt import SttError


class GatewayError(RuntimeError):
    pass


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"} if token else {}


class GatewayStt:
    """Распознавание речи через шлюз. Duck-тип WhisperStt."""

    def __init__(self, config, fallback=None):
        self.config = config
        self.base = (config.gateway_url or "").rstrip("/")
        self.device_used = "gateway"
        self.device_note = ""
        self._fallback = fallback
        self._fallback_lock = threading.Lock()

    # --- подготовка (интерфейс WhisperStt) ---

    def preload(self, on_loaded=None, on_error=None) -> None:
        def worker():
            try:
                self.ensure_loaded()
                if on_loaded:
                    on_loaded()
            except Exception as error:
                if on_error:
                    on_error(error)
        threading.Thread(target=worker, daemon=True).start()

    def ensure_loaded(self) -> None:
        if not self.base:
            raise GatewayError("speech.gateway_url пустой")
        try:
            ready = httpx.get(f"{self.base}/v1/health/ready", timeout=5).json()
        except Exception as error:
            raise GatewayError(f"шлюз {self.base} не отвечает ({error.__class__.__name__})") from error
        if not (ready.get("backends") or {}).get("asr"):
            raise GatewayError("на шлюзе asr не готов")
        self.device_note = f"шлюз {self.base} (GigaAM)"

    # --- распознавание ---

    def transcribe_wav(self, wav_bytes: bytes) -> str:
        try:
            response = httpx.post(
                f"{self.base}/v1/asr",
                headers=_headers(self.config.gateway_token),
                files={"audio": ("speech.wav", wav_bytes, "audio/wav")},
                data={"language": self.config.language or "ru"},
                timeout=httpx.Timeout(5.0, read=60.0),
            )
        except httpx.HTTPError as error:
            return self._fallback_transcribe(wav_bytes, f"шлюз молчит ({error.__class__.__name__})")
        if response.status_code != 200:
            return self._fallback_transcribe(wav_bytes, f"шлюз ответил {response.status_code}")
        text = (response.json() or {}).get("text", "")
        self.device_note = f"шлюз {self.base} (GigaAM)"
        return text

    def _fallback_transcribe(self, wav_bytes: bytes, why: str) -> str:
        with self._fallback_lock:
            if self._fallback is None:
                from .stt import WhisperStt
                self._fallback = WhisperStt(self.config)
        self.device_note = f"{why}; транскрибирую локально (whisper)"
        return self._fallback.transcribe_wav(wav_bytes)


class GatewayTts:
    """Синтез речи через шлюз (OmniVoice, тёплый женский тембр). Duck-тип LocalTts."""

    MAX_CHARS = 1200

    def __init__(self, config, fallback=None):
        self.config = config
        self.base = (config.gateway_url or "").rstrip("/")
        self.enabled = bool(self.base)
        self._fallback = fallback
        self._stop = threading.Event()
        self._mci_alias = ""
        self._speaking = False

    def speak(self, text: str, on_finished=None) -> None:
        text = (text or "").strip()
        if not self.enabled or not text:
            if on_finished:
                on_finished()
            return
        self._stop.clear()
        self._speaking = True

        def worker():
            try:
                wav = self._synthesize(text[:self.MAX_CHARS])
                self._play_wav_blocking(wav)
            except GatewayError:
                self._speak_fallback(text, on_finished)
                return
            self._speaking = False
            if on_finished:
                on_finished()

        threading.Thread(target=worker, daemon=True).start()

    def _speak_fallback(self, text: str, on_finished) -> None:
        if self._fallback is None:
            from .tts import LocalTts
            self._fallback = LocalTts(self.config)
        self._speaking = False
        self._fallback.speak(text, on_finished)

    def _synthesize(self, text: str) -> bytes:
        try:
            response = httpx.post(
                f"{self.base}/v1/tts",
                headers=_headers(self.config.gateway_token),
                json={"prompt": text, "language": self.config.language or "ru"},
                timeout=httpx.Timeout(5.0, read=120.0),
            )
        except httpx.HTTPError as error:
            raise GatewayError(f"шлюз tts не ответил ({error.__class__.__name__})") from error
        if response.status_code != 200 or not response.content[:4] == b"RIFF":
            raise GatewayError(f"tts вернул {response.status_code}")
        return response.content

    # --- воспроизвание wav без Qt-потока: winmm MCI (блокирует свой воркер-тред) ---

    def _play_wav_blocking(self, wav: bytes) -> None:
        if sys.platform != "win32":
            raise GatewayError("mci только на windows")
        import ctypes

        alias = "clicky_tts_" + uuid.uuid4().hex[:8]
        self._mci_alias = alias
        handle, path = tempfile.mkstemp(suffix=".wav", prefix="clicky_voice_")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(wav)
            open_cmd = f'open "{path}" type mpegvideo alias {alias}'
            if ctypes.windll.winmm.mciSendStringW(open_cmd, None, 0, None):
                raise GatewayError("mci не открыл wav")
            try:
                if ctypes.windll.winmm.mciSendStringW(f"play {alias} wait", None, 0, None):
                    raise GatewayError("mci не воспроизвёл wav")
            finally:
                ctypes.windll.winmm.mciSendStringW(f"close {alias}", None, 0, None)
        finally:
            self._mci_alias = ""
            try:
                os.remove(path)
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        alias = self._mci_alias
        if alias and sys.platform == "win32":
            import ctypes
            ctypes.windll.winmm.mciSendStringW(f"stop {alias}", None, 0, None)
        if self._fallback is not None:
            self._fallback.stop()
