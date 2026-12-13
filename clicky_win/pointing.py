"""Парсинг тегов [POINT:x,y:label:screenN] и [SKETCH:...] из ответа модели.

Регулярка POINT портирована из Swift-оригинала (CompanionManager.swift), но
сделана устойчивой к реальной жизни: слабые локальные модели нарушают
«правила хвоста» — ставят теги не в самом конце, пишут метку с пробелами и
кавычками, а длинный блок схем обрывается по лимиту токенов. Поэтому теги
ищутся в ЛЮБОМ месте ответа, а не только в хвосте.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .capture import ScreenShot

# Любой тег: [POINT:...] или [SKETCH:...] (закрывающая скобка обязательна).
TAG_PATTERN = re.compile(r"\[(POINT|SKETCH):([^\]]*)\]")
# Незакрытый тег, который модель ещё «допечатывает» (в стриминге или обрезан по лимиту).
INCOMPLETE_POINT_PATTERN = re.compile(r"\[(?:POINT|SKETCH)[^\]]*$")

_TAG_KIND_POINT = "POINT"
_TAG_KIND_SKETCH = "SKETCH"

MAX_SKETCHES = 24  # модель иногда сыплет линиями; больше не рисуем


def strip_incomplete_point_tag(text: str) -> str:
    """Для показа во время стриминга: скрыть дописываемые [POINT:...]/[SKETCH:...]."""
    return INCOMPLETE_POINT_PATTERN.sub("", text).rstrip()


@dataclass
class PointTagResult:
    """Итог разбора ответа: текст для озвучки/бабла + опциональная точка."""

    spoken_text: str
    screen_number: int | None
    pixel_x: int | None
    pixel_y: int | None
    label: str


def _parse_point_body(body: str) -> tuple[int, int, str, int | None] | None:
    """'120,80:меню пуск:screen2' -> (120, 80, 'меню пуск', 2). None для [POINT:none]."""
    body = body.strip()
    if not body or body.lower().startswith("none"):
        return None
    match = re.match(r"^(\d+)\s*,\s*(\d+)\s*(?::(.*))?$", body, re.S)
    if not match:
        return None
    pixel_x, pixel_y = int(match.group(1)), int(match.group(2))
    tail = (match.group(3) or "").strip()
    screen_number: int | None = None
    screen_match = re.search(r":\s*screen\s*(\d+)\s*$", tail, re.I)
    if screen_match:
        screen_number = int(screen_match.group(1))
        tail = tail[: screen_match.start()].strip()
    return pixel_x, pixel_y, tail, screen_number


def _parse_sketch_body(body: str) -> dict | None:
    """'box 10,20 100,50' / 'arrow 10,20 100,200' / 'text 10,20|подпись' -> фигура."""
    body = body.strip()
    if not body:
        return None
    if "|" in body:
        head, caption = body.split("|", 1)
    else:
        head, caption = body, ""
    parts = head.split(None, 1)
    if not parts:
        return None
    kind = parts[0].strip().lower()
    numbers = [int(n) for n in re.findall(r"-?\d+", parts[1] if len(parts) > 1 else "")]
    shape: dict = {"kind": kind}
    if kind in ("box", "highlight"):
        if len(numbers) >= 4:
            shape.update(x=numbers[0], y=numbers[1], w=numbers[2], h=numbers[3])
        elif len(numbers) >= 2:  # модель дала только угол — дорисуем разумный размер
            shape.update(x=numbers[0], y=numbers[1], w=180, h=60)
        else:
            return None
    elif kind == "circle":
        if len(numbers) >= 3:
            shape.update(x=numbers[0], y=numbers[1], r=numbers[2])
        elif len(numbers) == 2:
            shape.update(x=numbers[0], y=numbers[1], r=60)
        else:
            return None
    elif kind in ("line", "arrow"):
        if len(numbers) >= 4:
            shape.update(x=numbers[0], y=numbers[1], x2=numbers[2], y2=numbers[3])
        else:
            return None
    elif kind == "text":
        if len(numbers) >= 2:
            shape.update(x=numbers[0], y=numbers[1], text=(caption or "").strip())
        else:
            return None
    else:
        return None
    return shape


_STOP_WORDS = {
    "кнопка", "кнопку", "кнопки", "меню", "пункт", "поле", "окно", "вкладка",
    "иконка", "значок", "ссылка", "панель", "слева", "справа", "сверху", "снизу",
    "верхнем", "нижнем", "левом", "правом", "ряду", "экрана", "это", "там", "тут",
    "the", "button", "menu", "item", "field", "window", "tab", "icon", "left",
    "right", "top", "bottom", "screen", "click", "press",
}


def _label_keywords(label: str) -> list[str]:
    """'последняя кнопка слева в верхнем ряду' -> ['последняя','ряду'] (без служебных).

    Нужно, чтобы найти реальный элемент по метке модели: «кнопка сохранить» ->
    ищем «сохранить», а не слово «кнопка» (оно есть у сотни элементов).
    """
    words = [w for w in re.split(r"[^\wа-яё\-]+", (label or "").lower()) if len(w) > 2]
    meaningful = [w for w in words if w not in _STOP_WORDS]
    return meaningful or words


@dataclass
class ParsedResponse:
    """Единый разбор ответа: чистый текст + точка + фигуры."""

    spoken_text: str = ""
    point: PointTagResult = field(
        default_factory=lambda: PointTagResult("", None, None, None, ""))
    shapes: list[dict] = field(default_factory=list)
    had_point_tag: bool = False


def parse_response(response_text: str) -> ParsedResponse:
    """Один проход: вырезать ВСЕ теги (в любом месте ответа), собрать точку и фигуры.

    Устойчиво к тому, что модель ставит [POINT:...] перед схемами, пишет метку с
    пробелами/кавычками и обрывает последний тег по лимиту токенов.
    """
    text = response_text or ""
    point: tuple[int, int, str, int | None] | None = None
    had_point_tag = False
    shapes: list[dict] = []
    for match in TAG_PATTERN.finditer(text):
        kind, body = match.group(1).upper(), match.group(2)
        if kind == _TAG_KIND_POINT:
            had_point_tag = True
            parsed_point = _parse_point_body(body)
            if parsed_point is not None:
                point = parsed_point  # последний валидный POINT побеждает
        else:
            shape = _parse_sketch_body(body)
            if shape is not None and len(shapes) < MAX_SKETCHES:
                shapes.append(shape)
    # Убрать все теги из текста и подчистить недописанный хвост (обрезка/стриминг).
    clean = INCOMPLETE_POINT_PATTERN.sub("", TAG_PATTERN.sub("", text)).strip()
    clean = re.sub(r"[ \t]{2,}", " ", clean)
    if point is None:
        point_result = PointTagResult(clean, None, None, None, "")
    else:
        pixel_x, pixel_y, label, screen_number = point
        point_result = PointTagResult(clean, screen_number or 1, pixel_x, pixel_y, label)
    point_result.spoken_text = clean
    return ParsedResponse(spoken_text=clean, point=point_result,
                          shapes=shapes, had_point_tag=had_point_tag)


def parse_point_tag(response_text: str) -> PointTagResult:
    """Совместимость: текст без тегов + точка (ищется в любом месте ответа)."""
    return parse_response(response_text).point


# --- M5: скетчи поверх экрана [SKETCH:kind ...] ---
SKETCH_BLOCK_PATTERN = re.compile(r"(?:\s*\[SKETCH:[^\]]*\]\s*)+$")
SKETCH_TAG_PATTERN = re.compile(r"\[SKETCH:([^\]]*)\]")


def _nums(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"-?\d+", text)]


def parse_sketch_tags(response_text: str) -> tuple[str, list[dict]]:
    """Совместимость: (чистый_текст, фигуры) — фигуры ищутся в любом месте ответа."""
    parsed = parse_response(response_text)
    return parsed.spoken_text, parsed.shapes


def _pick_screen(screens: list[ScreenShot], screen_number: int | None):
    target = None
    for screen in screens:
        if screen.index == (screen_number or 1):
            target = screen
            break
    if target is None:
        for screen in screens:
            if screen.is_primary:
                target = screen
                break
    if target is None or target.width < 2 or target.height < 2:
        return None, 1.0, 1.0
    return target, target.capture_width / target.width, target.capture_height / target.height


def resolve_sketch_to_physical(shapes: list[dict], screens: list[ScreenShot],
                               screen_number: int | None = None) -> list[dict]:
    """Фигуры из координат скриншота -> физические пиксели виртуального стола."""
    target, scale_x, scale_y = _pick_screen(screens, screen_number)
    if target is None:
        return []

    # Обычно координаты — в пикселях сжатого снимка. Если же они вылезают за
    # снимок, но влезают в сам экран, значит модель считала по исходному
    # разрешению: тогда масштаб 1:1, иначе фигура прижмётся к углу.
    if target.capture_width > 0 and target.capture_height > 0:
        max_x = 0.0
        max_y = 0.0
        for shape in shapes:
            for key in ("x", "x2"):
                if key in shape:
                    max_x = max(max_x, float(shape[key]))
            for key in ("y", "y2"):
                if key in shape:
                    max_y = max(max_y, float(shape[key]))
            for key in ("w", "r"):
                if key in shape:
                    max_x = max(max_x, float(shape["x"]) + float(shape[key]))
            if "h" in shape:
                max_y = max(max_y, float(shape["y"]) + float(shape["h"]))
        beyond = max_x > target.capture_width * 1.02 \
            or max_y > target.capture_height * 1.02
        within = max_x <= target.width * 1.02 and max_y <= target.height * 1.02
        if beyond and within:
            scale_x, scale_y = 1.0, 1.0

    def mx(x: float) -> float:
        return target.origin_x + x / scale_x

    def my(y: float) -> float:
        return target.origin_y + y / scale_y

    out: list[dict] = []
    for shape in shapes:
        kind = shape["kind"]
        try:
            if kind in ("box", "highlight"):
                out.append({"kind": kind, "x": mx(shape["x"]), "y": my(shape["y"]),
                            "w": shape["w"] / scale_x, "h": shape["h"] / scale_y})
            elif kind == "circle":
                out.append({"kind": kind, "x": mx(shape["x"]), "y": my(shape["y"]),
                            "r": shape["r"] / scale_x})
            elif kind in ("line", "arrow"):
                out.append({"kind": kind, "x": mx(shape["x"]), "y": my(shape["y"]),
                            "x2": mx(shape["x2"]), "y2": my(shape["y2"])})
            elif kind == "text":
                out.append({"kind": kind, "x": mx(shape["x"]), "y": my(shape["y"]),
                            "text": shape.get("text", "")})
        except Exception:
            continue
    return out


def resolve_point_to_screen(point: PointTagResult, screens: list[ScreenShot]):
    """Перевести точку из координатного пространства скриншота в координаты рабочего стола.

    Возвращает ScreenShot и (x, y) в физических координатах Windows (виртуальный стол),
    или (None, None), если точку построить нельзя.
    """
    if point.pixel_x is None or point.pixel_y is None:
        return None, None

    target_screen = None
    for screen in screens:
        if screen.index == (point.screen_number or 1):
            target_screen = screen
            break
    if target_screen is None:
        # Модель указала несуществующий экран — берём основной.
        for screen in screens:
            if screen.is_primary:
                target_screen = screen
                break
    if target_screen is None or target_screen.width < 2 or target_screen.height < 2:
        return None, None

    # Пространство координат: обычно это сжатый снимок (1920 → 1568). Но модель
    # иногда отвечает в пикселях ИСХОДНОГО экрана — тогда координата вылезает за
    # снимок, хотя влезает в сам экран. Различаем эти два случая, иначе курсор
    # улетает в правый нижний угол или за границу.
    capture_width, capture_height = target_screen.capture_width, target_screen.capture_height
    if capture_width > 0 and capture_height > 0:
        beyond_capture = point.pixel_x > capture_width * 1.02 \
            or point.pixel_y > capture_height * 1.02
        within_physical = point.pixel_x <= target_screen.width * 1.02 \
            and point.pixel_y <= target_screen.height * 1.02
        if beyond_capture and within_physical:
            capture_width, capture_height = target_screen.width, target_screen.height

    scale_x = capture_width / target_screen.width
    scale_y = capture_height / target_screen.height
    physical_x = target_screen.origin_x + point.pixel_x / scale_x
    physical_y = target_screen.origin_y + point.pixel_y / scale_y
    # Точку за пределы экрана не выносим: подрезаем в его физические границы.
    physical_x = min(max(physical_x, target_screen.origin_x),
                     target_screen.origin_x + target_screen.width - 1)
    physical_y = min(max(physical_y, target_screen.origin_y),
                     target_screen.origin_y + target_screen.height - 1)
    return target_screen, (physical_x, physical_y)
