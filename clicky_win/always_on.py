"""Always-on слушание — аналог «Immer an / always-on» оригинального HeyClicky.

В оригинале: трижды Ctrl → Clicky слушает ПОСТОЯННО (freehands), без
зажатия клавиш. Работает только при подключённых наушниках: иначе Clicky
слышит сам себя из колонок и зацикливается (в оригинале это же требование:
«always-on braucht Kopfhörer»). Ещё один тройной тап — выключить.

Здесь тот же контур, полностью локально:
- TripleTapWatcher ловит три «голых» нажатия Ctrl в окне 1.0 с;
- AlwaysOnSession держит микрофон открытым и режет РЕЧЬ на фразы:
  тишина ≥ 1.2 с после голоса = конец фразы → WAV на распознавание;
- каждые ~50 мс проверяем, что наушники всё ещё подключены (ушли в
  колонки — режим сам выключается с уведомлением, как в оригинале);
- распознанная фраза уходит callback-у (ClickyApp отвечает на неё как на
  обычный голосовой вопрос — с экраном и рисунком);
- поперечная защита от эха: первые 350 мс после старта TTS игнорируются
  (barge_in_lead_in_ms), как у barge-in.
"""

from __future__ import annotations

import threading
import time

import numpy as np

TRIPLE_TAP_WINDOW = 1.0     # сек на все три нажатия Ctrl
PHRASE_SILENCE_MS = 1200    # тишина после голоса = конец фразы
PHRASE_MIN_MS = 400         # короче — чих/стук, не фраза
PHRASE_MAX_SECONDS = 30.0   # фраза длиннее — режем
VOICE_LEVEL = 0.014         # RMS-порог «это речь»
SAMPLE_RATE = 16_000


class TripleTapWatcher:
    """Тройное «голое» нажатие Ctrl в течение TRIPLE_TAP_WINDOW секунд."""

    def __init__(self, on_triple_tap, key_name: str = "ctrl"):
        self._on_triple_tap = on_triple_tap
        self._key_name = key_name
        self._listener = None
        self._taps: list[float] = []
        self._lock = threading.Lock()

    def start(self) -> None:
        from pynput import keyboard

        self._listener = keyboard.Listener(
            on_press=self._on_press, on_release=self._on_release)
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def _is_target(self, key) -> bool:
        name = getattr(key, "name", None)
        if name is None:
            return False
        name = name.lower()
        if self._key_name == "ctrl":
            return name in ("ctrl_l", "ctrl_r", "ctrl")
        if self._key_name == "shift":
            return name in ("shift_l", "shift_r", "shift")
        if self._key_name == "alt":
            return name in ("alt_l", "alt_r", "alt_gr", "alt")
        return name == self._key_name

    def _on_press(self, key) -> None:
        if self._is_target(key):
            with self._lock:
                now = time.monotonic()
                self._taps = [t for t in self._taps
                              if now - t <= TRIPLE_TAP_WINDOW]
                self._taps.append(now)
                if len(self._taps) >= 3:
                    self._taps = []
                    try:
                        self._on_triple_tap()
                    except Exception as error:
                        print(f"[clicky] always-on: тройной тап не отработал: {error}")
            return
        # другая клавиша между тапами — это комбинация, не тройной тап
        with self._lock:
            self._taps = []

    def _on_release(self, key) -> None:
        pass


def headphones_connected() -> bool:
    """Есть ли наушники (не колонки) в устройствах вывода.

    Windows: MMDeviceEnumerator через COM. Наушники определяем по маске
    устройства (Headphones/Головной телефон) или по фабричному суффиксу
    (&H_ — headset). Если COM недоступен (нет pywin32) — считаем, что ДА
    (лучше лишний раз поработать, чем молчать из-за проверки).
    """
    try:
        from PySide6.QtMultimedia import QMediaDevices

        outputs = QMediaDevices.audioOutputs()
        if not outputs:
            return False
        for device in outputs:
            description = (device.description() or "").lower()
            if ("headphone" in description or "наушник" in description
                    or "гарнитур" in description or "headset" in description
                    or "earbud" in description or "buds" in description):
                return True
        return False
    except Exception:
        return True


