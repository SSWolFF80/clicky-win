"""Единый пересчёт координат: снимок модели → физический стол → логика Qt.

В системе живут три разных пространства координат, и путать их нельзя:

1. **Пространство снимка** — то, что видит модель. Снимок сжат до
   ``max_image_width`` (1568), поэтому 1920-пиксельный экран приходит к модели
   как 1568 px. Модель честно отвечает в ЭТИХ пикселях.
2. **Физические пиксели** виртуального стола — то, в чём работает Windows
   (``SetCursorPos``, UIA, ``mss``). У второго монитора слева ``origin_x`` < 0.
3. **Логические пиксели Qt** — то, в чём рисует оверлей. На экране с
   масштабом 150 % логическая ширина меньше физической в 1.5 раза.

Раньше рисунок шёл из пространства снимка прямо в painter: модель говорила
«объект на 1552,858», а рамка рисовалась в 1552,858 логических, хотя объект
стоит на 1900,1050. Промах на 1920-экранном снимке — до 348 px, то есть рамка
уезжала в другое место. Здесь все переходы собраны в одном месте, чтобы такой
ошибки нельзя было сделать случайно.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Sequence

from PySide6.QtCore import QPointF
from PySide6.QtGui import QGuiApplication

from .draw_pieces import Prim


def _screens() -> list:
    try:
        return list(QGuiApplication.screens())
    except Exception:
        return []


def physical_to_logical(physical_x: float, physical_y: float,
                        screens: Sequence | None = None) -> QPointF | None:
    """Физические пиксели виртуального стола → логические координаты Qt.

    Точка ровно на правой/нижней границе экрана (модели любят писать крайнее
    значение — 1920 или 1080) тоже считается попаданием. Если экран не найден
    вовсе (монитор отключили), берём ближайший и подрезаем точку в него, иначе
    рисунок уехал бы за пределы рабочего стола.
    """
    candidates = list(screens if screens is not None else _screens())
    if not candidates:
        return None

    def geometry_of(screen):
        logical = screen.geometry()
        ratio = screen.devicePixelRatio() or 1.0
        try:
            physical = screen.physicalGeometry()
            return logical, ratio, physical.x(), physical.y(), \
                physical.width(), physical.height()
        except AttributeError:
            return (logical, ratio, round(logical.x() * ratio),
                    round(logical.y() * ratio), round(logical.width() * ratio),
                    round(logical.height() * ratio))

    for screen in candidates:
        logical, ratio, origin_x, origin_y, width, height = geometry_of(screen)
        if origin_x <= physical_x <= origin_x + width \
                and origin_y <= physical_y <= origin_y + height:
            return QPointF(logical.x() + (physical_x - origin_x) / ratio,
                           logical.y() + (physical_y - origin_y) / ratio)

    # Ни один экран не накрыл точку — берём ближайший и подрезаем в него.
    best = None
    best_distance = None
    for screen in candidates:
        logical, ratio, origin_x, origin_y, width, height = geometry_of(screen)
        clamped_x = min(max(physical_x, origin_x), origin_x + width)
        clamped_y = min(max(physical_y, origin_y), origin_y + height)
        distance = abs(clamped_x - physical_x) + abs(clamped_y - physical_y)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best = (logical, ratio, clamped_x, clamped_y, origin_x, origin_y)
    if best is None:
        return None
    logical, ratio, clamped_x, clamped_y, origin_x, origin_y = best
    return QPointF(logical.x() + (clamped_x - origin_x) / ratio,
                   logical.y() + (clamped_y - origin_y) / ratio)


def logical_to_physical(logical_x: float, logical_y: float,
                        screens: Sequence | None = None) -> QPointF | None:
    """Логические координаты Qt → физические пиксели (для кликов по элементу)."""
    for screen in (screens if screens is not None else _screens()):
        logical = screen.geometry()
        ratio = screen.devicePixelRatio() or 1.0
        if logical.x() <= logical_x < logical.x() + logical.width() \
                and logical.y() <= logical_y < logical.y() + logical.height():
            try:
                physical = screen.physicalGeometry()
                origin_x, origin_y = physical.x(), physical.y()
            except AttributeError:
                origin_x = round(logical.x() * ratio)
                origin_y = round(logical.y() * ratio)
            return QPointF(origin_x + (logical_x - logical.x()) * ratio,
                           origin_y + (logical_y - logical.y()) * ratio)
    return None


@dataclass
class DrawingSpace:
    """Отображение «пространство снимка → логические пиксели Qt».

    ``origin_*`` — где экран стоит на виртуальном столе (физические px),
    ``physical_*`` — реальный размер экрана, ``capture_*`` — размер снимка,
    который видел модель. Если снимка нет (тесты, ручной вызов), считается,
    что всё уже в логических координатах и пересчёт не нужен.
    """

    capture_width: float = 0.0
    capture_height: float = 0.0
    origin_x: float = 0.0
    origin_y: float = 0.0
    physical_width: float = 0.0
    physical_height: float = 0.0
    screen: object | None = None
    identity: bool = True
    screens: Sequence | None = None

    def _screen_list(self) -> list:
        return list(self.screens) if self.screens is not None else _screens()

    # ------------------------------------------------------------------ сборка

    @classmethod
    def identity_space(cls) -> "DrawingSpace":
        """Координаты уже логические — ничего не меняем (тесты, отрисовка 1:1)."""
        return cls(identity=True)

    @classmethod
    def for_shot(cls, shot, screen_number: int | None = None,
                 screens: Sequence | None = None) -> "DrawingSpace":
        """Построить отображение по снимку, который ушёл модели."""
        if shot is None or not getattr(shot, "capture_width", 0) \
                or not getattr(shot, "capture_height", 0):
            return cls.identity_space()
        target = shot
        if screen_number is not None:
            for candidate in (shot if isinstance(shot, (list, tuple)) else [shot]):
                if getattr(candidate, "index", None) == screen_number:
                    target = candidate
                    break
        return cls(
            capture_width=float(target.capture_width),
            capture_height=float(target.capture_height),
            origin_x=float(target.origin_x),
            origin_y=float(target.origin_y),
            physical_width=float(target.width),
            physical_height=float(target.height),
            identity=False,
        )

    @classmethod
    def for_screenshots(cls, screenshots: Sequence, screen_number: int | None = None,
                        screens: Sequence | None = None) -> "DrawingSpace":
        """Выбрать снимок по номеру экрана (как в [POINT:x,y:label:screen2])."""
        if not screenshots:
            return cls.identity_space()
        chosen = None
        for shot in screenshots:
            if screen_number is not None and getattr(shot, "index", None) == screen_number:
                chosen = shot
                break
        if chosen is None:
            for shot in screenshots:
                if getattr(shot, "is_primary", False):
                    chosen = shot
                    break
        if chosen is None:
            chosen = screenshots[0]
        return cls.for_shot(chosen)

    # --------------------------------------------------------------- свойства

    @property
    def physical_scale(self) -> float:
        """Во сколько раз физический пиксель крупнее пикселя снимка (>=1)."""
        if self.identity or not self.capture_width or not self.capture_height:
            return 1.0
        return self.physical_width / self.capture_width

    def screen_ratio(self) -> float:
        """Множитель DPI экрана, на который попадает рисунок (1.0 / 1.25 / 2 …)."""
        for screen in self._screen_list():
            logical = screen.geometry()
            try:
                physical = screen.physicalGeometry()
            except AttributeError:
                continue
            if physical.x() <= self.origin_x + 1 < physical.x() + physical.width():
                return screen.devicePixelRatio() or 1.0
            if logical.x() <= self.origin_x < logical.x() + logical.width():
                return screen.devicePixelRatio() or 1.0
        return 1.0

    @property
    def logical_scale(self) -> float:
        """Насколько увеличить размеры (шрифт, штрих), чтобы они были как на снимке."""
        if self.identity:
            return 1.0
        return self.physical_scale / self.screen_ratio()

    # ------------------------------------------------------------ пересчёты

    def to_physical(self, x: float, y: float) -> tuple[float, float]:
        if self.identity:
            return x, y
        scale_x = self.physical_width / self.capture_width
        scale_y = self.physical_height / self.capture_height
        return self.origin_x + x * scale_x, self.origin_y + y * scale_y

    def to_logical(self, x: float, y: float) -> QPointF | None:
        """Координаты снимка → логические координаты оверлея."""
        if self.identity:
            return QPointF(x, y)
        physical_x, physical_y = self.to_physical(x, y)
        screens = self._screen_list()
        if not screens:
            # Без QApplication (например, selftest) экранов нет. Считаем, что
            # масштаб системы 1:1 — этого хватает, чтобы проверить сам пересчёт.
            return QPointF(physical_x, physical_y)
        return physical_to_logical(physical_x, physical_y, screens)

    def size_scale(self) -> float:
        """Множитель для размеров (шрифтов, штрихов, радиусов)."""
        return self.logical_scale

    def adapt_to(self, prims: Iterable) -> "DrawingSpace":
        """Подстроиться под рисунок, если модель дала координаты исходного экрана.

        Отличие от ``adapt(max_x, max_y)``: решает по ВСЕМУ рисунку, а не по его
        крайнему углу. Одна случайно завышенная фигура не должна переключать
        систему координат для всех остальных — иначе правильные фигуры уедут.
        Переключаемся, только если за снимок вышла бо́льшая часть точек.
        """
        items = list(prims or [])
        if not items:
            return self
        max_x, max_y = prims_extent(items)
        inside, outside = 0, 0
        tolerance = 1.02
        for prim, *_rest in items:
            for x, y in getattr(prim, "pts", []) or []:
                if x > self.capture_width * tolerance \
                        or y > self.capture_height * tolerance \
                        or x < -tolerance or y < -tolerance:
                    outside += 1
                else:
                    inside += 1
        total = inside + outside
        if total == 0 or outside * 2 <= total:   # меньше половины — не верим
            return self
        return self.adapt(max_x, max_y)

    def adapt(self, max_x: float, max_y: float) -> "DrawingSpace":
        """Подстроиться, если модель дала координаты не в пикселях снимка.

        Снимок уходит модели сжатым (1920 → 1568), но модели случается ответить
        координатами ИСХОДНОГО экрана: «рамка 1800,900» вместо «1470,735». Если
        все координаты выходят за снимок, но влезают в физический размер экрана —
        значит модель считала по исходному разрешению, и надо масштабировать от
        него, иначе рисунок прижмётся к правому нижнему углу.
        """
        if self.identity or not self.capture_width or not self.capture_height:
            return self
        limit_x = max(self.capture_width, self.physical_width or 0.0)
        limit_y = max(self.capture_height, self.physical_height or 0.0)
        tolerance = 1.02
        uses_capture = max_x <= self.capture_width * tolerance \
            and max_y <= self.capture_height * tolerance
        if uses_capture:
            return self
        # координаты выходят за снимок, но влезают в физический экран
        if max_x <= (self.physical_width or 0.0) * tolerance \
                and max_y <= (self.physical_height or 0.0) * tolerance:
            return replace(self, capture_width=self.physical_width,
                           capture_height=self.physical_height)
        # вовсе не влезают: подрезание сделает своё дело при отрисовке
        _ = (limit_x, limit_y)
        return self

    # ------------------------------------------------------------- рисунок

    def map_prims(self, prims: Iterable, clamp: bool = True) -> list:
        """Перевести примитивы рисунка из пространства снимка в логические.

        Масштабируются и координаты, и размеры (иначе на 1568-снимке подписи
        были бы мельче, чем в оригинале). ``clamp`` не даёт рисунку уехать за
        пределы экрана: слабые модели иногда пишут координаты «на глазок».
        """
        items = list(prims)
        if self.identity or not items:
            return items

        scale = self.size_scale()
        bounds = self._logical_bounds()
        mapped: list = []
        for item in items:
            prim, beat = item if isinstance(item, tuple) else (item, 0)
            new = _copy_prim(prim)
            new.pts = [_map_point(self, x, y, bounds)
                       for x, y in getattr(prim, "pts", [])]
            if hasattr(prim, "size"):
                new.size = float(prim.size) * scale
            if hasattr(prim, "radius"):
                new.radius = float(prim.radius) * scale
            mapped.append((new, beat))
        return mapped

    def _logical_bounds(self) -> tuple[float, float, float, float] | None:
        """Логические границы рабочего стола — чтобы не рисовать в пустоте."""
        screens = self._screen_list()
        if not screens:
            return None
        left = min(screen.geometry().x() for screen in screens)
        top = min(screen.geometry().y() for screen in screens)
        right = max(screen.geometry().x() + screen.geometry().width() for screen in screens)
        bottom = max(screen.geometry().y() + screen.geometry().height() for screen in screens)
        return left, top, right, bottom


def prims_extent(prims: Iterable) -> tuple[float, float]:
    """Максимальные x и y по всем примитивам — чтобы понять систему координат."""
    max_x = 0.0
    max_y = 0.0
    for item in prims:
        prim, _beat = item if isinstance(item, tuple) else (item, 0)
        for x, y in getattr(prim, "pts", []):
            if x > max_x:
                max_x = float(x)
            if y > max_y:
                max_y = float(y)
    return max_x, max_y


def _map_point(space: DrawingSpace, x: float, y: float,
               bounds: tuple[float, float, float, float] | None) -> tuple[float, float]:
    point = space.to_logical(x, y)
    if point is None:
        # Экран не нашли (закрыли монитор) — не выдумываем: считаем через DPI.
        ratio = space.size_scale()
        point = QPointF(x * ratio, y * ratio)
    left, top, right, bottom = bounds or (None, None, None, None)
    if left is not None:
        margin = 4.0
        x_value = min(max(point.x(), left + margin), right - margin)
        y_value = min(max(point.y(), top + margin), bottom - margin)
        return x_value, y_value
    return point.x(), point.y()


def _copy_prim(prim: Prim) -> Prim:
    """Копия примитива: исходные примитивы ещё нужны для «показать ещё раз»."""
    return replace(prim, pts=list(getattr(prim, "pts", [])))
