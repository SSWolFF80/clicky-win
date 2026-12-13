"""Стриминговая озвучка: фразы уходят в TTS не дожидаясь конца ответа.

Принцип взят из personal-ai-assistant (apps/model_gateway/session.py,
generate_turn + stream_tts): LLM-стрим накапливается в буфер, и как только
в нём появляется законченная фраза — она сразу уходит в очередь на
синтез/проигрывание. Первый чанк можно синтезировать в ускоренном режиме,
чтобы голос начинался как можно раньше (там это tts_first_chunk_num_step).

Здесь тот же алгоритм адаптирован под Clicky:
- speak_stream(delta) кормится дельтами LLM-стрима;
- граница фразы: конец предложения (.!?;:…), для первой фразы — раньше
  (запятая при ≥24 символах или ~90 символах буфера), дальше мягкий
  разрез по последнему пробелу при 180+;
- очередь фраз (maxsize 4, как tts_queue_max_phrases) читает воркер:
  синтез → проигрывание → следующая; хвост — по finish();
- stop() гасит очередь и играет немедленно: barge-in не ждёт конца фразы
  (это и было жалобой: «фраза договаривается до конца»).

Работает с любым TTS-провайдером Clicky (LocalTts/GatewayTts):
провайдер получает короткие фразы, а не весь текст одним куском.
"""

from __future__ import annotations

import re
import threading

# Границы предложения/паузы в речи: точка, !, ?, ;, :, многоточие.
_FLUSH_ENDINGS = (".", "!", "?", ";", ":", "…")
# Первая фраза: раньше слышен голос — по запятой (если уже есть 24+ знака)
_FIRST_COMMA_MIN = 24
_FIRST_SOFT_MAX = 90
# Дальше: мягкий разрез, чтобы не копить длиннющие куски.
_SOFT_MAX = 180


def split_phrases(buffer: str, first_pending: bool) -> tuple[str | None, str]:
    """Выделить готовую фразу из буфера стрима; вернуть (фраза|None, остаток).

    Тот же принцип, что в personal-ai-assistant generate_turn, но границу
    ищем ВНУТРИ буфера (до последнего знака-границы), а не только в его
    конце — иначе большие дельты и speak() цельного текста не режутся:
    - конец предложения (.!?;:…) — отдаём всё до ПОСЛЕДНЕГО такого знака;
    - первая фраза ещё не отправлена: запятая при ≥24 знаках или 90+ знаков
      → мягкий разрез по последнему пробелу (LLM стримит субтокенами,
      посреди слова резать нельзя);
    - дальше: 180+ знаков → мягкий разрез по пробелу.
    """
    stripped = buffer.rstrip()
    if not stripped:
        return None, buffer

    # конец предложения: первая граница после начала буфера — остальное
    # ждёт следующего раза (в буфере может быть много предложений)
    for index, char in enumerate(stripped):
        if char in _FLUSH_ENDINGS:
            return buffer[:index + 1], buffer[index + 1:]

    # первая фраза: по запятой (≥24 знаков) голос слышен раньше всего
    if first_pending and stripped.endswith(",") \
            and len(stripped) >= _FIRST_COMMA_MIN:
        return buffer, ""

    # мягкие границы: ранняя первая фраза и защита от переполнения
    if (first_pending and len(stripped) >= _FIRST_SOFT_MAX) \
            or len(buffer) >= _SOFT_MAX:
        space = stripped.rfind(" ")
        if space > 0:
            return buffer[:space], buffer[space + 1:]
        if len(buffer) >= _SOFT_MAX:
            # аварийно: длинный буфер без пробелов — режем как есть
            return buffer, ""
    return None, buffer


def _sanitize_for_tts(text: str) -> str:
    """Убрать markdown-украшения и ссылки, чтобы синтезатор не читал их вслух."""
    cleaned = re.sub(r"[*_#`]+", "", text)
    # ссылка в скобках — вместе со скобками; голая — целиком
    cleaned = re.sub(r"\s*[\(\[]\s*(?:https?://|www\.)[^\)\]]*[\)\]]",
                     "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:https?://|www\.)\S+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([.,;:!?\n])", r"\1", cleaned)
    return cleaned.strip()


