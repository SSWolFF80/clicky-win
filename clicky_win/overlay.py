"""Прозрачный полноэкранный оверлей: синего «напарника», бабл ответа и указатель.

Аналог OverlayWindow.swift + CompanionResponseOverlay.swift: неактивируемое
window, которое никогда не перехватывает фокус и не видно на панелях задач.
"""

from __future__ import annotations

import math
import random
import time
from enum import Enum

from PySide6.QtCore import QPointF, QPoint, QRectF, Qt, QTimer, QPropertyAnimation
from PySide6.QtGui import QCursor, QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from .win_zorder import force_topmost
from . import coords
from .scene3d import Scene3D
from .app_paths import assets_dir
from .sound import SoundBoard
from .fonts import draw_font, install_draw_fonts, ui_font_family
from .sketch_anim import (arrow_needs_head, circle_outline, highlight_alpha,
                          polyline_reveal, progress_at, rect_outline,
                          shape_timing, smooth, text_slide)

# Сколько фигур рисуем и с каким шагом они идут по очереди (как рассказ у доски).
MAX_DRAWN_SKETCHES = 8
SKETCH_STEP_SECONDS = 0.26
# Цвет чернил по умолчанию, если у примитива не задан свой.
INK_FALLBACK = "#3380FF"

AVATAR_RADIUS = 40
BUBBLE_MAX_WIDTH = 460
BUBBLE_MIN_WIDTH = 180
BUBBLE_PADDING = 16

FACES = {
    "idle": "(^ ω ^)",
    "listening": "{ ^-^ }",
    "thinking": "(¯(∞)_¯)",
    "talking": "^ ‸ ^",
    "error": "(×_×)",
}


class VoiceState(Enum):
    HIDDEN = "hidden"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    TALKING = "talking"
    ERROR = "error"


def wrap_text_to_lines(text: str, font_metrics: QFontMetrics, max_text_width: int) -> list[str]:
    """Перенос текста по словам под ширину бабла."""
    lines: list[str] = []
    current_line = ""
    for raw_line in text.split("\n"):
        for word in raw_line.split(" "):
            candidate = f"{current_line} {word}".strip()
            if font_metrics.horizontalAdvance(candidate) <= max_text_width or not current_line:
                current_line = candidate
            else:
                lines.append(current_line)
                current_line = word
        lines.append(current_line)
        current_line = ""
    if current_line:
        lines.append(current_line)
    return [line for line in lines if line]


def _quadratic_bezier(start: QPointF, control: QPointF, finish: QPointF, t: float) -> QPointF:
    """Точка на квадратичной кривой Безье (как дуга полёта курсора в оригинале)."""
    inverse = 1.0 - t
    return QPointF(inverse * inverse * start.x() + 2 * inverse * t * control.x() + t * t * finish.x(),
                   inverse * inverse * start.y() + 2 * inverse * t * control.y() + t * t * finish.y())


# Фразы указания — 1:1 с CursorLayer.PointingPhrases оригинала
# (ru.json: notch.rightHere / notch.thisOne / notch.overHere /
#  notch.clickThis / notch.hereItIs / notch.foundIt).
POINTING_PHRASES = ("Вот тут!", "Вот это!", "Смотри сюда!",
                    "Жми сюда!", "Вот, смотри!", "Нашлось!")


