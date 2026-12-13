"""Центральный «менеджер напарника» — аналог CompanionManager.swift.

Конвейер как в оригинале: запись голоса -> Whisper -> скриншот + текст в LLM
(SSE-стриминг) -> бабл + перелёт указателя к [POINT:...] -> озвучка SAPI.
Вся тяжёлая работа в рабочих потоках, в GUI — только Qt-сигналы.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from .app_paths import app_dir
from .capture import build_user_content, capture_all_screens
from .config import AppConfig
from .llm_client import LlmServerError, LocalChatClient, build_messages
from .overlay import ClickyOverlay, VoiceState
from .draw_scene import build_scene, strip_ops
from .coords import DrawingSpace
from .pointing import (_label_keywords, parse_point_tag, parse_response,
                       parse_sketch_tags, resolve_point_to_screen,
                       resolve_sketch_to_physical, strip_incomplete_point_tag)
from .prompts import SYSTEM_PROMPT
from .speech.stt import PushToTalkRecorder, SttError, WhisperStt
from .speech.tts import LocalTts

DEFAULT_QUESTION = "расскажи, что сейчас у меня на экране, и чем можешь помочь"

_SCREEN_TAG = re.compile(r"\[SCREEN\s*:?\s*(\d+)\s*\]", re.IGNORECASE)


def _drawing_screen_number(text: str) -> int | None:
    """Номер экрана из [SCREEN:n] — на нём модель просит рисовать."""
    match = _SCREEN_TAG.search(text or "")
    return int(match.group(1)) if match else None


class ClickyApp(QObject):
    _stream_delta = Signal(str)          # накопленный текст ответа для бабла
    _stream_done = Signal(str, object)   # полный текст + список ScreenShot
    _stream_failed = Signal(str)         # человекочитаемая ошибка
    _transcript_ready = Signal(str)      # расшифрованный голосовой вопрос
    _voice_level = Signal(float)         # уровень микрофона для ореола
    speech_finished = Signal()           # TTS договорил (из потока озвучки)
    _job_event = Signal(str, object)     # события агента-задачи (из его потока)
    _drive_ui_event = Signal(str)        # drive вкл/выкл — из потока задачи в GUI
    _job_ask = Signal(str)               # ask_user из задачи -> окно ввода в GUI
    _morning_ready = Signal(list)        # утренние предложения (из потока LLM)

    def __init__(self, config: AppConfig, overlay: ClickyOverlay, tray=None):
        super().__init__()
        self.config = config
        self.overlay = overlay
        self.tray = tray
        self.client = LocalChatClient(config)
        self.history: list[dict] = []
        self._busy = False
        self._pending_question = ""
        self._last_screenshots: list = []
        self._cancel_speech = threading.Event()

        if config.speech.stt_provider == "gateway" and config.speech.gateway_url:
            from .speech.gateway import GatewayStt

            self.stt = GatewayStt(config.speech)
        elif config.speech.stt_provider == "whisper":
            self.stt = WhisperStt(config.speech)
        else:
            self.stt = None
        self.recorder = PushToTalkRecorder(level_callback=self._voice_level.emit) \
            if self.stt is not None else None
        if config.speech.tts_provider == "gateway" and config.speech.gateway_url:
            from .speech.gateway import GatewayTts

            self.tts = GatewayTts(config.speech)
        else:
            self.tts = LocalTts(config.speech)
        # Стриминговая озвучка (принцип personal-ai-assistant): фразы уходят
        # в TTS по мере генерации, не дожидаясь конца ответа. Любой провайдер
        # (SAPI/шлюз) получает короткие фразы, конвейер умеет мгновенный стоп.
        from .speech.stream_tts import StreamTts

        self.stream_tts = StreamTts(self.tts, on_first_speech=self._on_first_speech)
        self._spoken_offset = 0

        # Перебивание голоса (barge-in): пока Clicky говорит, слушаем микрофон и
        # замолкаем, если пользователь начал говорить.
        self._barge_in_on = bool(getattr(config.speech, "barge_in", True))
        self._barge_watcher = None
        # Последний рисунок: (примитивы, шаги, роли, текст) — для «Показать ещё раз».
        self._last_drawing = None
        # Клик по пилюле-вопросу на рисунке = задать этот вопрос (как в оригинале).
        self.overlay._on_ask_pill = self._ask_from_pill

        # M2: агент-задачи (JobRunner из разобранного оригинала, только локально)
        self.jobs = None
        # Режим drive (как в оригинале): агент ведёт мышью → esc = перехват
        from .drive import DriveMode

        self.drive_mode = DriveMode(
            on_enter=lambda: self._drive_ui_event.emit("enter"),
            on_exit=lambda reason="": self._drive_ui_event.emit("exit:" + str(reason)),
        )
        if config.agent.enabled:
            from .agent.harness import JobRunner

            self.jobs = JobRunner(config, self.client,
                                  on_event=self._emit_job_event,
                                  on_ask=self._ask_user_blocking,
                                  drive_mode=self.drive_mode)
        self._job_plan_block = ""
        self._job_answer = ""
        self._job_answer_event = threading.Event()

        self._stream_delta.connect(self._on_stream_delta)
        self._stream_done.connect(self._on_stream_done)
        self._stream_failed.connect(self._on_stream_failed)
        self._transcript_ready.connect(self._on_transcript_ready)
        self._voice_level.connect(self.overlay.set_voice_level)
        self.speech_finished.connect(self._on_speech_finished, Qt.ConnectionType.QueuedConnection)
        self._job_event.connect(self._on_job_event, Qt.ConnectionType.QueuedConnection)
        self._drive_ui_event.connect(self._on_drive_enter, Qt.ConnectionType.QueuedConnection)
        self._job_ask.connect(self._on_job_ask_dialog, Qt.ConnectionType.QueuedConnection)
        self._morning_ready.connect(self._apply_suggestions, Qt.ConnectionType.QueuedConnection)

        # M3: рутины и утренние предложения — тик раз в полминуты
        self.suggestions: list[str] = []
        self._state_file = app_dir() / "state.json"
        self._last_fired = self._load_last_fired()
        self._scheduler_timer = QTimer(self)
        self._scheduler_timer.setInterval(30_000)
        self._scheduler_timer.timeout.connect(self._check_schedule)
        self._scheduler_timer.start()

    # ------------------------------------------------------------- состояния

    @property
    def busy(self) -> bool:
        return self._busy

    def personality_block(self) -> str:
        """Личность Clicky (как карточки «a new Clicky» в оригинале)."""
        from .personalities import get as get_personality, prompt_block

        return prompt_block(get_personality(
            getattr(self.config.personality, "key", None)))

    def set_personality(self, key: str) -> None:
        """Выбор личности из меню трея (сохраняем в config.toml)."""
        from .personalities import PERSONALITIES

        if key not in PERSONALITIES:
            return
        self.config.personality.key = key
        try:
            config_path = app_dir() / "config.toml"
            text = config_path.read_text(encoding="utf-8")
            marker = "[personality]"
            if marker in text:
                import re as _re

                text = _re.sub(r"\[personality\][^\[]*",
                               f"[personality]\nkey = \"{key}\"\n\n", text)
            else:
                text = text.rstrip() + f"\n\n[personality]\nkey = \"{key}\"\n"
            config_path.write_text(text, encoding="utf-8")
        except OSError as error:
            print(f"[clicky] личность не сохранилась: {error}")

    # --------------------------------------------------------- голосовой ввод

    def voice_available(self) -> bool:
        return self.recorder is not None

    def start_voice(self) -> bool:
        """Нажали push-to-talk: начинаем запись. False, если микрофон недоступен."""
        if self._busy or self.recorder is None:
            return False
        self._cancel_speech.clear()
        self._stop_barge_watch()
        self.stream_tts.stop()
        self.tts.stop()
        try:
            self.recorder.start()
        except SttError as error:
            self._report_failure(str(error))
            return False
        self._busy = True
        self.overlay.show_buddy_at_cursor()
        self.overlay.set_state(VoiceState.LISTENING)
        self.overlay.update_response_text("слушаю…")
        return True

    def finish_voice(self) -> None:
        """Отпустили push-to-talk: WAV -> Whisper -> вопрос."""
        if self.recorder is None or not self.recorder.is_recording:
            return
        wav_bytes = self.recorder.stop_and_get_wav()
        self.overlay.set_state(VoiceState.THINKING)
        self.overlay.update_response_text("распознаю речь…")
        threading.Thread(target=self._run_transcription, args=(wav_bytes,), daemon=True).start()

    def cancel_voice(self) -> None:
        """Короткое касание хоткея или сторонний хоткей — сбрасываем запись."""
        self._cancel_speech.set()
        if self.recorder is not None and self.recorder.is_recording:
            self.recorder.stop_and_get_wav()
        if self._busy and self.overlay.state == VoiceState.LISTENING:
            self._busy = False
            self.overlay.set_state(VoiceState.IDLE)

    def _run_transcription(self, wav_bytes: bytes) -> None:
        if self._cancel_speech.is_set():
            self._cancel_speech.clear()
            self._stream_failed.emit("")  # тихий откат, см. _on_stream_failed
            return
        try:
            transcript = self.stt.transcribe_wav(wav_bytes)
        except SttError as error:
            self._stream_failed.emit(str(error))
            return
        if not transcript:
            self._stream_failed.emit("не расслышал — попробуй ещё раз")
            return
        self._transcript_ready.emit(transcript)

    @Slot(str)
    def _on_transcript_ready(self, transcript: str) -> None:
        # Запись уже остановлена, _busy снимаем на время ordinary-пайплайна.
        self._busy = False
        self.trigger_ask(transcript)

    # ------------------------------------------------------------ текстовый

    def trigger_ask(self, question_text: str | None = None) -> None:
        if self._busy:
            return
        question = (question_text or DEFAULT_QUESTION).strip() or DEFAULT_QUESTION
        # «Кликни/нажми/открой» — это drive-режим агента с инструментами
        # (как в оригинале): у чата инструментов нет, и на такую просьбу он
        # начинает объяснять словами. Уводим вопрос в задачу агенту.
        if self._wants_action(question) and self.start_job(question):
            return
        self._busy = True
        self._cancel_speech.clear()
        self._stop_barge_watch()
        self.stream_tts.stop()
        self.tts.stop()
        # Новый вопрос: стриминговая озвучка начинается с чистого буфера.
        self._spoken_offset = 0
        self._pending_question = question

        self.overlay.show_buddy_at_cursor()
        self.overlay.set_state(VoiceState.THINKING)
        self.overlay.clear_point_indicator()
        self.overlay.clear_sketches()
        self.overlay.update_response_text("думаю…")
        self._earcon("question")
        threading.Thread(target=self._run_question, args=(self._pending_question,),
                         daemon=True).start()

    def _earcon(self, kind: str) -> None:
        """Короткий голос персонажа из набора оригинала (спросил, готов, зовёт)."""
        if not getattr(self.config.ui, "earcons", True):
            return
        try:
            self.overlay.sounds.earcon(kind)
        except Exception:
            pass

    def _run_question(self, question_text: str) -> None:
        try:
            model = self.client.resolve_model()
        except LlmServerError as error:
            self._stream_failed.emit(str(error))
            return

        screenshots = []
        if self.config.vision.enabled:
            try:
                screenshots = capture_all_screens(self.config.vision.max_image_width,
                                                  self.config.vision.jpeg_quality)
            except Exception as capture_error:  # нет дисплея/прав — работаем без экрана
                print(f"[clicky] скриншот недоступен: {capture_error}")

        self._last_screenshots = screenshots
        from .context import desktop_context
        context_block = desktop_context()
        context_prefix = (context_block + "\n\n") if context_block else ""
        if screenshots:
            user_content = build_user_content(context_prefix + question_text, screenshots)
        else:
            user_content = (context_prefix + question_text
                            + "\n(экран сейчас недоступен, отвечай по тексту вопроса)")

        messages = build_messages(SYSTEM_PROMPT + self.personality_block(),
                                  self._history_window(), user_content)

        accumulated: list[str] = []
        # Стриминговая озвучка (как в personal-ai-assistant): цикл речи
        # открываем ДО стрима, фразы уходят в TTS по мере генерации.
        if self.tts.enabled:
            self.stream_tts.begin_stream(on_finished=self.speech_finished.emit)
        try:
            for delta in self.client.stream_chat(messages, model):
                if self._cancel_speech.is_set():
                    self.stream_tts.stop()
                    return
                accumulated.append(delta)
                raw = "".join(accumulated)
                # Во время стриминга показываем текст без тегов: иначе в «чёлке»
                # мелькают сырые [POINT:...]/[SKETCH:...] до конца ответа.
                visible = parse_response(raw).spoken_text
                if visible:
                    self._stream_delta.emit(visible)
                # Говорим не дожидаясь конца генерации: фразы уходят в
                # озвучку по мере появления (принцип personal-ai-assistant).
                self.stream_tts.speak_stream(self._speech_delta(raw))
            answer = "".join(accumulated)
            answer = self._repair_sketches(answer, question_text, messages, model)
            self._stream_done.emit(answer, screenshots)
        except LlmServerError as error:
            self.stream_tts.stop()
            self._stream_failed.emit(str(error))
        except Exception as unexpected_error:
            self.stream_tts.stop()
            self._stream_failed.emit(f"неожиданная ошибка: {unexpected_error}")

    def _speech_delta(self, raw_text: str) -> str:
        """Прирост чистого текста с прошлого раза — только он идёт в TTS.

        Работаем по СЫРОМУ тексту стрима (не по parse_response: он делает
        .strip() и съедает пробелы на границах, «смотри вот» склеивалось
        бы в «смотривот»). Отправляем только «безопасный префикс»: до
        первого незакрытого ```js-блока (иначе Clicky читал бы вслух
        «const f = figure...») и до незакрытого [POINT…/[SKETCH…-хвоста.
        """
        safe = raw_text
        # незакрытый ```js-блок: всё после бэктиков не озвучиваем
        if "```" in safe:
            opens = len(re.findall(r"```", safe))
            if opens % 2 == 1:
                safe = safe[:safe.find("```")]
        # незакрытый [POINT…/[SKETCH…-хвост ждёт своей скобки. rstrip у
        # strip_incomplete_point_tag съел бы пробел на границе дельт (слова
        # склеились бы в «смотривот») — режем только сам незакрытый хвост.
        from .pointing import INCOMPLETE_POINT_PATTERN

        if INCOMPLETE_POINT_PATTERN.search(safe):
            safe = INCOMPLETE_POINT_PATTERN.sub("", safe)
        if len(safe) <= self._spoken_offset:
            return ""
        delta = safe[self._spoken_offset:]
        self._spoken_offset = len(safe)
        # закрытые теги внутри дельты вырезаем. .strip() НЕ делаем (и у
        # strip_program он есть!): пробел на границе дельт склеивает слова
        # («смотри вот» → «смотривот»). Замены тега на « » достаточно:
        # JS-блока в безопасном префиксе не бывает — он бы отрезал до ```.
        from .draw_scene import TAG_RE

        return re.sub(r"\s{2,}", " ", TAG_RE.sub(" ", delta))

    # ------------------------------------------------- дорисовка схем (надёжность)

    WANTS_DRAWING = ("нарису", "схем", "стрелк", "покажи где", "обведи", "diagram",
                    "draw", "набросай", "изобрази", "круговорот", "цикл",
                    "как устроен", "как устроена", "как устроено", "как работает",
                    "как работает", "лягушк", "поршень", "циклом")

    # Просьба «сделай на экране» — работа агента с инструментами (клик/ввод/
    # UIA), как drive-режим оригинала: у чата инструментов нет, поэтому такой
    # вопрос уходит задачей агенту, а не в болтовню с советами.
    WANTS_ACTION = ("кликни", "клик ", " клик", "нажми", "нажать на", "щёлкни",
                    "щелкни", "тыкни", "кликай", "открой ", "закрой ",
                    "поставь галочку", "убери галочку", "заполни", "впиши",
                    "впечатай", "введи текст", "набери текст", "напечатай в",
                    "выбери в меню", "сделай за меня", "сделай это", "press ",
                    "click ", "tap ")

    def _wants_action(self, question: str) -> bool:
        text = (question or "").lower()
        return any(token in text for token in self.WANTS_ACTION)

    def _wants_drawing(self, question: str) -> bool:
        text = (question or "").lower()
        return any(token in text for token in self.WANTS_DRAWING)

    def _repair_sketches(self, answer: str, question: str, messages: list[dict],
                         model: str) -> str:
        """Гарантировать программу рисовалки, если пользователь её прямо просил.

        Как в оригинале: модель пишет JS-программу в ```js-блоке (figure(),
        paper(), label()...). Если рисунок просили, а блока нет — один
        короткий вызов, который просит только программу, и она дописывается
        к готовому ответу. Работает в фоновом потоке: GUI не замирает.
        """
        if self._cancel_speech.is_set():
            return answer
        if not self._wants_drawing(question):
            return answer
        from .draw_js import extract_program

        if extract_program(answer):
            return answer
        parsed = parse_response(answer)
        try:
            nudge = (
                "напиши javascript-программу рисовалки к своему последнему ответу "
                "(пользователь просил нарисовать). выведи ТОЛЬКО код в блоке "
                "```js ... ```, без пояснений. API: figure(x, y, w, h) создаёт сцену "
                "3D и возвращает f; части f.cyl({r, h, at, mat}), f.cone({...}), "
                "f.box({...}), f.sphere({...}), f.blob({balls: [[x,y,z,r]], "
                "sticks: [[x,y,z,x,y,z,r]]}) для живого/органического, "
                "f.torus, f.tube, f.arrow([[x,y,z],[x,y,z]]); "
                "f.label([x, y, z], 'имя части', {side: 'left'|'right'}) — подпись "
                "со стрелкой к части (обязательно для каждой важной части); "
                "paper(x, y, w, h, {title}), sticky(x, y, 'текст', 'mint'), "
                "label(x, y, 'имя'), num(x, y, 1), arrow([[x1, y1], [x2, y2]]), "
                "bars(x, y, w, h, [[числа]], {title, labels}), say('слова'); "
                "askNext([['текст', 'вопрос'], ...]) — до трёх пилюль-кнопок "
                "продолжения диалога под рисунком. "
                "координаты — пиксели экрана, (0,0) — левый верхний угол.")
            repair_messages = [
                *messages,
                {"role": "assistant", "content": parsed.spoken_text or answer},
                {"role": "user", "content": nudge},
            ]
            reply = self.client.complete(repair_messages, model,
                                         temperature=0.2, max_tokens=700)
            program = extract_program(reply.get("content") or "")
            if program:
                if parsed.point.pixel_x is not None:
                    head = (f"[POINT:{parsed.point.pixel_x},{parsed.point.pixel_y}"
                            f":{parsed.point.label}]")
                    return (f"{parsed.spoken_text}\n```js\n{program}\n```\n{head}")
                return f"{parsed.spoken_text}\n```js\n{program}\n```"
        except Exception as error:
            print(f"[clicky] дорисовка программы не удалась: {error}")
        return answer

    def _history_window(self) -> list[dict]:
        limit = self.config.history.max_messages
        return self.history[-limit:] if limit > 0 else []

    @staticmethod
    def _screen_size(screenshots, screen_number: int | None = None) -> tuple[float, float]:
        """Пространство координат рисунка = размер снимка нужного экрана.

        Не «первого попавшегося»: если модель рисует на втором мониторе, то и
        координаты она берёт из ЕГО снимка — размеры у мониторов разные.
        """
        if screenshots:
            shot = None
            if screen_number is not None:
                for candidate in screenshots:
                    if getattr(candidate, "index", None) == screen_number:
                        shot = candidate
                        break
            if shot is None:
                shot = screenshots[0]
            width = float(getattr(shot, "capture_width", 0) or 0)
            height = float(getattr(shot, "capture_height", 0) or 0)
            if width > 0 and height > 0:
                return width, height
        return 1920.0, 1080.0

    @staticmethod
    def _sketch_step_for(text: str, count: int) -> float:
        """Шаг рисования фигур, чтобы рисунок шёл в такт рассказу.

        Русская речь примерно 15 знаков в секунду. Фигуры распределяем по основной
        части рассказа (глаз успевает за словами), с разумными пределами: слишком
        быстро — мельтешит, слишком медленно — зритель ждёт готовую схему.
        """
        if count <= 0:
            return 0.26
        speech_seconds = max(1.0, len(text or "") / 15.0)
        window = max(0.8, min(9.0, speech_seconds * 0.85))
        return max(0.18, min(1.4, window / count))

    # ------------------------------------------------------- рисунок на экране

    def show_drawing(self, full_text: str, screenshots, parsed_all,
                     answer_text: str) -> None:
        """Разобрать ответ как программу рисования и показать на экране.

        Отдельный метод, чтобы этот путь можно было проверить напрямую
        (тест ``live_drawing_placement.py``), а не только через сеть и озвучку.

        Главное здесь — пересчёт координат. Модель видит СЖАТЫЙ снимок (экран
        1920 px приходит к ней как 1568 px), поэтому её «1552,858» — это не
        пиксели оверлея. Пересчёт делает ``coords.DrawingSpace``:
        снимок → физические → логические (с учётом DPI и второго монитора).
        Без него рамка уезжала от объекта на 348 px.
        """
        # Номер экрана нужен ДО сборки сцены: размеры мониторов разные, и
        # координаты модели заданы в пространстве снимка именно того экрана.
        wanted_screen = _drawing_screen_number(full_text) \
            or getattr(parsed_all.point, "screen_number", None)
        from .draw_js import extract_program

        has_js = bool(extract_program(full_text))
        program = build_scene(
            full_text, self._screen_size(screenshots, wanted_screen))
        if program.pieces:
            space = DrawingSpace.for_screenshots(
                screenshots, program.screen_number or wanted_screen)
            if not has_js:
                # Модель иногда отвечает координатами ИСХОДНОГО экрана, а не
                # сжатого снимка — подстраиваемся, но только если так сделана
                # БОЛЬШАЯ часть рисунка. JS-программы рисуют в пикселях
                # снимка всегда — им нужен только масштаб.
                space = space.adapt_to(program.all_prims())
            prims = space.map_prims(program.all_prims())
            step = self._sketch_step_for(answer_text, max(1, program.beats))
            roles = {p.pid: p.role for p in program.pieces}
            self.overlay.set_drawing(
                prims, beats=program.beats, step_seconds=step,
                piece_roles=roles)
            # запоминаем уже пересчитанный рисунок: «Показать ещё раз» и запись
            # видео не должны пересчитывать его второй раз
            self._last_drawing = (prims, program.beats, roles, answer_text)
            self._sync_drawing_menu()
            return
        if parsed_all.shapes:
            physical_sketches = resolve_sketch_to_physical(
                parsed_all.shapes, screenshots,
                getattr(parsed_all.point, "screen_number", None))
            # Рисунок идёт в такт рассказу: шаг фигур считаем от длины текста
            # (русская речь ~15 знаков/с), чтобы схемы появлялись по очереди,
            # пока Clicky проговаривает объяснение.
            step = self._sketch_step_for(answer_text, len(physical_sketches))
            self.overlay.set_sketches(self._sketches_logical(physical_sketches),
                                      step_seconds=step)

    # ------------------------------------------------------------- слоты GUI

    @Slot(str)
    def _on_stream_delta(self, visible_text: str) -> None:
        self.overlay.update_response_text(visible_text)

    @Slot(str, object)
    def _on_stream_done(self, full_text: str, screenshots) -> None:
        # Один проход по всему ответу: точка и фигуры ищутся в ЛЮБОМ месте
        # (модель ставит [POINT:...] перед схемами, а не строго в конце).
        parsed_all = parse_response(full_text)
        # Текст для чтения и озвучки: без тегов указателя и без команд рисования.
        answer_text = strip_ops(parsed_all.spoken_text) or strip_ops(full_text).strip()

        self.history.append({"role": "user", "content": self._pending_question})
        self.history.append({"role": "assistant", "content": answer_text})

        self.overlay.update_response_text(answer_text)

        if screenshots:
            self.show_drawing(full_text, screenshots, parsed_all, answer_text)
            target_screen, physical_point = resolve_point_to_screen(
                parsed_all.point, screenshots)
            if physical_point is None and not parsed_all.had_point_tag \
                    and not parsed_all.shapes:
                # Модель не дала тега вовсе — пробуем сами: если в ответе назван
                # реальный элемент переднего окна, подсветим его (без выдумок:
                # только точное совпадение имени из UIA).
                physical_point = self._guess_point_from_text(answer_text)
            if physical_point is not None:
                # локальный уточнитель: слабая модель врёт в координатах, поэтому
                # «прищёлкиваем» точку к реальному элементу с подходящим именем
                if parsed_all.had_point_tag:
                    physical_point = self._snap_point_to_element(
                        physical_point, parsed_all.point.label)
                logical_point = ClickyOverlay.physical_to_logical_global(*physical_point)
                if logical_point is not None:
                    frame_logical = self._element_frame_logical(*physical_point)
                    self.overlay.fly_cursor_to(logical_point, parsed_all.point.label,
                                               frame_logical=frame_logical)

        self._busy = False
        # Хвост стрима — в озвучку (фразы уже шли по мере генерации).
        self._speak_tail(answer_text)

    def _guess_point_from_text(self, answer_text: str) -> tuple[float, float] | None:
        """Найти в ответе название реального элемента экрана и вернуть его центр.

        Срабатывает, только когда модель не дала ни POINT, ни схем. Берём слова
        ответа (и фразы в кавычках), ищем ТОЧНОЕ совпадение с именем элемента в
        переднем окне через UIA. Ничего не нашли — честно возвращаем None и не
        рисуем стрелку в случайное место.
        """
        try:
            from . import desktop_actions as da

            candidates: list[str] = []
            for quoted in re.findall(r"[«\"']([^«»\"']{3,40})[»\"']", answer_text):
                candidates.append(quoted.strip().lower())
            for word in _label_keywords(answer_text)[:12]:
                candidates.append(word)
            seen: set[str] = set()
            for candidate in candidates:
                if candidate in seen or len(candidate) < 4:
                    continue
                seen.add(candidate)
                for element in da.find_element(candidate, limit=3):
                    name = (element.get("name") or "").strip().lower()
                    # только осмысленное совпадение: имя элемента содержит запрос
                    if name and candidate in name:
                        return float(element["x"]), float(element["y"])
        except Exception:
            pass
        return None

    def _snap_point_to_element(self, physical_point: tuple[float, float],
                               label: str) -> tuple[float, float]:
        """Уточнить координаты точки по имени элемента (UIA).

        Локальные модели часто «угадывают» координаты (например, шлют 81,81 для
        меню Пуск, которое в Win11 внизу). Если в переднем окне (или на панели
        задач) есть элемент, чьё имя похоже на метку модели, ставим точку в его
        центр — подсветка попадает по адресу даже при слабой модели.

        Прищёлкиваем только к БЛИЖАЙШЕМУ подходящему элементу и только в
        разумном радиусе: у крупного окна одноимённых элементов много (кнопка
        «создать» в панели и в меню), и без ограничения дистанции указатель
        «прыгал» через всё окно к первому попавшемуся.
        """
        x0, y0 = float(physical_point[0]), float(physical_point[1])
        try:
            words = _label_keywords(label)
            if not words:
                return physical_point
            from . import desktop_actions as da

            best = None
            best_score = 0
            best_distance = None
            for word in words[:4]:
                for element in da.find_element(word, limit=8):
                    name = (element.get("name") or "").lower()
                    score = sum(1 for w in words if w in name)
                    distance = math.hypot(float(element["x"]) - x0,
                                          float(element["y"]) - y0)
                    # ближе — лучше при том же счёте слов; выше счёт — лучше
                    # любой более близкий
                    if (score > best_score
                            or (score == best_score and best_score > 0
                                and (best_distance is None
                                     or distance < best_distance))):
                        best_score = score
                        best = element
                        best_distance = distance
            # «Прищёлкивание» — не телепорт: точка модели близка к правде,
            # правим только если элемент реально рядом (меньше ~5 см экрана).
            if best is not None and best_score > 0 and best_distance is not None \
                    and best_distance <= 160.0:
                return float(best["x"]), float(best["y"])
        except Exception:
            pass
        return physical_point

    @staticmethod
    def _sketches_logical(physical_shapes: list[dict]) -> list[dict]:
        """Физические фигуры виртуального стола → глобальные логические для оверлея."""
        out: list[dict] = []
        for shape in physical_shapes:
            kind = shape["kind"]
            try:
                tl = ClickyOverlay.physical_to_logical_global(shape["x"], shape["y"])
                if tl is None:
                    continue
                new = {"kind": kind}
                if kind in ("box", "highlight"):
                    br = ClickyOverlay.physical_to_logical_global(
                        shape["x"] + shape["w"], shape["y"] + shape["h"])
                    if br is None:
                        continue
                    new.update(x=tl.x(), y=tl.y(),
                               w=max(6.0, br.x() - tl.x()), h=max(6.0, br.y() - tl.y()))
                elif kind == "circle":
                    edge = ClickyOverlay.physical_to_logical_global(
                        shape["x"] + shape["r"], shape["y"])
                    radius = max(6.0, edge.x() - tl.x()) if edge else 20.0
                    new.update(x=tl.x(), y=tl.y(), r=radius)
                elif kind in ("line", "arrow"):
                    p2 = ClickyOverlay.physical_to_logical_global(shape["x2"], shape["y2"])
                    if p2 is None:
                        continue
                    new.update(x=tl.x(), y=tl.y(), x2=p2.x(), y2=p2.y())
                elif kind == "text":
                    new.update(x=tl.x(), y=tl.y(), text=shape.get("text", ""))
                else:
                    continue
                out.append(new)
            except Exception:
                continue
        return out

    @staticmethod
    def _element_frame_logical(physical_x: float, physical_y: float):
        """Точная рамка UIA-элемента под физической точкой → логический QRectF или None."""
        try:
            from .uia import element_frame_at
            from PySide6.QtCore import QRectF

            frame = element_frame_at(physical_x, physical_y)
            if not frame:
                return None
            left, top, right, bottom = frame
            # Рамка почти во весь экран — это предок-контейнер (панель окна,
            # корень дерева UIA), а не элемент: рисуем её вместо кольца нельзя,
            # получится «обведён весь экран» вместо кнопки. Отдаём None —
            # оверлей покажет аккуратное кольцо в точке.
            if (right - left) > 1900 or (bottom - top) > 1050:
                return None
            tl = ClickyOverlay.physical_to_logical_global(left, top)
            # правый/нижний край — на 0.5 пикселя внутрь: hit-тест экрана исключает
            # ровно origin+width, иначе рамки у края экрана (панель задач и т.п.) терялись
            br = ClickyOverlay.physical_to_logical_global(right - 0.5, bottom - 0.5)
            if tl is None or br is None:
                return None
            rect = QRectF(tl.x(), tl.y(), br.x() - tl.x(), br.y() - tl.y())
            if rect.width() < 10 or rect.height() < 8:
                return None
            return rect
        except Exception:
            return None

    def _speak(self, answer_text: str) -> None:
        """Полная озвучка готового текста (не-стриминговый путь)."""
        if not self.tts.enabled or not answer_text:
            self.overlay.set_state(VoiceState.IDLE)
            return
        self.overlay.set_state(VoiceState.TALKING)
        # always-on микрофон глохнет на время речи (защита от самослышания)
        tts_hook = getattr(self, "on_tts_started", None)
        if tts_hook is not None:
            try:
                tts_hook(max(3.0, len(answer_text) / 14.0))
            except Exception:
                pass
        self.stream_tts.speak(answer_text,
                              on_finished=self.speech_finished.emit)
        self._start_barge_watch()

    def _speak_tail(self, answer_text: str) -> None:
        """Завершить стриминговую озвучку: хвост уходит в конвейер фраз.

        Фразы уже звучали по мере генерации (stream_tts.speak_stream в
        _run_question); здесь закрываем цикл — speech_finished придёт один
        раз, когда всё договорено. Если TTS выключен/тишина — IDLE сразу.
        """
        if not self.tts.enabled or not answer_text:
            self.overlay.set_state(VoiceState.IDLE)
            return
        # always-on микрофон глохнет на время речи (защита от самослышания)
        tts_hook = getattr(self, "on_tts_started", None)
        if tts_hook is not None:
            try:
                tts_hook(max(3.0, len(answer_text) / 14.0))
            except Exception:
                pass
        # хвост буфера — в очередь и закрыть цикл (воркер сам позовёт
        # speech_finished, когда проиграет всё)
        self.stream_tts.finish()
        self._start_barge_watch()

    @Slot()
    def _on_speech_finished(self) -> None:
        self._stop_barge_watch()
        self.overlay.set_state(VoiceState.IDLE)

    # ------------------------------------------- перебивание голоса (barge-in)

    # --------------------------------------------- рисунок: убрать/повтор/видео

    def dismiss_drawing(self) -> None:
        """Убрать рисунок с экрана (пункт трея / Esc) — со звуком «страница».

        Последний рисунок запоминаем: «Показать ещё раз» проиграет его заново.
        """
        self.overlay.dismiss_drawing()
        self._sync_drawing_menu()

    def _ask_from_pill(self, text: str) -> None:
        """Щелчок по пилюле-вопросу на рисунке: убираем рисунок и спрашиваем.

        Так работает интерактив оригинала: после ответа на экране появляются
        готовые вопросы, и следующий вопрос задаётся нажатием, без набора.
        """
        question = (text or "").strip()
        if not question:
            return
        self.overlay.dismiss_drawing()
        self._sync_drawing_menu()
        self.trigger_ask(question)

    def replay_drawing(self) -> None:
        """Показать последний рисунок ещё раз, с начала — как «Показать ещё раз». """
        program = getattr(self, "_last_drawing", None)
        if program is None:
            return
        prims, beats, roles, text = program
        step = self._sketch_step_for(text, max(1, beats))
        self.overlay.set_drawing(prims, beats=beats, step_seconds=step,
                                 piece_roles=roles)
        self._sync_drawing_menu()

    def save_drawing_video(self, tray=None) -> None:
        """Сохранить рисунок как видео в «Загрузки» (пункт трея)."""
        from pathlib import Path as _Path

        from .draw_video import record_drawing

        if not self.overlay._drawing:
            if tray is not None:
                tray.notify("Clicky", "рисунка на экране нет — сначала попросите нарисовать")
            return
        downloads = _Path.home() / "Downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        name = time.strftime("clicky-рисунок-%Y%m%d-%H%M%S.mp4")
        result = record_drawing(self.overlay, downloads / name)
        print(f"[clicky] запись рисунка: {result}")
        if tray is not None:
            if result.get("ok") and result.get("encoder", "").startswith("ffmpeg"):
                tray.notify("Clicky", f"рисунок сохранён: Загрузки\\{name}")
            elif result.get("ok"):
                tray.notify("Clicky", f"ffmpeg не найден — кадры в {result.get('path')}")
            else:
                tray.notify("Clicky", f"не записалось: {result.get('reason', 'причина неизвестна')}")

    def _sync_drawing_menu(self) -> None:
        tray = getattr(self, "tray", None)
        if tray is not None and hasattr(tray, "set_drawing_available"):
            tray.set_drawing_available(bool(self.overlay._drawing))

    def set_barge_in(self, enabled: bool) -> None:
        """Включить/выключить перебивание голоса (чекбокс в трее)."""
        self._barge_in_on = bool(enabled)
        if not self._barge_in_on:
            self._stop_barge_watch()

    @property
    def barge_in_enabled(self) -> bool:
        return self._barge_in_on

    def _start_barge_watch(self) -> None:
        """На время речи Clicky слушаем микрофон; если пользователь заговорит — замолчим.

        Молчим, только если включено и есть микрофон (тот же recorder). Если поток
        ввода не открылся — просто продолжаем говорить без перебивания.
        """
        self._stop_barge_watch()
        if not self._barge_in_on or self.recorder is None:
            return
        from .speech.barge_in import BargeInDetector, BargeInWatcher

        speech = self.config.speech
        detector = BargeInDetector(
            level=float(getattr(speech, "barge_in_level", 0.035)),
            on_ms=float(getattr(speech, "barge_in_on_ms", 220)),
            quiet_level=float(getattr(speech, "barge_in_quiet_level", 0.02)),
            quiet_ms=float(getattr(speech, "barge_in_quiet_ms", 180)),
            lead_in_ms=float(getattr(speech, "barge_in_lead_in_ms", 350)),
            strong_level=float(getattr(speech, "barge_in_strong_level", 0.09)),
        )
        watcher = BargeInWatcher(detector, on_triggered=self._on_barge_in)
        if watcher.start():
            self._barge_watcher = watcher

    def _stop_barge_watch(self) -> None:
        watcher = self._barge_watcher
        self._barge_watcher = None
        if watcher is not None:
            watcher.stop()

    def _on_barge_in(self) -> None:
        """Из аудио-потока слушателя: пользователь начал говорить — Clicky замолкает.

        Стопаем ВЕСЬ конвейер фраз (не только текущий звук провайдера): без
        этого фраза «договаривалась до конца», а очередь продолжала играть.
        Оверлей не трогаем: после стопа конвейер сам вызовет speech_finished
        → IDLE.
        """
        self.stream_tts.stop()
        self._stop_barge_watch()

    def _on_first_speech(self) -> None:
        """Первая фраза стрима ушла в провайдер: переводим нотч в TALKING.

        Вызывается из воркера конвейера один раз за ответ — до того, как
        _on_stream_done поставит состояние повторно (там же TALKING для
        не-стримингового пути).
        """
        if self.overlay.state == VoiceState.THINKING:
            self.overlay.set_state(VoiceState.TALKING)

    @Slot(str)
    def _on_stream_failed(self, message: str) -> None:
        self._busy = False
        # стриминговая озвучка больше ничего не скажет — глушим конвейер
        self.stream_tts.stop()
        if not message:  # тихая отмена
            self.overlay.set_state(VoiceState.IDLE)
            return
        self.overlay.set_state(VoiceState.ERROR)
        self.overlay.update_response_text(f"не получилось: {message}")
        if self.tray is not None:
            self.tray.notify("Clicky", message)
        # Не зависаем в ERROR: вернём IDLE, когда бабл сам скроется.

    def _report_failure(self, message: str) -> None:
        self._busy = False
        self.overlay.set_state(VoiceState.ERROR)
        self.overlay.update_response_text(f"не получилось: {message}")

    # -------------------------------------------------------- задачи (M2)

    def start_job(self, prompt: str) -> bool:
        """Взять текстовую задачу фоновому агенту. True, если задачу взяли."""
        if self.jobs is None or not prompt.strip():
            return False
        job = self.jobs.start(prompt)
        if job is None:
            message = "агент сейчас занят другой задачей"
            if self.tray is not None:
                self.tray.notify("Clicky", message)
            self.overlay.update_response_text(message)
            return False
        self._job_plan_block = "задача принята"
        self.overlay.show_buddy_at_cursor()
        self.overlay.set_state(VoiceState.THINKING)
        self.overlay.update_response_text(f"задача: {prompt[:120]}\n…")
        return True

    def _emit_job_event(self, kind: str, payload) -> None:
        # вызывается из потока задачи — только сигнал в GUI
        self._job_event.emit(str(kind), payload)

    def _on_drive_enter(self, event: str = "enter") -> None:
        """Drive вкл/выкл — индикация в нотче (как в оригинале).

        Всегда приходит через _drive_ui_event (QueuedConnection) из любого
        потока: прямой GUI-вызов из фонового потока намертво вешал задачу
        (drive.enter стоял в Qt-вызове, держа лок).
        """
        if str(event).startswith("exit"):
            reason = str(event)[5:]
            if reason.startswith("esc"):
                self.overlay.update_response_text("управление снова твоё")
            return
        self.overlay.show_buddy_at_cursor()
        self.overlay.set_state(VoiceState.THINKING)
        self.overlay.update_response_text("веду… esc — перехватишь управление")

    def _on_drive_exit(self, reason: str = "") -> None:
        """Drive выключен (esc / задача кончилась) — вернуть обычную индикацию."""
        if reason.startswith("esc"):
            self.overlay.update_response_text("управление снова твоё")

    def _ask_user_blocking(self, question: str) -> str:
        """ask_user из задачи: окно ввода показываем в GUI-потоке, ждём ответ."""
        self._job_answer_event.clear()
        self._job_answer = ""
        self._job_ask.emit(question)
        self._job_answer_event.wait(timeout=900)
        return self._job_answer

    @Slot(str)
    def _on_job_ask_dialog(self, question: str) -> None:
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(None, "Clicky — вопрос из задачи", question)
        self._job_answer = text if ok else ""
        self._job_answer_event.set()

    def _job_display(self, status_line: str) -> str:
        plan = self._job_plan_block
        return f"{plan}\n▶ {status_line}" if plan else status_line

    @Slot(str, object)
    def _on_job_event(self, kind: str, payload) -> None:
        if kind == "started":
            self.overlay.show_buddy_at_cursor()
            self.overlay.set_state(VoiceState.THINKING)
            if hasattr(self.overlay, "set_plan"):
                self.overlay.set_plan([])
            self._job_plan_block = f"задача: {str(payload)[:120]}"
            self.overlay.update_response_text(self._job_display("стартую…"))
            self._earcon("agent_launch")
        elif kind == "plan":
            steps = payload or []
            if hasattr(self.overlay, "set_plan"):
                # нотч рисует план чек-боксом — текстом не дублируем
                self.overlay.set_plan(steps)
                self._job_plan_block = ""
            else:
                self._job_plan_block = "план:\n" + "\n".join(f"· {step}" for step in steps)
            self.overlay.update_response_text(self._job_display("работаю по плану"))
        elif kind == "step":
            if hasattr(self.overlay, "set_plan_progress"):
                try:
                    number = int(payload)
                except (TypeError, ValueError):
                    number = 0
                if number > 0:
                    self.overlay.set_plan_progress(number - 1, 1)
        elif kind == "tool":
            self.overlay.set_state(VoiceState.THINKING)
            self.overlay.update_response_text(self._job_display(f"делаю: {payload}"))
        elif kind == "finished":
            self._job_plan_block = ""
            if self.drive_mode.active:
                self.drive_mode.exit(reason="задача завершена")
            if hasattr(self.overlay, "set_plan"):
                self.overlay.set_plan([])
            self.overlay.set_state(VoiceState.IDLE)
            text = str(payload)
            self.overlay.update_response_text(text)
            if self.tray is not None:
                self.tray.notify("задача сделана", text.split("\n")[0][:120])
            self._earcon("agent_done")
            if len(text) <= 400:
                self._speak(text)
        elif kind == "failed":
            self._job_plan_block = ""
            if self.drive_mode.active:
                self.drive_mode.exit(reason="задача не удалась")
            if hasattr(self.overlay, "set_plan"):
                self.overlay.set_plan([])
            self.overlay.set_state(VoiceState.ERROR)
            self.overlay.update_response_text(f"задача не вышла: {payload}")
            self._earcon("text_close")
            if self.tray is not None:
                self.tray.notify("задача", f"ошибка: {str(payload)[:160]}")

    # ------------------------------------------------- рутины и утро (M3)

    def _load_last_fired(self) -> dict:
        try:
            return json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_last_fired(self) -> None:
        try:
            self._state_file.write_text(
                json.dumps(self._last_fired, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    @Slot()
    def _check_schedule(self) -> None:
        from .agent.routines import Routine, is_due, mark_fired, parse_routines

        now = datetime.now()
        routines = parse_routines(self.config.routines)
        morning = self.config.morning
        if self.jobs is not None and morning.enabled:
            routines.append(Routine(name="__morning__", time=morning.time,
                                    days=morning.days, prompt=morning.prompt))
        for routine in routines:
            if not is_due(routine, now, self._last_fired):
                continue
            mark_fired(self._last_fired, routine.name, now)
            self._save_last_fired()
            if routine.name == "__morning__":
                self._run_morning()
            elif self.jobs is not None:
                if self.tray is not None:
                    self.tray.notify("рутина", f"запускаю: {routine.name}")
                self.jobs.start(routine.prompt)

    def _run_morning(self) -> None:
        threading.Thread(target=self._morning_worker, daemon=True).start()

    def _morning_worker(self) -> None:
        try:
            if self.jobs is not None:
                model = self.jobs._resolve_model()
            else:
                model = self.config.agent.model or self.client.resolve_model()
            message = self.client.complete(
                [
                    {"role": "system", "content": "Ты — напарник Clicky. Отвечай по-русски, коротко."},
                    {"role": "user", "content": self.config.morning.prompt},
                ],
                model, temperature=0.7, max_tokens=500)
        except Exception as error:
            print(f"[clicky] утренние предложения не вышли: {error}")
            return
        items = self._parse_suggestions(str(message.get("content") or ""))
        if items:
            self._morning_ready.emit(items)

    @staticmethod
    def _parse_suggestions(text: str, limit: int = 4) -> list[str]:
        from .agent.routines import parse_suggestions

        return parse_suggestions(text, limit)

    @Slot(list)
    def _apply_suggestions(self, items) -> None:
        self.suggestions = [str(item) for item in items]
        self.overlay.show_buddy_at_cursor()
        self.overlay.set_state(VoiceState.IDLE)
        lines = "\n".join(
            (f"{i + 1}) {text}" for i, text in enumerate(self.suggestions)))
        self.overlay.update_response_text("доброе утро! могу снять с плеч:\n" + lines)
        if self.tray is not None:
            self.tray.set_suggestions(self.suggestions,
                                      on_do=self._suggestion_do,
                                      on_adjust=self._suggestion_adjust,
                                      on_nah=self._suggestion_nah)
            self.tray.notify("доброе утро", "есть идеи, что можно сделать — посмотри меню")

    def _suggestion_text(self, index: int) -> str | None:
        return self.suggestions[index] if 0 <= index < len(self.suggestions) else None

    def _suggestion_do(self, index: int) -> None:
        text = self._suggestion_text(index)
        if text and self.start_job(f"выполни задачу: {text}"):
            self._suggestion_nah(index)

    def _suggestion_adjust(self, index: int) -> None:
        text = self._suggestion_text(index)
        if not text:
            return
        from PySide6.QtWidgets import QInputDialog

        edited, ok = QInputDialog.getText(None, "Clicky — поправить задачу",
                                          text, text=text)
        if ok and edited.strip() and self.start_job(edited):
            self._suggestion_nah(index)

    def _suggestion_nah(self, index: int) -> None:
        if 0 <= index < len(self.suggestions):
            self.suggestions.pop(index)
            if self.tray is not None:
                self.tray.set_suggestions(self.suggestions,
                                          on_do=self._suggestion_do,
                                          on_adjust=self._suggestion_adjust,
                                          on_nah=self._suggestion_nah)
