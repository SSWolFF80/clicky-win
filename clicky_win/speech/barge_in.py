"""Перебивание голоса (barge-in): Clicky замолкает, когда пользователь заговаривает.

Две части:

* ``BargeInDetector`` — ЧИСТАЯ логика без железа: на поток ``(уровень_микрофона,
  длительность_мс)`` отвечает, начал ли человек говорить. Чтобы не перебивать себя
  же из колонок, срабатывает только на ОДИН из двух честных признаков живой речи:

    1) «всплеск после тишины»: сначала микрофон молчит ``quiet_ms`` ниже
       ``quiet_level`` (пауза между фразами Clicky), а потом уровень держится
       выше ``level`` дольше ``on_ms``;
    2) «громко поверх»: уровень сразу выше ``strong_level`` дольше ``on_ms`` —
       человек перекрывает голос Clicky, даже если до этого колонки играли.

     Первые ``lead_in_ms`` своей речи игнорируем (хвост запуска/эхо).

* ``BargeInWatcher`` — открывает отдельный поток ввода sounddevice ТОЛЬКО на время
  речи Clicky, считает RMS и кормит детектор; по срабатыванию зовёт ``on_triggered``
  (там ``tts.stop()``) и закрывает поток. Микрофон во время LISTENING не занят
  (запись идёт в другой момент), поэтому второй InputStream не конфликтует.
"""

from __future__ import annotations

import threading


class BargeInDetector:
    """Машинка состояний: молчание-then-всплеск ИЛИ громкий перекрывающий голос."""

    def __init__(self, *, level: float = 0.035, on_ms: float = 220.0,
                 quiet_level: float = 0.02, quiet_ms: float = 180.0,
                 lead_in_ms: float = 350.0, strong_level: float = 0.09):
        self.level = level
        self.on_ms = on_ms
        self.quiet_level = quiet_level
        self.quiet_ms = quiet_ms
        self.lead_in_ms = lead_in_ms
        self.strong_level = strong_level
        self.reset()

    def reset(self) -> None:
        self._t = 0.0            # накопленное время с начала речи, мс
        self._silence_ms = 0.0   # текущая непрерывная тишина, мс
        self._speech_ms = 0.0    # текущая непрерывная «речь», мс
        self._run_armed = False  # допустимо ли считать текущий всплеск человеком
        self._saw_strong = False
        self._fired = False

    @property
    def fired(self) -> bool:
        return self._fired

    def feed(self, level: float, dt_ms: float) -> bool:
        """Скормить один отсчёт уровня за dt_ms. True — человек начал говорить (один раз)."""
        if self._fired:
            return False
        self._t += max(0.0, dt_ms)
        if self._t < self.lead_in_ms:
            return False

        if level >= self.level:                      # считаем, что это речь
            if self._speech_ms <= 0.0:               # начало всплеска: решаем, человек ли это
                self._run_armed = (self._silence_ms >= self.quiet_ms
                                   or level >= self.strong_level)
                self._saw_strong = level >= self.strong_level
            elif level >= self.strong_level:         # внутри всплеска стали громко — тоже человек
                self._saw_strong = True
                self._run_armed = True
            self._speech_ms += dt_ms
            self._silence_ms = 0.0
            if self._speech_ms >= self.on_ms and self._run_armed:
                self._fired = True
                return True
        else:                                        # тише порога
            self._speech_ms = 0.0
            self._run_armed = False
            if level < self.quiet_level:
                self._silence_ms += dt_ms
            # между quiet_level и level — «неопределённо»: тишину не копим, речь сбрасываем
        return False


class BargeInWatcher:
    """Слушает микрофон во время речи Clicky и зовёт ``on_triggered`` при перебивании."""

    SAMPLE_RATE = 16_000

    def __init__(self, detector: BargeInDetector, on_triggered, block_size: int = 512):
        self.detector = detector
        self.on_triggered = on_triggered
        self.block_size = block_size
        self._stream = None
        self._stop = threading.Event()
        self._dt_ms = block_size / self.SAMPLE_RATE * 1000.0
        self.triggered = False

    @property
    def running(self) -> bool:
        return self._stream is not None

    def start(self) -> bool:
        """Открыть поток ввода. False, если микрофон/платформа недоступны (тихо)."""
        try:
            import numpy as np
            import sounddevice as sd
        except Exception:
            return False

        def callback(indata, frame_count, time_info, stream_status):
            if self._stop.is_set():
                return
            try:
                samples = indata[:, 0].astype("float32") / 32768.0
                rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
            except Exception:
                return
            if self.detector.feed(rms, self._dt_ms):
                self.triggered = True
                self._stop.set()
                try:
                    self.on_triggered()
                except Exception:
                    pass
                self.stop()

        try:
            self._stream = sd.InputStream(samplerate=self.SAMPLE_RATE, channels=1,
                                          dtype="int16", blocksize=self.block_size,
                                          callback=callback)
            self._stream.start()
        except Exception:
            self._stream = None
            return False
        return True

    def stop(self) -> None:
        self._stop.set()
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
