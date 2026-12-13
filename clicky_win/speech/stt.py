"""Микрофон + локальный Whisper.

Аналог BuddyDictationManager.swift + провайдеров транскрипции из оригинала,
только вместо облачного AssemblyAI — faster-whisper целиком офлайн.
"""

from __future__ import annotations

import io
import threading
import wave

import numpy as np

from ..config import SpeechConfig

SAMPLE_RATE = 16_000


class SttError(RuntimeError):
    """Ошибка записи или распознавания с человекочитаемым текстом."""


class PushToTalkRecorder:
    """Пишет моно 16 кГц int16 с микрофона, пока зажата клавиша."""

    def __init__(self, level_callback=None):
        self._level_callback = level_callback
        self._stream = None
        self._audio_frames: list = []

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        import sounddevice as sd

        self._audio_frames = []

        def on_audio(indata, frame_count, time_info, stream_status):
            self._audio_frames.append(indata.copy())
            if self._level_callback is not None:
                samples = indata[:, 0].astype("float32") / 32768.0
                rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
                self._level_callback(min(1.0, rms * 12.0))

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                          dtype="int16", callback=on_audio)
            self._stream.start()
        except Exception as error:
            self._stream = None
            raise SttError(f"микрофон недоступен: {error}") from error

    def stop_and_get_wav(self) -> bytes:
        """Остановить запись и вернуть WAV-байты (пустой массив, если молчали)."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if not self._audio_frames:
            samples = np.zeros(1, dtype="int16")
        else:
            samples = np.concatenate(self._audio_frames)[:, 0]
        self._audio_frames = []

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(SAMPLE_RATE)
            wav_file.writeframes(samples.tobytes())
        return buffer.getvalue()


class WhisperStt:
    """Ленивая загрузка faster-whisper; тредозащищённая транскрипция WAV.

    device="auto": GPU берём только если он есть И CUDA-рантайм загружается
    (на машинах без cublas64_12.dll тихо и осмысленно падаем на CPU).
    """

    def __init__(self, config: SpeechConfig):
        self.config = config
        self._model = None
        self._load_lock = threading.Lock()
        self.loaded = False
        self.load_error: str | None = None
        self.device_used: str | None = None
        self.device_note: str = ""
        self._cuda_dll_handles_added: list = []

    def preload(self, on_loaded=None, on_error=None) -> None:
        """Прогрев модели в фоне, чтобы первый вопрос не ждал загрузки."""
        def worker():
            try:
                self.ensure_loaded()
                if on_loaded is not None:
                    on_loaded()
            except SttError as error:
                self.load_error = str(error)
                if on_error is not None:
                    on_error(str(error))

        threading.Thread(target=worker, daemon=True).start()

    def _add_cuda_dll_dirs(self) -> None:
        """speech.cuda_dll_dirs: папки с CUDA-DLL (например, bin от LM Studio)."""
        import os
        from pathlib import Path
        if not hasattr(os, "add_dll_directory"):
            return
        for raw_dir in getattr(self.config, "cuda_dll_dirs", []) or []:
            candidate = Path(raw_dir).expanduser()
            if candidate.is_dir():
                try:
                    self._cuda_dll_handles_added.append(os.add_dll_directory(str(candidate)))
                except OSError:
                    pass

    def _cuda_runtime_ok(self) -> bool:
        """Есть ли GPU и грузится ли CUDA-рантайм (cublas64_12), который НЕ кладут в wheel."""
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() <= 0:
                self.device_note = ""
                return False
        except Exception:
            return False
        try:
            import ctypes
            ctypes.CDLL("cublas64_12.dll")
            return True
        except OSError:
            self.device_note = (
                "ГПУ есть, но cublas64_12.dll не нашлась — Whisper будет работать на CPU. "
                "Для GPU: скопируйте cublas64_12.dll (есть, например, в папке LM Studio) в папку "
                "с Clicky.exe, или пропишите её папку в speech.cuda_dll_dirs, "
                "или установите CUDA 12 Runtime."
            )
            print(f"[clicky] {self.device_note}")
            return False

    def _device_candidates(self) -> list[str]:
        self._add_cuda_dll_dirs()
        wanted = (self.config.whisper_device or "auto").lower()
        if wanted == "cpu":
            return ["cpu"]
        if wanted == "cuda":
            # Явно просили GPU — пробуем его, но при отсутствии CUDA не падаем, а уходим на CPU.
            return ["cuda", "cpu"]
        return ["cuda", "cpu"] if self._cuda_runtime_ok() else ["cpu"]

    def ensure_loaded(self) -> None:
        with self._load_lock:
            if self._model is not None:
                return
            self._configure_hf_home()
            try:
                from faster_whisper import WhisperModel
            except Exception as error:
                raise SttError(
                    f"не удалось загрузить faster-whisper: {error}") from error
            last_error: Exception | None = None
            for device in self._device_candidates():
                try:
                    self._model = WhisperModel(self.config.whisper_model,
                                               device=device, compute_type="int8")
                    self.device_used = device
                    self.loaded = True
                    self.load_error = None
                    return
                except Exception as error:
                    last_error = error
                    if device == "cuda":
                        self.device_note = (
                            f"ГПУ-режим не завёлся ({error}) — пробую CPU. "
                            "Обычно помогает копирование cublas64_12.dll в папку с Clicky.exe "
                            "или указание speech.cuda_dll_dirs."
                        )
                        print(f"[clicky] {self.device_note}")
            raise SttError(
                f"не удалось загрузить whisper '{self.config.whisper_model}': {last_error}") from last_error

    def _resolve_device(self) -> str:
        """Устройство, которое реально будет использовано (для логов/selftest)."""
        if self.device_used:
            return self.device_used
        return self._device_candidates()[0]

    def _configure_hf_home(self) -> None:
        """Кэш моделей держим в проекте (speech.hf_home), если он задан.

        Если нужная модель уже в кэше — включаем HF_HUB_OFFLINE: на ПК без
        интернета huggingface_hub иначе тратит минуты на сетевые проверки.
        """
        import os
        from pathlib import Path

        from ..app_paths import app_dir
        hf_home = (self.config.hf_home or "").strip()
        if not hf_home:
            return
        project_root = app_dir()
        resolved_home = Path(hf_home)
        if not resolved_home.is_absolute():
            resolved_home = project_root / resolved_home
        resolved_home.mkdir(parents=True, exist_ok=True)
        os.environ["HF_HOME"] = str(resolved_home)
        model_cached = any((resolved_home / "hub").glob(f"models--*{self.config.whisper_model}*"))
        if model_cached:
            os.environ["HF_HUB_OFFLINE"] = "1"

    def transcribe_wav(self, wav_bytes: bytes) -> str:
        self.ensure_loaded()
        try:
            segments, _ = self._model.transcribe(
                io.BytesIO(wav_bytes),
                language=self.config.language or None,
                vad_filter=True,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as error:
            raise SttError(f"распознавание не удалось: {error}") from error
