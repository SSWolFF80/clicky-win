"""Смок координат: рисунок попадает туда, где объект на самом деле.

Проверяем не формулу на бумаге, а весь путь: снимок модели (сжатый) → тег
рисования → clicky_win.coords → примитивы → пиксели на оверлее.

Три сценария, на которых раньше ломалось:
1. обычный экран 1920x1080, снимок сжат до 1568 — промах был 348 px;
2. экран с масштабом 150 % (физические 2560x1440, логические 1707x960);
3. второй монитор слева (физический origin -1920).

Плюс пиксельное доказательство: рамка, нарисованная по координатам модели,
действительно лежит в том месте логического экрана, где объект.

  python tests_manual\smoke_coords.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from clicky_win.coords import (DrawingSpace, logical_to_physical,
                               physical_to_logical, prims_extent)
from clicky_win.draw_scene import build_scene


class FakeScreen:
    """Подставной экран: geometry() логическая, physicalGeometry() физическая."""

    def __init__(self, logical: QRect, physical: QRect, ratio: float):
        self._logical = logical
        self._physical = physical
        self._ratio = ratio

    def geometry(self) -> QRect:
        return self._logical

    def physicalGeometry(self) -> QRect:
        return self._physical

    def devicePixelRatio(self) -> float:
        return self._ratio


class FakeShot:
    """Снимок, который ушёл модели (тот же набор полей, что у ScreenShot)."""

    def __init__(self, index, is_primary, origin, size, capture, jpeg=b""):
        self.index = index
        self.is_primary = is_primary
        self.origin_x, self.origin_y = origin
        self.width, self.height = size
        self.capture_width, self.capture_height = capture
        self.jpeg_bytes = jpeg


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    # ---------------------------------------------------------------- сценарий 1
    print("--- 1. 1920x1080, снимок сжат до 1568 (как на этой машине) ---")
    screen = FakeScreen(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1080), 1.0)
    shot = FakeShot(1, True, (0, 0), (1920, 1080), (1568, 882))
    space = DrawingSpace.for_screenshots([shot])
    space.screens = [screen]

    # объект реально стоит в физических 1700,900 (не у самого края, чтобы
    # рамка вокруг него не обрезалась границей экрана)
    object_physical = (1700.0, 900.0)
    # что модель видит и называет в координатах снимка
    model_x = object_physical[0] * shot.capture_width / shot.width
    model_y = object_physical[1] * shot.capture_height / shot.height
    print(f"   объект (физические): {object_physical}, "
          f"модель говорит: {model_x:.0f},{model_y:.0f}")

    # [FRAME:x,y,w,h] ставит левый верхний угол, поэтому цель — центр рамки
    box_w, box_h = 120.0, 60.0
    program = build_scene(
        f"[FRAME:{model_x - box_w / 2:.0f},{model_y - box_h / 2:.0f},"
        f"{box_w:.0f},{box_h:.0f}:кнопка]", (1568.0, 882.0))
    prims = space.map_prims(program.all_prims())
    # подпись «кнопка» стоит над рамкой и портит замер — берём только контур
    frame_prims = [(prim, beat) for prim, beat in prims
                   if getattr(prim, "role", "") == "frame"]
    xs = [x for prim, _ in frame_prims for x, _y in prim.pts]
    ys = [y for prim, _ in frame_prims for _x, y in prim.pts]
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    centre_x, centre_y = (left + right) / 2, (top + bottom) / 2
    print(f"   рамка после пересчёта (логические): "
          f"x={left:.0f}..{right:.0f} y={top:.0f}..{bottom:.0f}")
    error = max(abs(centre_x - object_physical[0]), abs(centre_y - object_physical[1]))
    check("рамка легла на объект (промах <= 4 px)", error <= 4.0,
          f"промах={error:.1f} px")
    check("рамка не уехала в старое место (>=300 px от промаха)",
          abs(centre_x - model_x) >= 300)

    # ---------------------------------------------------------------- сценарий 2
    print("--- 2. экран с масштабом 150 % (2560x1440 физических) ---")
    hidpi = FakeScreen(QRect(0, 0, 1707, 960), QRect(0, 0, 2560, 1440), 1.5)
    shot2 = FakeShot(1, True, (0, 0), (2560, 1440), (1568, 882))
    space2 = DrawingSpace.for_screenshots([shot2])
    space2.screens = [hidpi]
    object_physical2 = (2400.0, 1300.0)
    model2_x = object_physical2[0] * shot2.capture_width / shot2.width
    model2_y = object_physical2[1] * shot2.capture_height / shot2.height
    point2 = space2.to_logical(model2_x, model2_y)
    expected2_x = object_physical2[0] / 1.5
    expected2_y = object_physical2[1] / 1.5
    print(f"   модель говорит {model2_x:.0f},{model2_y:.0f} → "
          f"логические {point2.x():.1f},{point2.y():.1f} "
          f"(ожидалось {expected2_x:.1f},{expected2_y:.1f})")
    error2 = max(abs(point2.x() - expected2_x), abs(point2.y() - expected2_y))
    check("на 150 % координаты пересчитаны с DPI (промах <= 3 px)", error2 <= 3.0,
          f"промах={error2:.1f}")
    check("без пересчёта было бы мимо (как раньше)",
          max(abs(model2_x - expected2_x), abs(model2_y - expected2_y)) > 100,
          f"старый промах={max(abs(model2_x - expected2_x), abs(model2_y - expected2_y)):.0f} px")

    # ---------------------------------------------------------------- сценарий 3
    print("--- 3. второй монитор слева (физический origin -1920) ---")
    left_screen = FakeScreen(QRect(-1280, 0, 1280, 720), QRect(-1920, 0, 1920, 1080), 1.5)
    primary = FakeScreen(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1080), 1.0)
    shot3 = FakeShot(2, False, (-1920, 0), (1920, 1080), (1568, 882))
    space3 = DrawingSpace.for_screenshots([shot3], screen_number=1)
    space3.screens = [primary, left_screen]
    # модель рисует в координатах снимка ВТОРОГО экрана; берём точку внутри
    # него (угол 1568,882 принадлежит сразу двум мониторам — не показательно)
    model3_x, model3_y = 1000.0, 500.0
    point3 = space3.to_logical(model3_x, model3_y)
    # снимок 1568 → физические 1920 (×1.224), затем /1.5 (масштаб 150 %)
    per_capture = (1920.0 / 1568.0) / 1.5
    expected3_x = -1280.0 + model3_x * per_capture
    expected3_y = 0.0 + model3_y * per_capture
    print(f"   модель говорит {model3_x:.0f},{model3_y:.0f} (второй экран) → "
          f"{point3.x():.1f},{point3.y():.1f} "
          f"(ожидалось {expected3_x:.1f},{expected3_y:.1f})")
    error3 = max(abs(point3.x() - expected3_x), abs(point3.y() - expected3_y))
    check("координаты второго монитора учтены (промах <= 2 px)", error3 <= 2.0,
          f"промах={error3:.1f}")
    check("без пересчёта точка уехала бы в другое место",
          abs(point3.x() - model3_x) > 100)

    # ------------------------------------------------- обратный путь (клики)
    print("--- 4. обратный пересчёт: логические → физические (для клика) ---")
    back = logical_to_physical(100.0, 100.0, [hidpi])
    check("клик по логическим 100,100 бьёт в физические 150,150",
          back is not None and abs(back.x() - 150.0) < 0.5 and abs(back.y() - 150.0) < 0.5,
          f"получилось {back.x():.0f},{back.y():.0f}" if back else "None")
    forward = physical_to_logical(150.0, 150.0, [hidpi])
    check("и обратно без потерь",
          forward is not None and abs(forward.x() - 100.0) < 0.5
          and abs(forward.y() - 100.0) < 0.5)

    # ------------------------------------------- рисунок не уезжает за экран
    print("--- 5. защита от координат «на глазок» ---")
    wild = build_scene("[FRAME:1500,860,900,600:вне экрана]", (1568.0, 882.0))
    mapped_wild = space.map_prims(wild.all_prims())
    xs_wild = [x for prim, _ in mapped_wild for x, _y in prim.pts]
    ys_wild = [y for prim, _ in mapped_wild for _x, y in prim.pts]
    check("рисунок не выходит за пределы логического экрана",
          max(xs_wild) <= 1920 and max(ys_wild) <= 1080,
          f"право={max(xs_wild):.0f} низ={max(ys_wild):.0f}")

    # ------------------------------------- модель ответила в пикселях ИСХОДНОГО экрана
    print("--- 6. модель дала координаты исходного экрана, а не снимка ---")
    # рамка 1800,1000 явно больше снимка 1568x882, но влезает в экран 1920x1080
    native = build_scene("[FRAME:1700,900,150,90:кнопка]", (1568.0, 882.0))
    adapted = space.adapt_to(native.all_prims())
    print(f"   размах рисунка: {prims_extent(native.all_prims())}; "
          f"снимок был {shot.capture_width}x{shot.capture_height}, "
          f"стал {adapted.capture_width:.0f}x{adapted.capture_height:.0f}")
    check("система координат распознана как исходный экран",
          adapted.capture_width == shot.width)
    mapped_native = adapted.map_prims(native.all_prims())
    xs_native = [x for prim, _ in mapped_native for x, _y in prim.pts]
    # 1700 px исходного экрана при dpr 1.0 = 1700 логических
    check("рамка не прижалась к углу, а осталась у объекта",
          1690 <= min(xs_native) <= 1710, f"лево={min(xs_native):.0f}")
    # а обычные координаты снимка адаптация не трогает
    normal = build_scene("[FRAME:900,500,150,90:кнопка]", (1568.0, 882.0))
    same = space.adapt_to(normal.all_prims())
    check("координаты снимка не перепутаны с исходным экраном",
          same.capture_width == shot.capture_width)

    # -------------------- одна случайная фигура не должна сдвигать весь рисунок
    print("--- 6б. ложное срабатывание: за снимок вылезла ОДНА фигура из пяти ---")
    mixed = build_scene(
        "[FRAME:200,200,150,90:раз] [FRAME:500,300,150,90:два] "
        "[FRAME:800,400,150,90:три] [FRAME:1100,500,150,90:четыре] "
        "[FRAME:1600,600,150,90:случайная]", (1568.0, 882.0))
    stable = space.adapt_to(mixed.all_prims())
    check("система координат НЕ переключилась из-за одной фигуры",
          stable.capture_width == shot.capture_width,
          f"стало {stable.capture_width:.0f}")
    mapped_mixed = stable.map_prims(mixed.all_prims())
    # у каждой рамки две точки с одним левым краем (контур + подпись) — считаем
    # уникальные значения, иначе индексы съезжают
    frame_lefts = sorted({
        round(min(x for x, _y in prim.pts))
        for prim, _ in mapped_mixed if getattr(prim, "role", "") == "frame"})
    # правильные рамки остались на своих местах (200,500,800,1100 → ×1.2245).
    # Перо рамки теперь идёт на 3 px наружу (как frame() в оригинале), поэтому
    # левый край контура = (x - 3) × 1.2245.
    check("правильные рамки остались на местах",
          abs(frame_lefts[0] - (200.0 - 3.0) * 1.2245) < 3
          and abs(frame_lefts[1] - (500.0 - 3.0) * 1.2245) < 3
          and abs(frame_lefts[2] - (800.0 - 3.0) * 1.2245) < 3
          and abs(frame_lefts[3] - (1100.0 - 3.0) * 1.2245) < 3,
          f"левые края: {frame_lefts}")
    check("случайная фигура подрезана к экрану, а не улетела",
          frame_lefts[-1] <= 1920, f"право={frame_lefts[-1]:.0f}")

    # --------------------------------- точка [POINT:x,y] в тех же двух пространствах
    print("--- 7. точка [POINT] и подрезание к экрану ---")
    from clicky_win.pointing import parse_response, resolve_point_to_screen

    _, pt_capture = resolve_point_to_screen(
        parse_response("[POINT:784,441:центр]").point, [shot])
    check("точка снимка пересчитана в физические",
          abs(pt_capture[0] - 960.0) < 2 and abs(pt_capture[1] - 540.0) < 2,
          f"{pt_capture[0]:.0f},{pt_capture[1]:.0f}")
    _, pt_native = resolve_point_to_screen(
        parse_response("[POINT:1900,1050:угол]").point, [shot])
    check("точка исходного экрана не масштабируется дважды",
          abs(pt_native[0] - 1900.0) < 2 and abs(pt_native[1] - 1050.0) < 2,
          f"{pt_native[0]:.0f},{pt_native[1]:.0f}")
    _, pt_wild = resolve_point_to_screen(
        parse_response("[POINT:9999,9999:далеко]").point, [shot])
    check("безумная точка подрезана к экрану, а не улетает",
          pt_wild[0] <= 1920 and pt_wild[1] <= 1080,
          f"{pt_wild[0]:.0f},{pt_wild[1]:.0f}")

    print("SMOKE COORDS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
