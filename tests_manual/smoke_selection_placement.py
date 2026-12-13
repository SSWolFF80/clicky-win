"""Отдельная проверка позиционирования ВЫДЕЛЕНИЙ относительно окон.

Детерминированная версия: экраны Qt задаются фейками (как настоящие —
через DrawingSpace(screens=...)), поэтому тест одинаков в любой среде
(offscreen/реальный стол) и проверяет все конфигурации:

1. FRAME/RING/TARGET/POINT: центр выделения = центр объекта, размер =
   объект + поля оригинала (frame рисует на 3 px наружу).
2. Обратный путь: клик по центру выделения попадает в окно-объект.
3. JS-фигуры (paper/sticky) в координатах снимка — на заданном месте.
4. Экран с dpr=1.5: снимок → физические → логические (кроме dpr=1.5
   логический размер рамки = физический/1.5).
5. Второй монитор (origin_x=-1920): полный путь до логических координат.
6. Объект у края / в углу: выделение на объекте и не вылезает за экран.
7. Модель ответила в пикселях ИСХОДНОГО экрана: adapt_to распознаёт.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from clicky_win.coords import DrawingSpace, logical_to_physical
from clicky_win.draw_scene import build_scene

app = QApplication([])

fails = []


def check(name, cond, extra=""):
    print(("[PASS] " if cond else "[FAIL] ") + name
          + (f" — {extra}" if extra else ""))
    if not cond:
        fails.append(name)


class FakeShot:
    def __init__(self, index, is_primary, origin, size, capture):
        self.index = index
        self.is_primary = is_primary
        self.origin_x, self.origin_y = origin
        self.width, self.height = size
        self.capture_width, self.capture_height = capture
        self.jpeg_bytes = b""


class FakeScreen:
    """Экран Qt: логическая геометрия + DPI + физическая геометрия."""

    def __init__(self, logical, dpr):
        self._logical = QRect(*logical)
        self._dpr = float(dpr)

    def geometry(self):
        return self._logical

    def devicePixelRatio(self):
        return self._dpr

    def physicalGeometry(self):
        r = self._logical
        d = self._dpr
        return QRect(round(r.x() * d), round(r.y() * d),
                     round(r.width() * d), round(r.height() * d))


def make_space(shot, screens):
    return DrawingSpace(
        capture_width=float(shot.capture_width),
        capture_height=float(shot.capture_height),
        origin_x=float(shot.origin_x), origin_y=float(shot.origin_y),
        physical_width=float(shot.width), physical_height=float(shot.height),
        identity=False, screens=screens)


def model_coords(physical_x, physical_y, shot):
    """Физические → координаты снимка (что видит модель)."""
    return (physical_x * shot.capture_width / shot.width,
            physical_y * shot.capture_height / shot.height)


def scene_bbox(prims):
    """Габарит примитивов; принимает и [(prim, beat), ...] от map_prims."""
    items = []
    for entry in prims:
        if isinstance(entry, tuple):
            items.append(entry[0])
        else:
            items.append(entry)
    xs = [p[0] for prim in items for p in prim.pts]
    ys = [p[1] for prim in items for p in prim.pts]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def selection_bbox(prims):
    return scene_bbox([p for p, _ in prims if getattr(p, "role", "") != "label"])


# ============================================================ 1. главный экран
# экран 1920x1200, dpr=1.0 → логические = физические
shot = FakeShot(1, True, (0, 0), (1920, 1200), (1568, 980))
screen1 = FakeScreen((0, 0, 1920, 1200), 1.0)
space = make_space(shot, [screen1])

print("=== 1. FRAME/RING/TARGET/POINT на объекте (главный экран) ===")
# окно-кнопка: физ. 587,528..925,554 (из live_real_element_placement)
for tag, pad_expected in (("FRAME", 3.0), ("RING", 4.0), ("TARGET", 4.0)):
    obj_l, obj_t, obj_r, obj_b = 587.0, 528.0, 925.0, 554.0
    mw = obj_r - obj_l
    mh = obj_b - obj_t
    mx, my = model_coords(obj_l, obj_t, shot)
    mw_c = mw * shot.capture_width / shot.width
    mh_c = mh * shot.capture_height / shot.height
    scene = build_scene(f"[{tag}:{mx:.0f},{my:.0f},{mw_c:.0f},{mh_c:.0f}:кнопка]",
                        (1568.0, 980.0))
    prims = space.map_prims(scene.all_prims())
    bbox = selection_bbox(prims)
    if bbox is None:
        check(f"{tag}: выделение построено", False)
        continue
    got_cx = (bbox[0] + bbox[2]) / 2
    got_cy = (bbox[1] + bbox[3]) / 2
    want_cx = (obj_l + obj_r) / 2
    want_cy = (obj_t + obj_b) / 2
    err = max(abs(got_cx - want_cx), abs(got_cy - want_cy))
    # рамка на pad px наружу — это задумка оригинала; центр обязан совпасть
    check(f"{tag}: центр выделения = центр объекта", err <= 2.0,
          f"промах {err:.2f} px (центр рамки {got_cx:.1f},{got_cy:.1f}, "
          f"объекта {want_cx:.1f},{want_cy:.1f})")
    # и размер: рамка чуть больше объекта (pad наружу), но не сильно
    got_w = bbox[2] - bbox[0]
    got_h = bbox[3] - bbox[1]
    check(f"{tag}: размер выделения = объект + поля",
          mw - 2 <= got_w <= mw + 2 * pad_expected * 1.3 + 4
          and mh - 2 <= got_h <= mh + 2 * pad_expected * 1.3 + 4,
          f"{got_w:.1f}x{got_h:.1f} против объекта {mw:.1f}x{mh:.1f}")

# POINT: точка на объекте
obj_cx, obj_cy = (587 + 925) / 2, (528 + 554) / 2
mx, my = model_coords(obj_cx, obj_cy, shot)
scene = build_scene(f"[POINT:{mx:.0f},{my:.0f}:кнопка]", (1568.0, 980.0))
prims = space.map_prims(scene.all_prims())
pts = [p for prim, _ in prims if getattr(prim, "role", "") == "point"
       for p in prim.pts if getattr(prim, "kind", "") == "dot"]
if pts:
    err = max(abs(pts[0][0] - obj_cx), abs(pts[0][1] - obj_cy))
    check("POINT: точка в центре объекта", err <= 2.0, f"промах {err:.2f} px")
else:
    check("POINT: точка построена", False)

print()
print("=== 2. обратный путь: клик по центру выделения попадает в окно ===")
for tag in ("FRAME", "RING", "TARGET"):
    obj_l, obj_t, obj_r, obj_b = 587.0, 528.0, 925.0, 554.0
    mx, my = model_coords(obj_l, obj_t, shot)
    mw_c = (obj_r - obj_l) * shot.capture_width / shot.width
    mh_c = (obj_b - obj_t) * shot.capture_height / shot.height
    scene = build_scene(f"[{tag}:{mx:.0f},{my:.0f},{mw_c:.0f},{mh_c:.0f}:ок]",
                        (1568.0, 980.0))
    prims = space.map_prims(scene.all_prims())
    bbox = selection_bbox(prims)
    back = logical_to_physical((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2,
                               screens=[screen1])
    hit = obj_l <= back.x() <= obj_r and obj_t <= back.y() <= obj_b
    check(f"{tag}: клик по центру → в объект", hit,
          f"клик ушёл в {back.x():.0f},{back.y():.0f}")

print()
print("=== 3. JS-фигуры (paper/sticky) в координатах снимка ===")
# бумага на месте объекта: её верхний угол должен лечь на объект
obj_l, obj_t = 700.0, 400.0
mx, my = model_coords(obj_l, obj_t, shot)
prog = f"""
paper({mx:.0f}, {my:.0f}, 500, 300, {{ title: 'схема' }});
say('вот схема');
"""
scene = build_scene(f"```js\n{prog}\n```", (1568.0, 980.0))
paper_piece = [p for p in scene.pieces if p.role == "paper"]
if paper_piece:
    prims = space.map_prims(scene.all_prims())
    bbox = scene_bbox([p for p, _ in prims
                       if getattr(p, "role", "") in ("paper", "board")])
    # paper(x, y) — верхний угол области письма; карта рисует окно С НАДСТРОЙКОЙ
    # (title bar сверху) — проверяем, что бумага перекрывает объект
    covers = (bbox[0] - 40 <= obj_l <= bbox[2] + 40
              and bbox[1] - 60 <= obj_t <= bbox[3] + 40)
    check("paper(): легла на заданное место", covers,
          f"бумага {bbox[0]:.0f},{bbox[1]:.0f}..{bbox[2]:.0f},{bbox[3]:.0f}, "
          f"объект в {obj_l:.0f},{obj_t:.0f}")
else:
    check("paper(): построена", False)

# sticky на объекте: (x, y) — ВЕРХНИЙ угол листка, листок повёрнут на -2°
mx, my = model_coords(900.0, 600.0, shot)
prog = f"sticky({mx:.0f}, {my:.0f}, 'заметка', 'mint');"
scene = build_scene(f"```js\n{prog}\n```", (1568.0, 980.0))
st = [p for p in scene.pieces if p.role == "sticky"]
if st:
    prims = space.map_prims(scene.all_prims())
    bbox = scene_bbox(prims)
    # листок 170x170 (в пикселях снимка) повёрнут на -2° вокруг центра:
    # после map_prims РАЗМЕР тоже масштабируется, центр = точка + 85·scale
    scale = space.size_scale()
    got = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    want = (900.0 + 85.0 * scale, 600.0 + 85.0 * scale)
    err = max(abs(got[0] - want[0]), abs(got[1] - want[1]))
    check("sticky(): центр листка на заданной точке+поллиста", err <= 6.0,
          f"центр {got[0]:.0f},{got[1]:.0f} против {want[0]:.0f},{want[1]:.0f} "
          f"(scale={scale:.3f}, габарит {bbox[0]:.0f},{bbox[1]:.0f}.."
          f"{bbox[2]:.0f},{bbox[3]:.0f})")
else:
    check("sticky(): построен", False)

print()
print("=== 4. экран с dpr=1.5: полный путь снимок → логические ===")
# физический 1920x1200, снимок 1568x980, экран: логический 1280x800 dpr 1.5
shot_hd = FakeShot(1, True, (0, 0), (1920, 1200), (1568, 980))
screen_hd = FakeScreen((0, 0, 1280, 800), 1.5)
space_hd = make_space(shot_hd, [screen_hd])
obj_l, obj_t, obj_r, obj_b = 800.0, 500.0, 1200.0, 590.0   # физические
mx, my = model_coords(obj_l, obj_t, shot_hd)
mw_c = (obj_r - obj_l) * shot_hd.capture_width / shot_hd.width
mh_c = (obj_b - obj_t) * shot_hd.capture_height / shot_hd.height
scene = build_scene(f"[FRAME:{mx:.0f},{my:.0f},{mw_c:.0f},{mh_c:.0f}:кнопка]",
                    (1568.0, 980.0))
prims = space_hd.map_prims(scene.all_prims())
bbox = selection_bbox(prims)
if bbox:
    want = ((obj_l + obj_r) / 2 / 1.5, (obj_t + obj_b) / 2 / 1.5)
    got = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    err = max(abs(got[0] - want[0]), abs(got[1] - want[1]))
    check("dpr=1.5: центр рамки = центр объекта (логические)", err <= 2.0,
          f"промах {err:.2f} px (рамка {got[0]:.1f},{got[1]:.1f}, "
          f"объект {want[0]:.1f},{want[1]:.1f})")
    # размер: объект в логических = физ./1.5 (+3 px поля снимка ×scale)
    want_w = (obj_r - obj_l) / 1.5
    got_w = bbox[2] - bbox[0]
    check("dpr=1.5: размер рамки правильный (логические)",
          abs(got_w - want_w) <= 6.0, f"{got_w:.1f} против {want_w:.1f}")
    # и обратный путь: клик по центру рамки в физические
    back = logical_to_physical(got[0], got[1], screens=[screen_hd])
    hit = obj_l <= back.x() <= obj_r and obj_t <= back.y() <= obj_b
    check("dpr=1.5: клик по центру → в объект", hit,
          f"клик ушёл в {back.x():.0f},{back.y():.0f} "
          f"(объект {obj_l:.0f},{obj_t:.0f}..{obj_r:.0f},{obj_b:.0f})")
else:
    check("dpr=1.5: рамка построена", False)

print()
print("=== 5. второй монитор (origin_x=-1920): полный путь ===")
shot2 = FakeShot(2, False, (-1920, 0), (1920, 1200), (1568, 980))
screen2 = FakeScreen((-1920, 0, 1920, 1200), 1.0)
space2 = make_space(shot2, [screen1, screen2])
# объект на втором мониторе: физ. -1200,300..-700,380
obj_l, obj_t, obj_r, obj_b = -1200.0, 300.0, -700.0, 380.0
mx, my = model_coords(obj_l - shot2.origin_x, obj_t - shot2.origin_y, shot2)
mw_c = (obj_r - obj_l) * shot2.capture_width / shot2.width
mh_c = (obj_b - obj_t) * shot2.capture_height / shot2.height
scene = build_scene(f"[FRAME:{mx:.0f},{my:.0f},{mw_c:.0f},{mh_c:.0f}:кнопка]",
                    (1568.0, 980.0))
prims = space2.map_prims(scene.all_prims())
bbox = selection_bbox(prims)
if bbox:
    want = ((obj_l + obj_r) / 2, (obj_t + obj_b) / 2)
    got = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    err = max(abs(got[0] - want[0]), abs(got[1] - want[1]))
    check("2-й монитор: центр рамки = центр объекта (логические)", err <= 2.0,
          f"промах {err:.2f} px (рамка {got[0]:.1f},{got[1]:.1f}, "
          f"объект {want[0]:.1f},{want[1]:.1f})")
    back = logical_to_physical(got[0], got[1], screens=[screen1, screen2])
    hit = obj_l <= back.x() <= obj_r and obj_t <= back.y() <= obj_b
    check("2-й монитор: клик по центру → в объект", hit,
          f"клик ушёл в {back.x():.0f},{back.y():.0f}")
else:
    check("2-й монитор: рамка построена", False)

print()
print("=== 6. объект у края и в углу экрана ===")
for name, (ol, ot, orr, ob) in {
    "у правого края": (1700.0, 500.0, 1915.0, 590.0),
    "в правом нижнем углу": (1700.0, 1100.0, 1915.0, 1195.0),
    "в левом верхнем углу": (5.0, 5.0, 300.0, 90.0),
}.items():
    mx, my = model_coords(ol, ot, shot)
    mw_c = (orr - ol) * shot.capture_width / shot.width
    mh_c = (ob - ot) * shot.capture_height / shot.height
    scene = build_scene(f"[FRAME:{mx:.0f},{my:.0f},{mw_c:.0f},{mh_c:.0f}:угол]",
                        (1568.0, 980.0))
    prims = space.map_prims(scene.all_prims())
    bbox = selection_bbox(prims)
    if bbox:
        want = ((ol + orr) / 2, (ot + ob) / 2)
        got = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
        err = max(abs(got[0] - want[0]), abs(got[1] - want[1]))
        check(f"{name}: центр выделения на объекте", err <= 3.0,
              f"промах {err:.2f} px")
        inside = bbox[0] >= -2 and bbox[1] >= -2 and bbox[2] <= 1922 \
            and bbox[3] <= 1202
        check(f"{name}: выделение не вылезло за экран", inside,
              f"{bbox[0]:.0f},{bbox[1]:.0f}..{bbox[2]:.0f},{bbox[3]:.0f}")
    else:
        check(f"{name}: рамка построена", False)

print()
print("=== 7. модель ответила в пикселях ИСХОДНОГО экрана (не снимка) ===")
# объект 1700,900..1900,990 физ.; модель называет эти числа как есть
scene = build_scene("[FRAME:1700,900,200,90:кнопка]", (1920.0, 1200.0))
# adapt_to — как это делает приложение (show_drawing): координаты исходного
# экрана распознаются и пересчитываются от него, а не от снимка
adapted = space.adapt_to(scene.all_prims())
prims = adapted.map_prims(scene.all_prims())
bbox = selection_bbox(prims)
if bbox:
    want = (1800.0, 945.0)
    got = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    err = max(abs(got[0] - want[0]), abs(got[1] - want[1]))
    check("raw-пиксели: adapt_to распознал и рамка на объекте", err <= 4.0,
          f"промах {err:.2f} px")
else:
    check("raw-пиксели: рамка построена", False)

print()
if fails:
    print(f"ИТОГ: {len(fails)} FAIL: {fails}")
    sys.exit(1)
print("ИТОГ: все проверки позиционирования PASS")
