"""Нотч-напарник (v2): тёмная «чёлка» по центру верхнего края экрана.

Аналог нотча оригинального HeyClicky («sits top-center and grows on a
spring»). В свёрнутом виде — узкая тёмная пилюля с живым синим
персонажем-сферой (дышит, моргает, следит), при деле пружинно раскрывается
вниз: графический план с чек-боксами, статус, текст ответа. Графика рисуется
вектором (никаких эмодзи-лиц), тот же утиный интерфейс, что и ClickyOverlay,
поэтому ClickyApp работает с любым из них.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, Property, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen,
                           QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QApplication, QWidget

from .overlay import VoiceState, ClickyOverlay, wrap_text_to_lines
from .win_zorder import force_topmost
from .fonts import ui_font_family

# Размеры сняты с оригинала (кадры onboarding-видео HeyClicky v1.1.7,
# см. heyclicky-media/NOTCH_ORIGINAL_zoom.png): свёрнутая капсула — узкая
# тёмная пилюля ~300 px шириной и ~38 px высотой; при раскрытии растёт вниз
# и вширь до ~620. Точные числа — как в оригинальном SuggestionsTableRules:
# остров живёт у верхнего края (islandHeight 16), раскрывается «пружиной».
COLLAPSED_W = 300
COLLAPSED_H = 38
EXPANDED_W = 620
NOTCH_BAR_H = 38
NOTCH_PADDING = 14
MAX_TEXT_LINES = 9

PLAN_ROW_H = 24
ORB_R = 11.0  # радиус сферы-персонажа

ACCENT = QColor(76, 141, 255)
STATE_WORDS = {
    VoiceState.IDLE.value: "clicky",
    VoiceState.LISTENING.value: "слушаю…",
    VoiceState.THINKING.value: "думаю…",
    VoiceState.TALKING.value: "отвечаю…",  # оригинал: notch.speaking = «Отвечаю…»
    VoiceState.ERROR.value: "ой, ошибка",
}

# Тайминги из декомпилированного NotchPresenter.cs оригинала:
#   HoldAfterListening  = 2.5 с — слово «слушаю…» держится после конца прослушки
#   HoldAfterProcessing = 30  с — «думаю…» держится, пока агент работает
#   HoldAfterResponding = 0.3 с — «отвечаю…» гаснет сразу после озвучки
#   AutoDismissForTextResponse: пусто→10с; ≤32 слов и ≤3 строк→10с;
#     ≤90 слов и ≤8 строк→20с; иначе 30с (пауза при наведении)
HOLD_AFTER_LISTENING_S = 2.5
HOLD_AFTER_PROCESSING_S = 30.0
HOLD_AFTER_RESPONDING_S = 0.3


class _NotchWindow(QWidget):
    def __init__(self, notch: "ClickyNotch"):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self._notch = notch
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._open = 0.0

    # открытость 0..1 — свойство для пружинной анимации
    def _get_open(self) -> float:
        return self._open

    def _set_open(self, value: float) -> None:
        self._open = max(0.0, min(1.0, value))
        self._notch._relayout()
        self.update()

    openAmount = Property(float, _get_open, _set_open)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        notch = self._notch
        notch.open_to(0.0 if notch._open_target > 0.5 else 1.0)

    def paintEvent(self, event) -> None:  # noqa: N802
        # Единственная связь «окно живёт -> рисуем нотч». Без неё update()
        # рисовал бы пустоту (так и было: PrintWindow давал 0 пикселей).
        self._notch._paint(self, self._open)


class ClickyNotch:
    """Публичный API как у ClickyOverlay: set_state/update_response_text/...
    Плюс графический план задач: set_plan / set_plan_progress (использует app)."""

    def __init__(self, app_config):
        self.app_config = app_config
        self.state = VoiceState.HIDDEN
        self.response_text = ""
        self._voice_level = 0.0
        self._open_target = 0.0
        self._lines: list[str] = []
        self._visible_requested = False

        self._plan: list[str] = []
        self._plan_done = 0
        self._plan_active = -1

        self.ui_font = QFont(ui_font_family())
        self.ui_font.setPixelSize(app_config.ui.bubble_font_px)
        self.plan_font = QFont(ui_font_family())
        self.plan_font.setPixelSize(max(11, app_config.ui.bubble_font_px - 3))
        self.word_font = QFont(ui_font_family())
        self.word_font.setPixelSize(12)

        self.window = _NotchWindow(self)
        # Слой для кольца-указателя и полёта «курсора» — та же отрисовка,
        # что у классического оверлея, но без аватара и бабла.
        self.pointer_layer = ClickyOverlay(app_config, pointer_only=True)

        self._collapse_timer = QTimer()
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.timeout.connect(self._maybe_collapse)
        self._collapse_timer.setParent(self.window)

        # «оживление»: персонаж моргает и дышит — пока нотч виден, 8 fps хватит
        self._anim_timer = QTimer()
        self._anim_timer.setInterval(120)
        self._anim_timer.timeout.connect(self._animate_tick)
        self._anim_timer.setParent(self.window)

        self._started_at = time.monotonic()
        self._relayout()

    def _animate_tick(self) -> None:
        if self.window.isVisible():
            self.window.update()
            # Qt предательски теряет WS_EX_TOPMOST — раз в секунду возвращаем
            self._z_counter = getattr(self, "_z_counter", 0) + 1
            if self._z_counter % 8 == 0:
                force_topmost(self.window)
        else:
            self._anim_timer.stop()

    def _tick_seconds(self) -> float:
        return time.monotonic() - self._started_at

    # ------------------------------------------------------------ графический план

    def set_plan(self, steps) -> None:
        self._plan = [str(step) for step in (steps or [])]
        self._plan_done = 0
        self._plan_active = 0 if self._plan else -1
        self._relayout()
        self.window.update()

    def set_plan_progress(self, done: int, active: int) -> None:
        if not self._plan:
            return
        self._plan_done = max(0, min(int(done), len(self._plan)))
        self._plan_active = self._plan_done if 0 <= active else -1
        self._relayout()
        self.window.update()

    # ------------------------------------------------------------ геометрия

    def _text_metrics(self) -> tuple[int, int]:
        metrics = QFontMetrics(self.ui_font)
        return metrics.height() + 2, metrics.horizontalAdvance

    def _plan_height(self) -> int:
        if not self._plan:
            return 0
        return len(self._plan) * PLAN_ROW_H + 8

    def _relayout(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        window = self.window
        geometry = screen.availableGeometry()
        line_height, advance = self._text_metrics()
        body_height = self._plan_height()
        if self._lines:
            shown = self._lines[:MAX_TEXT_LINES]
            body_height += 10 + len(shown) * line_height + NOTCH_PADDING
        open_amount = window._get_open()
        radius = int(4 + 14 * open_amount)
        width = COLLAPSED_W + (EXPANDED_W - COLLAPSED_W) * open_amount
        height = COLLAPSED_H + (NOTCH_BAR_H + body_height + 10 - COLLAPSED_H) * open_amount
        window.setFixedSize(round(width), round(height))
        # верхние скругления прячем за край экрана — нотч «растёт» из кромки
        window.move(geometry.center().x() - round(width) // 2, geometry.top() - radius)

    # ------------------------------------------------------------- показ

    def show_buddy_at_cursor(self) -> None:
        """Нотч не «у курсора», а всегда сверху — просто показываем его."""
        self._visible_requested = True
        if self.state == VoiceState.HIDDEN:
            self.state = VoiceState.IDLE
        if not self.window.isVisible():
            self._relayout()
            self.window.show()
            self._anim_timer.start()
        self.window.raise_()
        force_topmost(self.window)

    def fade_out(self) -> None:
        self._visible_requested = False
        self.state = VoiceState.HIDDEN
        self.response_text = ""
        self._lines = []
        self._plan = []
        self.open_to(0.0, on_finished=self.window.hide)

    def open_to(self, target: float, on_finished=None) -> None:
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve

        self._open_target = target
        animation = QPropertyAnimation(self.window, b"openAmount", self.window)
        if target > self.window._get_open():
            animation.setDuration(420)
            animation.setEasingCurve(QEasingCurve.Type.OutBack)  # пружина, как в оригинале
        else:
            animation.setDuration(260)
            animation.setEasingCurve(QEasingCurve.Type.InCubic)
        animation.setStartValue(self.window._get_open())
        animation.setEndValue(target)
        if on_finished is not None:
            animation.finished.connect(on_finished)
        animation.start()
        self._open_animation = animation  # держать ссылку

    # -------------------------------------------------------------- статус

    def set_state(self, state: VoiceState) -> None:
        prev = self.state
        self.state = state
        if state in (VoiceState.LISTENING, VoiceState.THINKING, VoiceState.TALKING,
                     VoiceState.ERROR):
            self.show_buddy_at_cursor()
            self.open_to(1.0)
            # Оригинал (NotchPresenter.SetVoiceState): при возврате в idle
            # слово-статус не исчезает мгновенно, а «держится» (heldVoiceEvent)
            # разное время в зависимости от того, чем был предыдущий статус.
            self._collapse_timer.stop()
        elif state == VoiceState.IDLE and prev != VoiceState.IDLE:
            hold_s = {
                VoiceState.LISTENING: HOLD_AFTER_LISTENING_S,
                VoiceState.THINKING: HOLD_AFTER_PROCESSING_S,
                VoiceState.TALKING: HOLD_AFTER_RESPONDING_S,
            }.get(prev, 0.3)
            self._collapse_timer.start(int(hold_s * 1000))
        self.window.update()

    def set_voice_level(self, level: float) -> None:
        self._voice_level = max(0.0, min(1.0, level))
        if self.state == VoiceState.LISTENING:
            self.window.update()

    def _maybe_collapse(self) -> None:
        if (self.state in (VoiceState.IDLE, VoiceState.HIDDEN)
                and not self.response_text and self._open_target > 0.0):
            self.open_to(0.0)

    # ------------------------------------- авто-скрытие ответа (как в оригинале)

    @staticmethod
    def _auto_dismiss_seconds(answer: str) -> float:
        """NotchPresenter.AutoDismissForTextResponse оригинала:
        пустой текст → 10с; ≤32 слов и ≤3 строк → 10с; ≤90 слов и ≤8 строк
        → 20с; иначе 30с. Строкой считается перенос по ~74 символа."""
        text = (answer or "").strip()
        if not text:
            return 10.0
        words = len(text.split())
        rows = sum(max(1, -(-len(line) // 74)) for line in text.split("\n"))
        if words <= 32 and rows <= 3:
            return 10.0
        if words <= 90 and rows <= 8:
            return 20.0
        return 30.0

    # -------------------------------------------------------------- текст

    def update_response_text(self, text: str) -> None:
        """Текст ответа в нотче. При show_text=false остаётся только голос:
        слово-статус в шапке (думаю…/говорю…) остаётся, длинный текст нет —
        единственное исключение ошибки, когда голос молчит.

        response_text хранит именно ПОКАЗЫВАЕМЫЙ текст: _maybe_collapse
        сворачивает нотч по его пустоте, поэтому спрятанный текст обязан
        сюда не попадать."""
        shown_text = text if (self.app_config.ui.show_text
                              or self.state == VoiceState.ERROR
                              or str(text).startswith("не получилось")) else ""
        self.response_text = shown_text
        if shown_text:
            self.show_buddy_at_cursor()
            self.open_to(1.0)
        else:
            self._maybe_collapse()
        metrics = QFontMetrics(self.ui_font)
        max_width = EXPANDED_W - NOTCH_PADDING * 2
        lines = wrap_text_to_lines(shown_text, metrics, max_width) if shown_text else []
        if len(lines) > MAX_TEXT_LINES:
            lines = lines[:MAX_TEXT_LINES]
            lines[-1] = lines[-1][:-1].rstrip(" ,.") + "…"
        self._lines = lines
        self._relayout()
        self.window.update()
        if shown_text:
            hide_s = self._auto_dismiss_seconds(shown_text)
            self._collapse_timer.start(int(hide_s * 1000))

    def clear_response_text(self) -> None:
        self.response_text = ""
        self._lines = []
        self._relayout()
        self.window.update()

    # --------------------------------------------------- указатель/кольцо

    def fly_cursor_to(self, logical_global: QPointF, label: str,
                      frame_logical: "QRectF | None" = None) -> None:
        start = QPointF(self.window.geometry().center().x(),
                        self.window.geometry().bottom() - 6)
        self.pointer_layer.fly_cursor_to(logical_global, label, start_hint=start,
                                         frame_logical=frame_logical)

    def show_point_indicator(self, logical_global: QPointF, label: str,
                             frame_logical: "QRectF | None" = None) -> None:
        self.pointer_layer.show_point_indicator(logical_global, label, frame_logical)

    def clear_point_indicator(self) -> None:
        self.pointer_layer.clear_point_indicator()

    def set_sketches(self, shapes: list[dict],
                     step_seconds: float | None = None) -> None:
        self.pointer_layer.set_sketches(shapes, step_seconds=step_seconds)

    def clear_sketches(self) -> None:
        self.pointer_layer.clear_sketches()

    def set_drawing(self, prims, *, beats: int = 1,
                    step_seconds: float | None = None,
                    piece_roles: dict[str, str] | None = None) -> None:
        """Рисунок-программа (окна-листочки, графики, правки) — идёт через слой указателя."""
        self.pointer_layer.set_drawing(prims, beats=beats, step_seconds=step_seconds,
                                       piece_roles=piece_roles)

    def clear_drawing(self) -> None:
        self.pointer_layer.clear_drawing()

    # ---------------------------------------------------------- отрисовка

    def _paint(self, window: QWidget, open_amount: float) -> None:
        if self.state == VoiceState.HIDDEN and open_amount <= 0.0:
            return
        painter = QPainter(window)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = window.rect()
        tick = self._tick_seconds()
        text_alpha = max(0.0, min(1.0, (open_amount - 0.45) / 0.55))
        radius = 4 + 14 * open_amount
        hidden_offset = radius  # верх окна спрятан за кромкой экрана

        # тело: тёмная пилюля с лёгким вертикальным градиентом и светящейся рамкой
        body = QPainterPath()
        body.addRoundedRect(QRectF(rect), radius, radius)
        painter.setClipPath(body)
        gradient = QRadialGradient(rect.center().x(), rect.top() + 12, rect.width() * 0.9)
        gradient.setColorAt(0.0, QColor(24, 26, 38, 250))
        gradient.setColorAt(1.0, QColor(8, 9, 14, 250))
        painter.fillPath(body, gradient)

        listening = self.state == VoiceState.LISTENING
        if self.state == VoiceState.ERROR:
            border = QColor(255, 110, 110, 170)
        else:
            border = QColor(91, 155, 255, 80 + int(self._voice_level * 150 if listening else 0))
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(body)
        painter.setClipping(False)

        bar_top = hidden_offset
        self._paint_orb(painter, bar_top, tick)
        self._paint_state_extras(painter, rect, bar_top, tick)

        # слово-статус в шапке
        state_key = self.state.value
        word = STATE_WORDS.get(state_key, "clicky")
        painter.setFont(self.word_font)
        painter.setPen(QPen(QColor(154, 160, 183, 210)))
        painter.drawText(QRectF(NOTCH_PADDING + ORB_R * 2 + 10, bar_top,
                                rect.width() - NOTCH_PADDING * 2 - ORB_R * 2 - 10, NOTCH_BAR_H),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, word)

        # графический план задач
        plan_top = hidden_offset + NOTCH_BAR_H + 4
        if self._plan:
            self._paint_plan(painter, plan_top, tick)

        # текст ответа/статуса
        if text_alpha > 0.01 and self._lines:
            line_height, _advance = self._text_metrics()
            painter.setPen(QPen(QColor(235, 236, 245, int(255 * text_alpha))))
            painter.setFont(self.ui_font)
            text_y = (hidden_offset + NOTCH_BAR_H + self._plan_height() + 10
                      + QFontMetrics(self.ui_font).ascent())
            for line in self._lines[:MAX_TEXT_LINES]:
                painter.drawText(QPointF(NOTCH_PADDING, text_y), line)
                text_y += line_height
        painter.end()

    # ------------------------------------------------------- персонаж-сфера

    def _paint_orb(self, painter: QPainter, bar_top: float, tick: float) -> None:
        breath = math.sin(tick * 2.2) * 1.2
        cx = NOTCH_PADDING + ORB_R + 2
        cy = bar_top + NOTCH_BAR_H / 2 + breath
        listening = self.state == VoiceState.LISTENING

        # пульс-волны от голоса (как аура у оригинала)
        if listening and self._voice_level > 0.02:
            for ring, scale in ((0.5, 1.0), (0.25, 1.35)):
                pulse = ORB_R + 4 + 14 * self._voice_level * scale
                painter.setPen(QPen(QColor(76, 141, 255, int(160 * ring * self._voice_level * 2)), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), pulse, pulse)

        sphere = QRadialGradient(cx - ORB_R * 0.35, cy - ORB_R * 0.45, ORB_R * 1.9)
        sphere.setColorAt(0.0, QColor(120, 175, 255))
        sphere.setColorAt(1.0, QColor(38, 94, 210))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sphere)
        painter.drawEllipse(QPointF(cx, cy), ORB_R, ORB_R)

        # глаза: моргают раз в ~4 секунды, чуть бегают
        blink = (tick % 4.0) < 0.12
        drift_x = math.sin(tick * 0.9) * 1.1
        drift_y = math.cos(tick * 0.7) * 0.7
        eye_h = 0.18 if blink else 1.0
        if self.state == VoiceState.ERROR:
            # недовольные «точки-не-довольна»
            painter.setBrush(QColor(20, 25, 45))
            for side in (-1, 1):
                painter.drawEllipse(QPointF(cx + side * 4.2 + drift_x, cy - 1.5), 1.5, 1.5)
            return
        painter.setBrush(QColor(255, 255, 255, 240))
        for side in (-1, 1):
            painter.drawEllipse(QPointF(cx + side * 4.2 + drift_x, cy - 2.5 + drift_y),
                                2.0, 2.4 * eye_h)

    def _paint_state_extras(self, painter: QPainter, rect: QRectF, bar_top: float, tick: float) -> None:
        """Правая часть шапки: живой эквалайзер при ответе, точки-раздумья при думке."""
        if self.state == VoiceState.TALKING:
            base_x = rect.right() - NOTCH_PADDING - 20
            for i in range(4):
                h = 4 + abs(math.sin(tick * 6.0 + i * 1.1)) * 14
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(76, 141, 255, 220))
                painter.drawRoundedRect(QRectF(base_x + i * 5.2, bar_top + NOTCH_BAR_H / 2 - h / 2,
                                               3.4, h), 1.7, 1.7)
        elif self.state == VoiceState.THINKING:
            base_x = rect.right() - NOTCH_PADDING - 22
            phase = int(tick * 3) % 3
            for i in range(3):
                lit = 235 if i == phase else 70
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(76, 141, 255, lit))
                painter.drawEllipse(QPointF(base_x + i * 8, bar_top + NOTCH_BAR_H / 2), 2.6, 2.6)

    def _paint_plan(self, painter: QPainter, plan_top: float, tick: float) -> None:
        metrics = QFontMetrics(self.plan_font)
        text_width = self.window.width() - NOTCH_PADDING * 2 - PLAN_ROW_H + 4
        painter.setFont(self.plan_font)
        for index, step in enumerate(self._plan):
            row_center = plan_top + index * PLAN_ROW_H + PLAN_ROW_H / 2
            circle_x = NOTCH_PADDING + PLAN_ROW_H / 2 - 2
            done = index < self._plan_done
            active = index == self._plan_active and not done
            if done:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(76, 141, 255))
                painter.drawEllipse(QPointF(circle_x, row_center), 8, 8)
                check = QPen(QColor(255, 255, 255), 1.6)
                check.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(check)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolyline(QPolygonF([QPointF(circle_x - 3.6, row_center + 0.2),
                                                QPointF(circle_x - 1.2, row_center + 2.8),
                                                QPointF(circle_x + 3.8, row_center - 2.6)]))
            else:
                if active:
                    pulse = 150 + int(80 * math.sin(tick * 5.0))
                    painter.setPen(QPen(QColor(76, 141, 255, min(255, pulse)), 1.6))
                else:
                    painter.setPen(QPen(QColor(120, 126, 145, 160), 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(circle_x, row_center), 8, 8)
            if active:
                color = QColor(240, 243, 252)
            elif done:
                color = QColor(150, 158, 182, 220)
            else:
                color = QColor(170, 176, 198)
            painter.setPen(QPen(color))
            text = step
            if metrics.horizontalAdvance(text) > text_width:
                while text and metrics.horizontalAdvance(text + "…") > text_width:
                    text = text[:-1]
                text += "…"
            painter.drawText(QPointF(circle_x + PLAN_ROW_H / 2 + 2, row_center + metrics.height() / 2 - 3),
                             text)