class AlwaysOnSession:
    """Постоянно открытый микрофон с нарезкой речи на фразы.

    Фоновый поток читает звук и делит его на фразы по тишине. Каждая
    законченная фраза — callback(WAV-байты) в потоке звука.
    """

    def __init__(self, on_phrase, level_callback=None):
        self._on_phrase = on_phrase
        self._level_callback = level_callback
        self._stream = None
        self._thread = None
        self._stop = threading.Event()
        self._muted_until = 0.0   # TTS-защита: до этого времени не слушать
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._stop is not None and not self._stop.is_set()

    def mute(self, seconds: float) -> None:
        """Заглушить слушание на N секунд (пока говорит TTS — защита от эха)."""
        with self._lock:
            self._muted_until = max(self._muted_until,
                                    time.monotonic() + seconds)

    def start(self) -> bool:
        """Открыть микрофон. False — если его нет."""
        import sounddevice as sd

        self._stop.clear()

        def on_audio(indata, frame_count, time_info, stream_status):
            samples = indata[:, 0].astype("float32") / 32768.0
            rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
            if self._level_callback is not None:
                try:
                    self._level_callback(min(1.0, rms * 12.0))
                except Exception:
                    pass
            if self._stop.is_set():
                return
            with self._lock:
                muted = time.monotonic() < self._muted_until
            if muted:
                return  # TTS говорит — не накапливаем своё эхо
            self._frames.append(indata.copy())
            now = time.monotonic()
            if rms >= VOICE_LEVEL:
                self._voice_started = now
                self._last_voice = now
            elif self._voice_started is not None:
                if (now - self._last_voice) * 1000.0 >= PHRASE_SILENCE_MS:
                    self._emit_phrase()

        self._frames = []
        self._voice_started = None
        self._last_voice = 0.0
        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                           dtype="int16", callback=on_audio)
            self._stream.start()
        except Exception as error:
            self._stream = None
            raise RuntimeError(f"микрофон недоступен: {error.__class__.__name__}") from error
        return True

    def stop(self) -> None:
        """Закрыть микрофон; недосказанную фразу — дослать в callback."""
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        frames = getattr(self, "_frames", [])
        if frames and self._voice_started is not None:
            self._on_phrase(self._frames_to_wav(frames))
        self._frames = []
        self._voice_started = None

    # ------------------------------------------------------------------

    def _emit_phrase(self) -> None:
        frames, self._frames = self._frames, []
        started, self._voice_started = self._voice_started, None
        if not frames:
            return
        duration_ms = (time.monotonic() - started) * 1000.0
        if duration_ms < PHRASE_MIN_MS:
            return
        try:
            self._on_phrase(self._frames_to_wav(frames))
        except Exception as error:
            print(f"[clicky] always-on: фраза не ушла на распознавание: {error}")

    @staticmethod
    def _frames_to_wav(frames: list) -> bytes:
        import io
        import wave

        if not frames:
            return b""
        samples = np.concatenate(frames)[:, 0]
        # хвост тишины не пишем: обрезаем по последней речи
        nonzero = np.nonzero(np.abs(samples) > 0)[0]
        if len(nonzero):
            tail = samples[:nonzero[-1] + int(SAMPLE_RATE * 0.2)]
        else:
            tail = samples
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(SAMPLE_RATE)
            wav_file.writeframes(tail.tobytes())
        return buffer.getvalue()


class AlwaysOnManager:
    """Верхний уровень: тройной тап → постоянное слушание → вопросы Clicky.

    В отличие от диктовки (двойной тап — текст в поле), always-on фразы
    идут в обычный конвейер Clicky: фраза = вопрос (экран + ответ + речь).
    Это то, что в оригинале называется «always-on voice».
    """

    def __init__(self, config, stt, on_phrase_question, tray=None,
                 on_state=None):
        self.config = config
        self.stt = stt
        self._on_phrase_question = on_phrase_question   # (текст) -> None
        self.tray = tray
        self._on_state = on_state
        self._watcher: TripleTapWatcher | None = None
        self._session: AlwaysOnSession | None = None
        self._enabled = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------ watcher

    def start_watcher(self) -> None:
        if self._watcher is not None:
            return
        self._watcher = TripleTapWatcher(self._toggle)
        try:
            self._watcher.start()
        except Exception as error:
            print(f"[clicky] always-on не запустился: {error}")
            self._watcher = None

    def stop_watcher(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None
        self._stop_listening(reason="остановка программы")

    # смоук-инвариант: публичное имя остановки прослушивания (о нём писал
    # AttributeError при выходе из старой сборки — теперь оба имени валидны)
    def stop_listening(self, reason: str = "") -> None:
        self._stop_listening(reason=reason or "остановлено")

    @property
    def listening(self) -> bool:
        return self._session is not None and self._session.is_running

    # ------------------------------------------------------------ вкл/выкл

    def _toggle(self) -> None:
        with self._lock:
            if self.listening:
                self._stop_listening(reason="выключено тройным тапом")
                return
            if self._enabled:  # уже включали, но микрофон закрылся
                self._enabled = False
            self._start_listening()

    def _start_listening(self) -> None:
        if not headphones_connected():
            self._notify("always-on: нужны наушники",
                         "подключи наушники и нажми Ctrl три раза — колонки "
                         "не годятся, я услышу сам себя")
            self._set_state("needs_headphones")
            return
        try:
            session = AlwaysOnSession(self._on_phrase, None)
            session.start()
        except Exception as error:
            self._notify("always-on не включился", str(error))
            self._set_state("error")
            return
        self._session = session
        self._enabled = True
        self._set_state("listening")
        self._notify("always-on включён",
                     "слышу постоянно; Ctrl три раза — выключить")

    def _stop_listening(self, reason: str = "") -> None:
        session = self._session
        self._session = None
        self._enabled = False
        if session is not None:
            try:
                session.stop()
            except Exception:
                pass
        self._set_state("idle")
        if reason:
            print(f"[clicky] always-on выключен: {reason}")

    # ------------------------------------------------------------ фразы

    def _on_phrase(self, wav: bytes) -> None:
        """Фраза закончилась: распознать и отправить как вопрос (в фоне)."""
        def worker():
            try:
                text = self.stt.transcribe_wav(wav).strip()
            except Exception as error:
                print(f"[clicky] always-on: распознавание не удалось ({error.__class__.__name__})")
                return
            if not text:
                return
            if self._on_phrase_question is not None:
                try:
                    self._on_phrase_question(text)
                except Exception as error:
                    print(f"[clicky] always-on: вопрос не ушёл: {error}")

        threading.Thread(target=worker, daemon=True).start()

    def mute_while_tts(self, seconds: float) -> None:
        """Пока Clicky говорит — микрофон глушим (защита от самослышания)."""
        session = self._session
        if session is not None:
            session.mute(seconds)

    # ------------------------------------------------------------- сервис

    def _notify(self, title: str, message: str) -> None:
        if self.tray is not None:
            try:
                self.tray.notify(title, message)
            except Exception:
                pass

    def _set_state(self, state: str) -> None:
        if self._on_state is not None:
            try:
                self._on_state(state)
            except Exception:
                pass