class ClickyOverlay(QWidget):
    """Одно окно на весь виртуальный стол: аватар у курсора, бабл, кольцо-указатель."""

    def __init__(self, app_config, pointer_only: bool = False):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._pointer_only = pointer_only
        if pointer_only:  # нотч-режим: слой только для колец/полёта, клик сквозь
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Qt на Windows иногда не выставляет WS_EX_TOPMOST — возвращаем сами
        self._zorder_timer = QTimer(self)
        self._zorder_timer.setInterval(2500)
        self._zorder_timer.timeout.connect(self._reassert_topmost)
        self._zorder_timer.start()

        self.app_config = app_config
        self.state = VoiceState.HIDDEN
        self.response_text = ""
        self._avatar_center = QPointF(0, 0)
        self._avatar_target = QPointF(0, 0)
        self._point_center: QPointF | None = None
        self._point_label = ""
        self._voice_level = 0.0
        # Полёт указателя (M4): старт, контрольная точка, финиш, старт-время, длительность.
        self._flight: tuple[QPointF, QPointF, QPointF, float, float] | None = None
        self._flight_label = ""
        self._flight_position = QPointF(0, 0)
        # Точная рамка UIA-элемента (логические глобальные координаты) или None → кольцо.
        self._point_frame: QRectF | None = None
        self._flight_frame: QRectF | None = None
        # Скетчи поверх экрана (M5): список фигур в глобальных логических координатах.
        self._sketches: list[dict] = []
        self._sketch_started = 0.0
        self._sketch_step = SKETCH_STEP_SECONDS
        # Рисовалка-программа (как движок оригинала): примитивы и их шаги-биты.
        self._drawing: list[tuple[object, int]] = []
        self._drawing_beats = 1
        self._drawing_origin = QPointF(0, 0)
        # Какие шаги уже «прозвучали» (звук ставится один раз на шаг, не на кадр).
        self._sounded_beats: set[int] = set()
        self._piece_roles: dict[str, str] = {}
        # Welcome (CursorMessageBubble оригинала): печать + hold 2с + fade 0.5с.
        self._welcome_shown = False
        self._welcome_typed = ""
        self._welcome_typed_at = 0.0
        self._welcome_done = None
        self._welcome_timer = None
        # Звуки рисования из набора оригинала (бумага, стикер, ручка, ластик).
        self.sounds = SoundBoard(assets_dir(),
                                 enabled=getattr(app_config.ui, "draw_sounds", True),
                                 volume=getattr(app_config.ui, "draw_volume", 0.45))
        self._animation_start = time.time()
        # Интерактивная 3D-сцена скетчей (⑥): ручное вращение/зум + «хват» курсором.
        self._user_yaw = 0.0
        self._user_pitch = 0.0
        self._user_zoom = 1.0
        self._drag_prev: QPoint | None = None
        self._sketch_bbox_global: QRectF | None = None
        self._interactive = False

        self.ui_font = QFont(ui_font_family())
        self.ui_font.setPixelSize(app_config.ui.bubble_font_px)
        self.face_font = QFont(ui_font_family())
        self.face_font.setPixelSize(19)

        self._bubble_hide_timer = QTimer(self)
        self._bubble_hide_timer.setSingleShot(True)
        self._bubble_hide_timer.timeout.connect(self.clear_response_text)

        self._point_clear_timer = QTimer(self)
        self._point_clear_timer.setSingleShot(True)
        self._point_clear_timer.timeout.connect(self._clear_annotations)

        # Тикер для плавного «полёта» аватара к курсору и пульсации указателя.
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(30)
        self._pulse_timer.timeout.connect(self._tick_animation)
        self._pulse_timer.start()

        self.set_window_geometry_to_virtual_desktop()

    # ---------------------------------------------------------------- геометрия

    def set_window_geometry_to_virtual_desktop(self) -> None:
        primary = QApplication.primaryScreen()
        if primary is not None:
            self.setGeometry(primary.virtualGeometry())

    def position_avatar_near_cursor(self) -> None:
        cursor = QCursor.pos()
        cursor_position = QPointF(cursor.x(), cursor.y()) + QPointF(72, -84)
        desktop = QApplication.primaryScreen().virtualGeometry()
        self._avatar_target = QPointF(
            min(max(cursor_position.x(), desktop.left() + AVATAR_RADIUS + 8),
                desktop.right() - AVATAR_RADIUS - 8),
            min(max(cursor_position.y(), desktop.top() + AVATAR_RADIUS + 20),
                desktop.bottom() - AVATAR_RADIUS - 8),
        )

    def _tick_animation(self) -> None:
        if not self.isVisible():
            return
        distance = self._avatar_target - self._avatar_center
        if distance.manhattanLength() > 0.5:
            self._avatar_center += QPointF(distance.x() * 0.18, distance.y() * 0.18)
        if self._flight is not None:
            start, control, finish, started_at, duration = self._flight
            progress = min(1.0, (time.monotonic() - started_at) / duration)
            eased = progress * progress * (3.0 - 2.0 * progress)  # плавный разгон/торможение
            self._flight_position = _quadratic_bezier(start, control, finish, eased)
            if progress >= 1.0:
                self._flight = None
                self.show_point_indicator(finish, self._flight_label, self._flight_frame)
        self._update_interactivity()
        self.update()

    # ------------------------------------------------------------------ показ

    def show_buddy_at_cursor(self) -> None:
        self.set_window_geometry_to_virtual_desktop()
        if not self.isVisible():
            self._avatar_center = self._avatar_target = QPointF()
            self.show()
        self.position_avatar_near_cursor()
        if self.windowOpacity() < 1.0:
            animation = QPropertyAnimation(self, b"windowOpacity", self)
            animation.setDuration(250)
            animation.setStartValue(self.windowOpacity())
            animation.setEndValue(1.0)
            animation.start()
            self._opacity_animation = animation  # держать ссылку до конца анимации

    # ------------------------------------------------- welcome (как в оригинале)

    def play_welcome(self, on_done=None) -> None:
        """Приветствие CursorMessageBubble.ShowWelcome оригинала:
        «Привет, я HeyClicky» (notch.hiImHeyclicky из ru.json), печать
        по 1 символу каждые 0.03 c, пауза 2 c, растворение 0.5 c."""
        self.show_buddy_at_cursor()
        message = "Привет, я HeyClicky"
        self._welcome_shown = True
        self._welcome_typed = ""
        self._welcome_typed_at = time.monotonic()
        self._welcome_done = on_done
        self.update_response_text("")

        def tick() -> None:
            elapsed = time.monotonic() - self._welcome_typed_at
            # фаза 1: печать (0.03 c на символ)
            typed = int(elapsed / 0.03)
            if typed < len(message):
                self._welcome_typed = message[:typed]
                self.response_text = self._welcome_typed
                self.update()
                return
            self._welcome_typed = message
            # фаза 2: пауза 2 c (holdSeconds оригинала)
            if elapsed < len(message) * 0.03 + 2.0:
                if self.response_text != message:
                    self.response_text = message
                    self.update()
                return
            # фаза 3: fade-out 0.5 c (BeginFadeOut(Welcome) = 0.5 c)
            fade = min(1.0, (elapsed - len(message) * 0.03 - 2.0) / 0.5)
            if fade >= 1.0:
                self.response_text = ""
                self._welcome_typed = ""
                self._welcome_typed_at = 0.0
                self.update()
                done = self._welcome_done
                self._welcome_done = None
                if done is not None:
                    done()
                return
            # во время fade показываем неполный текст (упрощение: гасим по длине)
            keep = int(len(message) * (1.0 - fade))
            shown = message[:keep] if keep else "…"
            if self.response_text != shown:
                self.response_text = shown
                self.update()

        self._welcome_timer = QTimer(self)
        self._welcome_timer.setInterval(30)
        self._welcome_timer.timeout.connect(tick)
        self._welcome_timer.start()

    def cancel_welcome(self) -> None:
        timer = getattr(self, "_welcome_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        self._welcome_typed = ""
        self._welcome_typed_at = 0.0
        done = getattr(self, "_welcome_done", None)
        self._welcome_done = None
        if done is not None:
            done()

    def fade_out(self) -> None:
        self.state = VoiceState.HIDDEN
        self.response_text = ""
        self.clear_point_indicator()
        animation = QPropertyAnimation(self, b"windowOpacity", self)
        animation.setDuration(350)
        animation.setStartValue(self.windowOpacity())
        animation.setEndValue(0.0)
        animation.finished.connect(self.hide)
        animation.start()
        self._opacity_animation = animation

    # ------------------------------------------------------------------ статус

    def set_state(self, state: VoiceState) -> None:
        self.state = state
        self.update()

    def set_voice_level(self, level: float) -> None:
        """Уровень микрофона 0..1 — ореол вокруг аватара во время записи."""
        self._voice_level = max(0.0, min(1.0, level))
        if self.state == VoiceState.LISTENING:
            self.update()

    def fly_cursor_to(self, logical_global: QPointF, label: str,
                      start_hint: QPointF | None = None,
                      frame_logical: QRectF | None = None) -> None:
        """M4: синий треугольник летит от аватара (или start_hint) по дуге, затем кольцо.
        frame_logical — точная рамка элемента из UIA (рисуем её вместо круга).

        Траектория 1:1 с OverlayCursorFlightPath.cs оригинала:
        длительность = clamp(дистанция/800, 0.6, 1.4) c (не фиксированные 0.7),
        высота дуги = min(20% дистанции, 80 px) над серединой,
        масштаб в полёте = 1 + sin(pi*t)*0.3 (растёт к середине дуги)."""
        # Оригинал (CursorLayer.PointAt): пустая подпись → случайная фраза
        # из PointingPhrases («Вот тут!», «Жми сюда!», …).
        label = str(label or "").strip() or random.choice(POINTING_PHRASES)
        self._flight_label = label
        self._flight_frame = frame_logical
        if not self.app_config.ui.animate_pointing:
            self.show_point_indicator(logical_global, label, frame_logical)
            return
        start = QPointF(start_hint) if start_hint is not None else QPointF(self._avatar_center)
        if self._pointer_only and not self.isVisible():
            self.set_window_geometry_to_virtual_desktop()
            self.show()
        # Оригинал: duration = clamp(dist/800, 0.6, 1.4)
        dx = logical_global.x() - start.x()
        dy = logical_global.y() - start.y()
        dist = math.hypot(dx, dy)
        duration = max(0.6, min(dist / 800.0, 1.4))
        # Оригинал: control = midpoint - (0, min(dist*0.2, 80))
        arc = min(dist * 0.2, 80.0)
        control = QPointF((start.x() + logical_global.x()) / 2.0,
                          (start.y() + logical_global.y()) / 2.0 - arc)
        self._flight_position = start
        self._flight = (start, control, logical_global, time.monotonic(), duration)
        self.update()

    def update_response_text(self, text: str) -> None:
        """Обновить текст бабла (можно звать на каждый стриминговый чанк).

        show_text=false — остаёмся «только голос»: response_text хранится
        (прочитать может тест/агент), но бабл не рисуется; исключение —
        ошибка, там без текста непонятно, что случилось."""
        self.response_text = text
        if not self.app_config.ui.show_text \
                and self.state != VoiceState.ERROR \
                and not str(text).startswith("не получилось"):
            # только голос: текст ответа не показываем (ошибки — исключение)
            self.response_text = ""
        self._bubble_hide_timer.start(self.app_config.ui.bubble_hide_seconds * 1000)
        self.update()

    def clear_response_text(self) -> None:
        self.response_text = ""
        self.update()

    def show_point_indicator(self, logical_global: QPointF, label: str,
                             frame_logical: QRectF | None = None) -> None:
        self._point_center = logical_global
        self._point_label = label
        self._point_frame = frame_logical
        if self._pointer_only and not self.isVisible():
            self.set_window_geometry_to_virtual_desktop()
            self.show()
        self._point_clear_timer.start(10_000)
        self.update()

    def clear_point_indicator(self) -> None:
        self._point_center = None
        self._point_label = ""
        self._point_frame = None
        self._flight_frame = None
        if self._pointer_only and self._flight is None and not self._sketches \
                and self.isVisible():
            self.hide()  # слою-указателю без работы — не мешать под курсором
        self.update()

    # ---------------------------------------------------------------- скетчи

    def set_sketches(self, shapes: list[dict],
                     step_seconds: float | None = None) -> None:
        """M5: векторные рисунки поверх экрана (глобальные логические координаты).

        ``step_seconds`` — с каким шагом фигуры идут друг за другом. Его задаёт
        приложение по длине произносимого текста, чтобы рисунок появлялся в такт
        рассказу, а не «выстреливал» весь сразу.
        """
        if step_seconds is not None:
            self._sketch_step = max(0.12, min(1.2, float(step_seconds)))
        self._sketches = list(shapes or [])
        self._sketch_started = time.monotonic()
        self._reset_scene_view()
        self._compute_sketch_bbox()
        if self._sketches:
            if self._pointer_only and not self.isVisible():
                self.set_window_geometry_to_virtual_desktop()
                self.show()
            self._point_clear_timer.start(20_000)
        self._update_interactivity()
        self.update()

    def clear_sketches(self) -> None:
        if self._sketches:
            self._sketches = []
            self._sketch_bbox_global = None
            self._drag_prev = None
            self._set_interactive(False)
            if self._pointer_only and self._flight is None and self._point_center is None \
                    and self.isVisible():
                self.hide()
            self.update()

    # ------------------------------------------- рисовалка-программа (паритет)

    def set_drawing(self, prims: list[tuple[object, int]], *, beats: int = 1,
                    step_seconds: float | None = None,
                    piece_roles: dict[str, str] | None = None) -> None:
        """Показать рисунок из примитивов (окна-листочки, графики, стрелки, правки).

        ``prims`` — пары (примитив, номер шага-бита). Каждый бит проявляется по
        очереди, а внутри бита штрихи «дорисовываются», поэтому объяснение идёт
        шагами, как в движке оригинала. Правки (сдвиг/перекраска/стирание) уже
        применены к примитивам — здесь только показ.

        ``piece_roles`` — карта «id фигуры → роль», по ней выбирается звук шага
        (лист ложится, стикер прижимается, ручка чертит), как в оригинале.
        """
        if step_seconds is not None:
            self._sketch_step = max(0.12, min(1.6, float(step_seconds)))
        self._drawing = list(prims or [])
        self._drawing_beats = max(1, int(beats or 1))
        self._sounded_beats = set()
        self._piece_roles = dict(piece_roles or {})
        self._sketch_started = time.monotonic()
        self._reset_scene_view()
        self._compute_drawing_bbox()
        if self._drawing:
            if self._pointer_only and not self.isVisible():
                self.set_window_geometry_to_virtual_desktop()
                self.show()
            self._point_clear_timer.start(30_000)
        self._update_interactivity()
        self.update()

    def clear_drawing(self) -> None:
        if self._drawing:
            self._drawing = []
            self._sketch_bbox_global = None
            self._drag_prev = None
            self._set_interactive(False)
            if self._pointer_only and self._flight is None and self._point_center is None \
                    and self.isVisible():
                self.hide()
            self.update()

    def _compute_drawing_bbox(self) -> None:
        """Габарит всего рисунка — чтобы можно было «схватить» и повернуть мышью."""
        xs: list[float] = []
        ys: list[float] = []
        for prim, _beat in self._drawing:
            for px, py in getattr(prim, "pts", []):
                xs.append(px)
                ys.append(py)
        if not xs:
            self._sketch_bbox_global = None
            return
        self._sketch_bbox_global = QRectF(min(xs) - 6, min(ys) - 6,
                                          max(xs) - min(xs) + 12,
                                          max(ys) - min(ys) + 12)

    # --------------------------------------------- интерактивная 3D-сцена (⑥)

    def _reset_scene_view(self) -> None:
        """Новый набор скетчей — сцена начинается с нуля (без старых поворотов)."""
        self._user_yaw = 0.0
        self._user_pitch = 0.0
        self._user_zoom = 1.0
        self._drag_prev = None

    def _compute_sketch_bbox(self) -> None:
        """Габарит всех фигур в глобальных логических координатах (для «хвата» мышью)."""
        if not self._sketches:
            self._sketch_bbox_global = None
            return
        xs0: list[float] = []
        ys0: list[float] = []
        xs1: list[float] = []
        ys1: list[float] = []

        def add_point(x, y):
            xs0.append(x); ys0.append(y); xs1.append(x); ys1.append(y)

        def add_rect(x, y, w, h):
            xs0.append(x); ys0.append(y); xs1.append(x + w); ys1.append(y + h)

        for shape in self._sketches:
            kind = shape.get("kind")
            if kind in ("box", "highlight"):
                add_rect(shape["x"], shape["y"], shape.get("w", 120), shape.get("h", 40))
            elif kind == "circle":
                r = shape.get("r", 50)
                add_rect(shape["x"] - r, shape["y"] - r, 2 * r, 2 * r)
            elif kind == "text":
                add_rect(shape["x"], shape["y"], 180, 30)
            elif kind in ("line", "arrow"):
                add_point(shape["x"], shape["y"])
                add_point(shape.get("x2", shape["x"] + 60), shape.get("y2", shape["y"]))
        if not xs0:
            self._sketch_bbox_global = None
            return
        margin = 24.0
        self._sketch_bbox_global = QRectF(min(xs0) - margin, min(ys0) - margin,
                                          (max(xs1) - min(xs0)) + 2 * margin,
                                          (max(ys1) - min(ys0)) + 2 * margin)

    def _cursor_in_bbox(self) -> bool:
        box = self._sketch_bbox_global
        if box is None:
            return False
        cursor = QCursor.pos()
        return box.contains(QPointF(float(cursor.x()), float(cursor.y())))

    def _set_interactive(self, want: bool) -> None:
        """Включаем/выключаем приём мыши: под курсором скетч — ловим события,
        иначе прозрачны для кликов (не мешаем рабочему столу)."""
        if want == self._interactive:
            return
        self._interactive = want
        if self._pointer_only:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not want)

    def _update_interactivity(self) -> None:
        # Пилюли-вопросы должны ловить мышь: иначе оверлей прозрачен и клик уйдёт
        # на рабочий стол, а не в кнопку. Ловим мышь только над самими пилюлями.
        want = False
        if self._ask_pill_boxes():
            cursor = QCursor.pos()
            want = self._point_in_ask_pill(float(cursor.x()), float(cursor.y()))
        if not want:
            want = bool(self._sketches) and self._sketch_bbox_global is not None and \
                (self._cursor_in_bbox() or self._drag_prev is not None)
        self._set_interactive(want)

    def _point_in_ask_pill(self, x: float, y: float) -> bool:
        for left, top, width, height in self._ask_pill_boxes():
            if left <= x <= left + width and top <= y <= top + height:
                return True
        return False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        # Пилюля-вопрос: щелчок по ней = задать этот вопрос (интерактив оригинала)
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._ask_pill_at(event.position())
            if hit:
                self.ask_pill_clicked(hit)
                event.accept()
                return
        if (self._sketches or self._drawing) \
                and event.button() == Qt.MouseButton.LeftButton:
            self._drag_prev = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def _ask_pill_at(self, position) -> str:
        """Найти вопрос-пилюлю под курсором (по её же примитивам).

        Примитивы хранятся в ГЛОБАЛЬНЫХ логических координатах, а событие мыши
        приходит в координатах ОКНА. На основном мониторе они совпадают (окно
        начинается в 0,0), но на втором мониторе слева начало окна отрицательное,
        и без перевода клик искал бы пилюлю не там.
        """
        origin = self.geometry().topLeft()
        x = position.x() + origin.x()
        y = position.y() + origin.y()
        for left, top, width, height in self._ask_pill_boxes():
            if left <= x <= left + width and top <= y <= top + height:
                for prim, _beat in self._drawing:
                    if getattr(prim, "kind", "") != "text" \
                            or getattr(prim, "role", "") != "ask":
                        continue
                    tx, ty = prim.pts[0]
                    if left - 6 <= tx <= left + width + 6 \
                            and top - 6 <= ty <= top + height + 6:
                        return str(getattr(prim, "text", "") or "").strip()
        return ""

    def _ask_pill_boxes(self) -> list[tuple[float, float, float, float]]:
        """Зоны пилюль-вопросов.

        Пилюля рисуется шестью слоями геля (тень, ободок, тело, полосы, блик),
        и все они одного размера ±1 px. Без склейки в списке было бы по пять
        почти одинаковых прямоугольников на каждую пилюлю — попадание всё равно
        работало бы, но проверки и подсчёт «сколько пилюль» врали.
        """
        boxes: list[tuple[float, float, float, float]] = []
        for prim, _beat in self._drawing:
            if getattr(prim, "role", "") != "ask" \
                    or getattr(prim, "kind", "") != "poly":
                continue
            xs = [px for px, _py in prim.pts]
            ys = [py for _px, py in prim.pts]
            if not xs or not ys:
                continue
            box = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
            if any(abs(box[0] - b[0]) <= 3 and abs(box[1] - b[1]) <= 3
                   and abs(box[2] - b[2]) <= 4 and abs(box[3] - b[3]) <= 4
                   for b in boxes):
                continue
            boxes.append(box)
        return boxes

    def ask_pill_clicked(self, text: str) -> None:
        """Щёлкнули по пилюле-вопросу: звук нажатия и вопрос уходит наружу."""
        if not text:
            return
        self.sounds.play("gel-pop")
        callback = getattr(self, "_on_ask_pill", None)
        if callback is not None:
            callback(text)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Esc убирает рисунок с экрана — как в оригинале («или нажми esc»)."""
        if event.key() == Qt.Key.Key_Escape and (self._drawing or self._sketches):
            self.dismiss_drawing()
            event.accept()
            return
        super().keyPressEvent(event)

    def dismiss_drawing(self) -> None:
        """Убрать рисунок со звуком «страница очищается» (page-clear)."""
        had = bool(self._drawing or self._sketches)
        self.clear_drawing()
        self.clear_sketches()
        if had:
            self.sounds.clear_page()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_prev is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            point = event.position().toPoint()
            delta = point - self._drag_prev
            self._user_yaw = min(1.2, max(-1.2, self._user_yaw + delta.x() * 0.006))
            self._user_pitch = min(0.9, max(-0.9, self._user_pitch + delta.y() * 0.006))
            self._drag_prev = point
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_prev is not None:
            self._drag_prev = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._sketches:
            steps = event.angleDelta().y() / 120.0
            self._user_zoom = min(2.5, max(0.5, self._user_zoom * (1.15 ** steps)))
            self.update()
            event.accept()
            return
        super().wheelEvent(event)

    def _clear_annotations(self) -> None:
        """По таймеру снимаем и указатель, и скетчи разом."""
        self.clear_point_indicator()
        self.clear_sketches()

    # --------------------------------------------------- координаты экрана

    @staticmethod
    def physical_to_logical_global(physical_x: float, physical_y: float) -> QPointF | None:
        """Физические пиксели виртуального стола -> логические координаты Qt (учитывая DPI).

        Сам пересчёт живёт в clicky_win.coords — там же пересчёт снимка модели,
        чтобы не было двух разных формул для одного и того же.
        """
        return coords.physical_to_logical(physical_x, physical_y)

    # -------------------------------------------------------------- отрисовка

    def paintEvent(self, event) -> None:  # noqa: N802 (имя Qt)
        if self._pointer_only:
            if self._point_center is None and self._flight is None \
                    and not self._sketches and not self._drawing:
                return
        elif self.state == VoiceState.HIDDEN:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        origin = self.geometry().topLeft()
        elapsed = time.time() - self._animation_start
        bob_offset = math.sin(elapsed * 2.2) * 3.0
        center = QPointF(self._avatar_center.x() - origin.x(),
                         self._avatar_center.y() - origin.y() + bob_offset)

        self._paint_sketches(painter, origin)
        self._paint_drawing(painter, origin)
        self._paint_point(painter, center, origin, elapsed)
        if self._flight is not None:
            self._paint_flying_pointer(painter, origin)
        if self._pointer_only:
            painter.end()
            return
        if self.response_text:
            self._paint_bubble(painter, center, origin)
        self._paint_avatar(painter, center)
        painter.end()

    def _paint_avatar(self, painter: QPainter, center: QPointF) -> None:
        listening_bonus = self._voice_level * 26.0 if self.state == VoiceState.LISTENING else 0.0
        glow = QPainterPath()
        glow.addEllipse(center, AVATAR_RADIUS + 9 + listening_bonus, AVATAR_RADIUS + 9 + listening_bonus)
        painter.fillPath(glow, QColor(91, 155, 255, 40 + int(self._voice_level * 90)
                                      if self.state == VoiceState.LISTENING else 40))

        gradient = QRadialGradient(center + QPointF(-AVATAR_RADIUS * 0.3, -AVATAR_RADIUS * 0.4),
                                   AVATAR_RADIUS * 1.5)
        gradient.setColorAt(0.0, QColor(120, 175, 255))
        gradient.setColorAt(1.0, QColor(38, 94, 210))
        avatar_path = QPainterPath()
        avatar_path.addEllipse(center, AVATAR_RADIUS, AVATAR_RADIUS)
        painter.fillPath(avatar_path, gradient)

        face_key = self.state.value if self.state.value in FACES else "idle"
        painter.setPen(QPen(QColor(255, 255, 255, 235)))
        painter.setFont(self.face_font)
        face_rect = QRectF(center.x() - AVATAR_RADIUS, center.y() - AVATAR_RADIUS * 0.6,
                           AVATAR_RADIUS * 2, AVATAR_RADIUS * 1.2)
        painter.drawText(face_rect, Qt.AlignmentFlag.AlignCenter, FACES[face_key])

    def _paint_bubble(self, painter: QPainter, avatar_center: QPointF, origin) -> None:
        painter.setFont(self.ui_font)
        font_metrics = QFontMetrics(self.ui_font)
        line_height = font_metrics.height() + 2
        max_text_width = BUBBLE_MAX_WIDTH - BUBBLE_PADDING * 2
        lines = wrap_text_to_lines(self.response_text, font_metrics, max_text_width)
        text_width = max(font_metrics.horizontalAdvance(line) for line in lines)
        bubble_width = min(max(text_width + BUBBLE_PADDING * 2, BUBBLE_MIN_WIDTH), BUBBLE_MAX_WIDTH)
        bubble_height = len(lines) * line_height + BUBBLE_PADDING * 2

        desktop = QApplication.primaryScreen().virtualGeometry()
        bubble_x = min(max(avatar_center.x() - bubble_width / 2,
                           desktop.left() - origin.x() + 8),
                       desktop.right() - origin.x() - bubble_width - 8)
        bubble_y = avatar_center.y() - AVATAR_RADIUS - 16 - bubble_height
        if bubble_y < desktop.top() - origin.y() + 8:
            bubble_y = avatar_center.y() + AVATAR_RADIUS + 16

        bubble_rect = QRectF(bubble_x, bubble_y, bubble_width, bubble_height)
        bubble_path = QPainterPath()
        bubble_path.addRoundedRect(bubble_rect, 14, 14)
        painter.fillPath(bubble_path, QColor(24, 24, 38, 238))
        painter.setPen(QPen(QColor(104, 132, 190, 130), 1))
        painter.drawPath(bubble_path)

        painter.setPen(QPen(QColor(235, 236, 245)))
        text_y = bubble_y + BUBBLE_PADDING + font_metrics.ascent()
        for line in lines:
            painter.drawText(QPointF(bubble_x + BUBBLE_PADDING, text_y), line)
            text_y += line_height

    def _paint_flying_pointer(self, painter: QPainter, origin) -> None:
        # Оригинал (OverlayCursorFlightPath.Pose): масштаб растёт к середине
        # дуги — Scale = 1 + sin(pi*t)*0.3, а наконечник повёрнут по касательной
        # дуги (RotationDegrees из производной Безье + 90°).
        position = QPointF(self._flight_position.x() - origin.x(),
                           self._flight_position.y() - origin.y())
        flight = self._flight
        progress = 0.0
        if flight is not None:
            start, control, finish, started_at, duration = flight
            progress = min(1.0, (time.monotonic() - started_at) / max(duration, 1e-6))
        scale = 1.0 + math.sin(progress * math.pi) * 0.3
        trail = QPainterPath()
        trail.addEllipse(position, 14 * scale, 14 * scale)
        painter.fillPath(trail, QColor(76, 141, 255, 60))
        painter.save()
        painter.translate(position)
        painter.scale(scale, scale)
        pointer = QPainterPath()
        pointer.moveTo(QPointF(-7, -7))
        pointer.lineTo(QPointF(9, -2))
        pointer.lineTo(QPointF(-2, 9))
        pointer.closeSubpath()
        painter.fillPath(pointer, QColor(76, 141, 255))
        painter.setPen(QPen(QColor(255, 255, 255, 200), 1))
        painter.drawPath(pointer)
        painter.restore()

    def _reassert_topmost(self) -> None:
        if self.isVisible():
            force_topmost(self)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        force_topmost(self)

    def _paint_point(self, painter: QPainter, avatar_center: QPointF, origin, elapsed: float) -> None:
        if self._point_center is None:
            return
        point = QPointF(self._point_center.x() - origin.x(), self._point_center.y() - origin.y())
        pulse = math.sin(elapsed * 6)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self._point_frame is not None:
            # ① Точная рамка UIA-элемента (как DOM-подсветка оригинала).
            frame = QRectF(self._point_frame.x() - origin.x(),
                           self._point_frame.y() - origin.y(),
                           self._point_frame.width(), self._point_frame.height())
            glow = QPen(QColor(76, 141, 255, 60 + int(pulse * 25)), 8)
            painter.setPen(glow)
            painter.drawRoundedRect(frame.adjusted(-3, -3, 3, 3), 10, 10)
            painter.setPen(QPen(QColor(120, 178, 255, 245), 2.5))
            painter.drawRoundedRect(frame, 8, 8)
            painter.setPen(QPen(QColor(255, 255, 255, 210), 2, Qt.PenStyle.DotLine))
            painter.drawRoundedRect(frame.adjusted(3, 3, -3, -3), 6, 6)
            self._paint_marker_dot(painter, point, pulse)
            self._paint_point_label(painter, point, frame.top(), frame.bottom())
        else:
            # нет рамки — пульсирующее кольцо + скруглённая обводка «как DOM-узел»
            ring = 22 + pulse * 7
            painter.setPen(QPen(QColor(76, 141, 255, 230), 3))
            painter.drawEllipse(point, ring, ring)
            outline_w, outline_h = (ring + 26) * 2, (ring + 10) * 2
            outline = QRectF(point.x() - outline_w / 2, point.y() - outline_h / 2, outline_w, outline_h)
            painter.setPen(QPen(QColor(76, 141, 255, 150), 2, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(outline, 12, 12)
            self._paint_marker_dot(painter, point, pulse)
            self._paint_point_label(painter, point, point.y() - ring, point.y() + ring)

    def _paint_marker_dot(self, painter: QPainter, point: QPointF, pulse: float) -> None:
        painter.setBrush(QColor(76, 141, 255, 220))
        painter.setPen(QPen(QColor(255, 255, 255, 230), 2))
        painter.drawEllipse(point, 6 + pulse, 6 + pulse)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_point_label(self, painter: QPainter, marker: QPointF,
                           top: float, bottom: float) -> None:
        """Подпись со стрелкой; сверху, если есть место, иначе снизу; в рамках экрана."""
        if not self._point_label:
            return
        painter.setFont(self.ui_font)
        metrics = QFontMetrics(self.ui_font)
        height = metrics.height() + 10
        width = min(metrics.horizontalAdvance(self._point_label) + 20, self.width() - 16)
        x = min(max(marker.x() - width / 2, 4.0), max(4.0, self.width() - width - 4.0))
        place_above = top - height - 14 >= 0.0
        if place_above:
            rect = QRectF(x, top - height - 10, width, height)
            stem_top, stem_bottom = rect.bottom() + 2, top - 3
        else:
            rect = QRectF(x, bottom + 10, width, height)
            stem_top, stem_bottom = bottom + 3, rect.top() - 2
        cx = min(max(marker.x(), x + 12.0), x + width - 12.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 9, 9)
        painter.fillPath(path, QColor(24, 24, 38, 225))
        painter.setPen(QPen(QColor(76, 141, 255, 200), 2))
        painter.drawLine(QPointF(cx, stem_top), QPointF(cx, stem_bottom))
        arrow = QPainterPath()
        if place_above:  # остриё вниз, к элементу
            arrow.moveTo(cx - 6, top - 12)
            arrow.lineTo(cx + 6, top - 12)
            arrow.lineTo(cx, top - 1)
        else:            # остриё вверх, к элементу
            arrow.moveTo(cx - 6, bottom + 12)
            arrow.lineTo(cx + 6, bottom + 12)
            arrow.lineTo(cx, bottom + 1)
        arrow.closeSubpath()
        painter.fillPath(arrow, QColor(76, 141, 255, 220))
        painter.setPen(QPen(QColor(150, 190, 255)))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._point_label)

    def _paint_sketches(self, painter: QPainter, origin) -> None:
        """② Скетчи поверх экрана в лёгкой 3D-сцене.

        Фигуры не «включаются» целиком: каждая РИСУЕТСЯ по очереди — линия
        вырастает от начала к концу, рамка обводится по периметру, круг
        прочерчивается дугой, подпись всплывает. Так ответ читается как
        объяснение у доски, а не как готовая картинка (см. sketch_anim).
        """
        if not self._sketches:
            return
        age = time.monotonic() - self._sketch_started
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scene = self._make_scene(time.monotonic())
        for index, shape in enumerate(self._sketches[:MAX_DRAWN_SKETCHES]):
            if self.app_config.ui.draw_animations:
                delay, duration = shape_timing(index, step_seconds=self._sketch_step)
                drawn = progress_at(age, delay, duration)
            else:
                drawn = 1.0          # анимация выключена — фигуры видны сразу
            if drawn <= 0.001:
                continue
            alpha = int(230 * min(1.0, drawn * 2.0))   # контур не бледнее к концу
            z = ((index % 3) - 1) * 80.0   # лёгкая глубина -> параллакс между фигурами
            self._paint_sketch_shape(painter, shape, origin, scene, z,
                                     alpha, drawn, age)

    def _make_scene(self, now: float) -> Scene3D:
        w, h = float(self.width()), float(self.height())
        if self.app_config.ui.animate_pointing:
            cursor = QCursor.pos()
            geo = self.geometry()
            px = min(1.0, max(0.0, (cursor.x() - geo.left()) / max(1.0, w)))
            py = min(1.0, max(0.0, (cursor.y() - geo.top()) / max(1.0, h)))
            scene = Scene3D.breathing(w / 2.0, h / 2.0, now, px, py)
        else:
            scene = Scene3D(w / 2.0, h / 2.0)   # без автo-анимации — база-тождество
        # ручное вращение/зум, которое добавил пользователь (перетаскивание + колесо)
        scene.yaw = min(1.2, max(-1.2, scene.yaw + self._user_yaw))
        scene.pitch = min(0.9, max(-0.9, scene.pitch + self._user_pitch))
        scene.zoom = self._user_zoom
        return scene

    def _paint_sketch_shape(self, painter: QPainter, shape: dict, origin,
                            scene: Scene3D, z: float, alpha: int, drawn: float,
                            age: float) -> None:
        ox, oy = origin.x(), origin.y()
        kind = shape.get("kind")

        def pr(x: float, y: float):
            sx, sy, s = scene.project(x - ox, y - oy, z)
            return QPointF(sx, sy), s

        def stroke_polyline(points):
            """Нарисовать ломаную, обрезанную по текущему прогрессу — «штрих растёт»."""
            visible, _ = polyline_reveal(points, drawn)
            if len(visible) < 2:
                return
            path = QPainterPath()
            first, _ = pr(*visible[0])
            path.moveTo(first)
            for px, py in visible[1:]:
                point, _ = pr(px, py)
                path.lineTo(point)
            painter.drawPath(path)

        if kind == "highlight":
            x, y = shape["x"], shape["y"]
            w, h = shape.get("w", 120), shape.get("h", 40)
            level = highlight_alpha(drawn, age)
            path = QPainterPath()
            corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            start, _ = pr(*corners[0])
            path.moveTo(start)
            for cx, cy in corners[1:]:
                point, _ = pr(cx, cy)
                path.lineTo(point)
            path.closeSubpath()
            # маркер «наливается» слева-направо, как будто его закрашивают
            painter.save()
            painter.setClipRect(QRectF(0, 0, self.width() * smooth(drawn),
                                       float(self.height())))
            painter.fillPath(path, QColor(255, 206, 84, int(level)))
            painter.restore()
            return
        if kind == "text":
            text = shape.get("text", "")
            if not text:
                return
            rise, opacity = text_slide(drawn)
            anchor, s = pr(shape["x"], shape["y"])
            anchor = QPointF(anchor.x(), anchor.y() + rise)
            font = QFont(self.ui_font)
            font.setPixelSize(max(9, int(self.ui_font.pixelSize() * s)))
            painter.setFont(font)
            metrics = QFontMetrics(font)
            box = QRectF(anchor.x(), anchor.y(),
                         metrics.horizontalAdvance(text) + 18, metrics.height() + 8)
            path = QPainterPath()
            path.addRoundedRect(box, 8, 8)
            painter.fillPath(path, QColor(24, 24, 38, int(215 * opacity)))
            painter.setPen(QPen(QColor(150, 190, 255, int(alpha * opacity))))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
            return

        stroke = QPen(QColor(120, 178, 255, alpha), 3)
        stroke.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroke.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(stroke)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if kind == "box":
            x, y = shape["x"], shape["y"]
            w, h = shape.get("w", 120), shape.get("h", 60)
            stroke_polyline(rect_outline(x, y, w, h))     # обводится по периметру
        elif kind == "circle":
            cx, cy, radius = shape["x"], shape["y"], shape.get("r", 50)
            stroke_polyline(circle_outline(cx, cy, radius, 28))  # чертится дугой
        elif kind in ("line", "arrow"):
            tail = (shape["x"], shape["y"])
            head = (shape.get("x2", shape["x"] + 60), shape.get("y2", shape["y"]))
            visible, tip = polyline_reveal([tail, head], drawn)
            if len(visible) >= 2:
                p1 = pr(*visible[0])[0]
                p2 = pr(*visible[-1])[0]
                painter.drawLine(p1, p2)
                if kind == "arrow" and arrow_needs_head(drawn):
                    self._paint_arrowhead(painter, p1, p2, alpha)

    def _paint_arrowhead(self, painter: QPainter, p1: QPointF, p2: QPointF, alpha: int) -> None:
        import math as _m
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1:
            return
        ux, uy = dx / length, dy / length
        left = QPointF(p2.x() - ux * 12 + -uy * 6, p2.y() - uy * 12 + ux * 6)
        right = QPointF(p2.x() - ux * 12 - -uy * 6, p2.y() - uy * 12 - ux * 6)
        head = QPainterPath()
        head.moveTo(p2)
        head.lineTo(left)
        head.lineTo(right)
        head.closeSubpath()
        painter.setBrush(QColor(120, 178, 255, alpha))
        painter.fillPath(head, QColor(120, 178, 255, alpha))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # ------------------------------- отрисовка рисунка-программы (окна, графики)

    def _sound_for_beat(self, beat: int) -> None:
        """Подобрать звук для шага: берём роль первой фигуры этого шага.

        Как в оригинале: лист бумаги ложится, стикер прижимается, ручка чертит
        линию, график «собирается». Если роль неизвестна — тихий штрих ручки.
        """
        role = ""
        for prim, prim_beat in self._drawing:
            if prim_beat != beat:
                continue
            piece = str(getattr(prim, "piece", "") or "")
            if piece in self._piece_roles:
                role = self._piece_roles[piece]
                if role not in ("stage", "heading"):
                    break
            prim_role = str(getattr(prim, "role", "") or "")
            if not role and prim_role:
                role = prim_role
        self.sounds.play_for_role(role or "line")

    def _paint_drawing(self, painter: QPainter, origin, age: float | None = None) -> None:
        """Рисунок из примитивов: идёт битами, внутри бита штрихи дорисовываются.

        ``age`` — сколько секунд от начала показа уже прошло; нужен записи видео,
        где кадры рисуются не по часам, а по заданному времени.
        """
        if not self._drawing:
            return
        if age is None:
            age = time.monotonic() - self._sketch_started
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        animated = self.app_config.ui.draw_animations
        beat_span = max(0.35, self._sketch_step)
        per_beat = max(0.18, beat_span * 0.75)

        # примитивы группируем по шагам: внутри шага — свои задержки
        counters: dict[int, int] = {}
        for prim, beat in self._drawing:
            index = counters.get(beat, 0)
            counters[beat] = index + 1
            if animated:
                start = beat * beat_span + min(0.9, index * 0.06)
                drawn = progress_at(age, start, per_beat)
            else:
                drawn = 1.0
            if drawn > 0.001 and beat not in self._sounded_beats:
                # шаг начался — ставим его звук (один раз, а не каждый кадр)
                self._sounded_beats.add(beat)
                self._sound_for_beat(beat)
            if drawn <= 0.001:
                continue
            self._paint_prim(painter, prim, origin, drawn)

    def _paint_prim(self, painter: QPainter, prim, origin, drawn: float) -> None:
        """Один примитив: poly (заливка/контур), line (штрих, пунктир, стрелка), text, dot."""
        pts = [(px - origin.x(), py - origin.y()) for px, py in getattr(prim, "pts", [])]
        if not pts:
            return
        kind = getattr(prim, "kind", "line")
        base_alpha = int(255 * max(0.0, min(1.0, getattr(prim, "alpha", 1.0))))

        if kind == "dot":
            radius = float(getattr(prim, "size", 3.0))
            colour = QColor(getattr(prim, "fill", "") or INK_FALLBACK)
            colour.setAlpha(base_alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(QPointF(*pts[0]), radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            return

        if kind == "text":
            text = getattr(prim, "text", "")
            if not text:
                return
            size = float(getattr(prim, "size", 16.0))
            weight = int(getattr(prim, "weight", 500))
            style = str(getattr(prim, "style", "") or "")
            # подписи рисуем рукописным шрифтом Clicky, служебный текст — аккуратным
            font = draw_font("ui" if style in ("ui", "body") else "hand",
                             size, weight)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            anchor = getattr(prim, "anchor", "start")
            width = metrics.horizontalAdvance(text)
            x, y = pts[0]
            if anchor == "middle":
                x -= width / 2.0
            elif anchor == "end":
                x -= width
            colour = QColor(getattr(prim, "fill", "") or "#FFFFFF")
            colour.setAlpha(int(base_alpha * min(1.0, drawn * 1.4)))
            painter.setPen(QPen(colour))
            painter.drawText(QPointF(x, y), text)
            return

        # poly / line
        # PHOTO: окно полароида с байтами картинки — вписываем фото
        if kind == "poly" and getattr(prim, "image", b"") and len(pts) >= 4:
            image_bytes = getattr(prim, "image", b"")
            pixmap = getattr(prim, "_pixmap_cache", None)
            if pixmap is None or pixmap.isNull():
                image = QImage()
                if image.loadFromData(image_bytes):
                    pixmap = QPixmap.fromImage(image)
                else:
                    pixmap = QPixmap()
                try:
                    prim._pixmap_cache = pixmap
                except Exception:
                    pass
            if pixmap is not None and not pixmap.isNull():
                xs = [p.x() for p in pts]
                ys = [p.y() for p in pts]
                target = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
                fade = int(255 * min(1.0, drawn * 2.0))
                painter.setOpacity(fade / 255.0)
                painter.drawPixmap(target.toRect(), pixmap)
                painter.setOpacity(1.0)
            return

        visible, _tip = polyline_reveal(pts, drawn)
        if drawn >= 1.0 and getattr(prim, "closed", False):
            visible = pts + [pts[0]]
        if len(visible) < 2:
            return

        path = QPainterPath()
        path.moveTo(QPointF(*visible[0]))
        for px, py in visible[1:]:
            path.lineTo(QPointF(px, py))

        fill = getattr(prim, "fill", "")
        fill_alpha = float(getattr(prim, "fill_alpha", 0.0))
        if fill and fill_alpha > 0:
            colour = QColor(fill)
            colour.setAlpha(int(255 * fill_alpha * base_alpha / 255.0 *
                                min(1.0, drawn * 3.0)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillPath(path, colour)

        stroke = getattr(prim, "stroke", "")
        if stroke:
            pen = QPen(QColor(stroke))
            pen.setWidthF(max(0.8, float(getattr(prim, "size", 3.0))))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            colour = QColor(stroke)
            colour.setAlpha(base_alpha)
            pen.setColor(colour)
            dash = float(getattr(prim, "dash", 0.0))
            if dash > 0:
                pen.setDashPattern([dash / 3.0, max(1.0, float(getattr(prim, "dash_gap", 4.0)) / 3.0)])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            glow = float(getattr(prim, "glow", 0.0) or 0.0)
            if glow > 0 and dash <= 0:
                # Ореол пера: в оригинале штрих Clicky отбрасывает мягкое
                # свечение своего же цвета (__GLOW = [0.65, 12pt], приложение
                # размывает его). Размытия в Qt под рукой нет, поэтому свечение
                # набирается тремя широкими обводками с малой прозрачностью —
                # у края оно плотнее, дальше сходит на нет.
                width = max(0.8, float(getattr(prim, "size", 3.0)))
                halo = QColor(stroke)
                for extra, share in ((20.0, 0.05), (13.0, 0.08), (8.0, 0.12),
                                     (4.0, 0.18)):
                    halo.setAlpha(int(255 * glow * share * max(0.0, min(1.0,
                                                                      getattr(prim, "alpha", 1.0)))))
                    pen.setColor(halo)
                    pen.setWidthF(width + extra)
                    painter.setPen(pen)
                    painter.drawPath(path)
                pen.setColor(colour)
                pen.setWidthF(width)
                painter.setPen(pen)
            painter.drawPath(path)
            if getattr(prim, "arrow", False) and len(visible) >= 2:
                self._paint_prim_arrowhead(
                    painter, visible[-2], visible[-1], colour,
                    head=float(getattr(prim, "head", 0.0) or 16.0),
                    head_angle=float(getattr(prim, "head_angle", 0.449) or 0.449),
                    width=float(getattr(prim, "size", 3.5) or 3.5))

    def _paint_prim_arrowhead(self, painter: QPainter, prev, tip, colour: QColor,
                              head: float = 16.0,
                              head_angle: float = 0.449,
                              width: float = 3.5) -> None:
        """Наконечник стрелки — как в движке оригинала.

        Там это не залитый треугольник, а два «уса» той же толщины, что и сама
        линия: из острия назад под углом ±headAngle к направлению, длиной head
        (по умолчанию 16; у пера Clicky headAngle = π/7 ≈ 0.449). Раньше мы
        заливали треугольник 13×13 — наконечник читался толстой «морковкой» не
        в стиле пера.
        """
        dx, dy = tip[0] - prev[0], tip[1] - prev[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        angle = math.atan2(dy, dx)
        size = head if head > 0 else max(9.0, width * 3.0)
        a0, a1 = angle - head_angle, angle + head_angle
        path = QPainterPath()
        path.moveTo(QPointF(tip[0] - size * math.cos(a0),
                            tip[1] - size * math.sin(a0)))
        path.lineTo(QPointF(*tip))
        path.lineTo(QPointF(tip[0] - size * math.cos(a1),
                            tip[1] - size * math.sin(a1)))
        pen = QPen(colour)
        pen.setWidthF(max(1.0, float(width)))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