class StreamTts:
    """Фразовый конвейер «стрим LLM → очередь → TTS», с мгновенным стопом.

    Готовый текст по-прежнему озвучивается методом speak() (как раньше),
    а стриминговый путь — speak_stream()/finish(): приложение кормит дельты
    по мере генерации, голос начинает говорить с первой фразы, не дожидаясь
    полного ответа. on_first_speech() дергается один раз, когда фразы уже
    пошли в провайдер (аналог ack в personal-ai: «голос начинается сразу»).
    """

    _QUEUE_MAX = 4  # фраз в очереди, как tts_queue_max_phrases

    def __init__(self, tts, on_first_speech=None):
        self._tts = tts
        self._on_first_speech = on_first_speech
        self._lock = threading.Lock()
        self._queue: list[str] = []
        self._queue_cond = threading.Condition(self._lock)
        self._buffer = ""
        self._first_pending = True
        self._active = False
        self._finished = False
        self._stopped = False
        self._thread: threading.Thread | None = None
        self._first_speech_fired = False
        # on_finished вызывается РОВНО один раз на цикл речи
        self._on_finished = None

    # ------------------------------------------------------------ стрим

    @property
    def active(self) -> bool:
        return self._active

    def speak_stream(self, delta: str) -> None:
        """Получить очередную дельту LLM-стрима и поставить фразы в очередь."""
        if not delta:
            return
        with self._queue_cond:
            if self._stopped or self._finished:
                return
            if not self._active:
                return  # цикл ещё не начат (см. begin_stream)
            self._buffer += delta
            phrase, self._buffer = split_phrases(self._buffer,
                                                 self._first_pending)
            if phrase is not None:
                self._enqueue(phrase)

    def begin_stream(self, on_finished=None) -> None:
        """Начать стриминговый цикл речи: воркер поднимается сразу.

        Вызывается ДО первой дельты: если ответ короткий и одной дельтой,
        воркер всё равно живёт и корректно позовёт on_finished по finish().
        """
        self._begin(on_finished)

    def finish(self) -> None:
        """Стрим закончился: хвост уходит в очередь, закрываем цикл."""
        with self._queue_cond:
            if self._stopped:
                return
            if not self._active:
                # цикл не начинался (например, TTS выключен) — нечего закрывать
                return
            if self._buffer.strip():
                self._enqueue(self._buffer)
                self._buffer = ""
            self._finished = True
            self._queue_cond.notify_all()

    def speak(self, text: str, on_finished=None) -> None:
        """Озвучить готовый текст (не-стриминговый путь, как раньше)."""
        self._begin(on_finished)
        with self._queue_cond:
            for phrase in self._split_text(text):
                self._enqueue(phrase)
            # весь текст уже в очереди — цикл можно закрывать
            self._finished = True
            self._queue_cond.notify_all()

    def stop(self) -> None:
        """Мгновенно замолчать: очередь очищается, воркер выходит."""
        with self._queue_cond:
            self._stopped = True
            self._queue.clear()
            self._queue_cond.notify_all()
        # провайдер глушит то, что уже играет (MCI stop / SAPI stop)
        try:
            self._tts.stop()
        except Exception:
            pass

    # ------------------------------------------------------------ внутренности

    def _begin(self, on_finished) -> None:
        """Начать цикл речи (один воркер, один on_finished)."""
        with self._queue_cond:
            if self._active:
                # предыдущий цикл ещё жив — прибьём его без on_finished
                self._stopped = True
                self._queue.clear()
                self._queue_cond.notify_all()
            self._queue = []
            self._buffer = ""
            self._first_pending = True
            self._active = True
            self._finished = False
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._first_speech_fired = False
        self._on_finished = on_finished
        self._stopped = False
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _enqueue(self, phrase: str) -> None:
        """Поставить фразу в очередь (под _queue_cond уже)."""
        clean = _sanitize_for_tts(phrase)
        if not clean:
            return
        # ограничиваем очередь, чтобы не синтезировать далеко вперёд:
        # если barge-in придёт позже, меньше выброшенной работы
        while len(self._queue) >= self._QUEUE_MAX:
            self._queue_cond.wait(timeout=0.5)
            if self._stopped:
                return
        self._queue.append(clean)
        self._first_pending = False
        self._queue_cond.notify_all()

    def _worker(self) -> None:
        """Съедает очередь фраз, озвучивая по одной. Один выход = один callback."""
        try:
            while True:
                with self._queue_cond:
                    while not self._queue and not self._finished \
                            and not self._stopped:
                        self._queue_cond.wait(timeout=0.5)
                    if self._stopped:
                        return
                    if not self._queue and self._finished:
                        return
                    phrase = self._queue.pop(0)
                # первая фраза — сигнал «голос пошёл»
                if not self._first_speech_fired:
                    self._first_speech_fired = True
                    if self._on_first_speech is not None:
                        try:
                            self._on_first_speech()
                        except Exception:
                            pass
                # озвучиваем фразу; done-событие провайдера не ждём —
                # следующую кладёт только после возврата speak() провайдера
                done = threading.Event()
                self._tts.speak(phrase, on_finished=done.set)
                done.wait(timeout=180.0)
                if self._stopped:
                    return
        finally:
            with self._queue_cond:
                self._active = False
            callback = self._on_finished
            if callback is not None and not self._stopped:
                try:
                    callback()
                except Exception:
                    pass

    @staticmethod
    def _split_text(text: str) -> list[str]:
        """Готовый текст на фразы теми же правилами (без ранних запятых)."""
        buffer = (text or "").strip()
        if not buffer:
            return []
        phrases: list[str] = []
        first = True
        while buffer:
            phrase, buffer = split_phrases(buffer, first_pending=first)
            if phrase is None:
                break
            phrases.append(phrase)
            first = False
        if buffer.strip():
            phrases.append(buffer)
        return [p for p in phrases if _sanitize_for_tts(p)]
