"""3D-фигуры для скетч-слоя — 16 примитивов как в оригинальном ядре.

Оригинал (clicky-three-parts.js) строит формы three.js и рисует их на
Metal-стейдже: box, cyl, cone, tube, arrow, lathe, sphere, torus, capsule,
pipe, spring, gear, extrude, blob, poly, surface. Здесь те же формы на
CPU: каркасная (wireframe) генерация + перспективная проекция QPainter
через Scene3D. Стиль — «модельный» проволочный чертёж в цвете чернил,
который встаёт на сцену наброска и дышит вместе с ней.

Формат тега (аналог api.figure в оригинале):
  [FIGURE:x,y,scale:kind:опции]
  kind = box|cyl|cone|tube|arrow|lathe|sphere|torus|capsule|pipe|spring|
         gear|extrude|blob|poly|surface
  опции (k=v через запятую): r (радиус), h (высота), w (ширина), d (глубина),
  turn (поворот по вертикали, градусы), spin (вокруг оси, градусы),
  coils (витки пружины), teeth (зубья шестерни), points (точки blob/poly).

Пример: [FIGURE:400,300,1.2:box:w=160,h=90,d=90,turn=25]
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# Генераторы каркасов: каждая фигура -> список рёбер ((x,y,z),(x,y,z), ...)
# в «модельных» единицах, центр фигуры в (0,0,0), высота — по Y, «стоит»
# на плоскости y=0 (как в оригинале: most parts stand along y).
# ---------------------------------------------------------------------------


def _circle_points(radius: float, y: float, segments: int = 16,
                   phase: float = 0.0) -> list[tuple[float, float, float]]:
    return [(radius * math.cos(2 * math.pi * i / segments + phase), y,
             radius * math.sin(2 * math.pi * i / segments + phase))
            for i in range(segments)]


def _edges_ring(points: list) -> list:
    return [(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]


def _edges_between(low: list, high: list) -> list:
    return list(zip(low, high))


def _edges_skip(points: list, step: int) -> list:
    """Продольные линии через каждые step точек (не все — каркас читаемее)."""
    return [(points[i], points[i + step]) for i in range(0, len(points) - step, step)]


def box_wire(w: float = 100.0, h: float = 100.0, d: float = 100.0) -> list:
    hw, hh, hd = w / 2.0, h, d / 2.0
    top = [(-hw, hh, -hd), (hw, hh, -hd), (hw, hh, hd), (-hw, hh, hd)]
    bottom = [(-x, 0.0, -z) for x, _, z in top]
    edges = _edges_ring(top) + _edges_ring(bottom) + _edges_between(bottom, top)
    # средняя линия по высоте — «коробка» читается объёмнее
    mid = [(x * 1.0, hh / 2.0, z * 1.0) for x, _, z in top]
    return edges + _edges_ring(mid)


def cyl_wire(r: float = 50.0, h: float = 100.0) -> list:
    low = _circle_points(r, 0.0)
    high = _circle_points(r, h)
    return _edges_ring(low) + _edges_ring(high) + _edges_skip(low, 4) + \
        _edges_between(low, high)[::4]


def cone_wire(r: float = 60.0, h: float = 100.0) -> list:
    base = _circle_points(r, 0.0)
    apex = (0.0, h, 0.0)
    edges = _edges_ring(base)
    spokes = [(base[i], apex) for i in range(0, len(base), 4)]
    return edges + spokes


def tube_wire(r: float = 50.0, h: float = 100.0, r2: float | None = None) -> list:
    """Цилиндр-«труба» с внутренним кольцом сверху."""
    r2 = r2 if r2 is not None else r * 0.6
    outer_low = _circle_points(r, 0.0)
    outer_high = _circle_points(r, h)
    inner_top = _circle_points(r2, h)
    edges = (_edges_ring(outer_low) + _edges_ring(outer_high)
             + _edges_skip(outer_low, 4) + _edges_between(outer_low, outer_high)[::4])
    return edges + _edges_ring(inner_top)


def arrow_wire(r: float = 30.0, h: float = 140.0) -> list:
    """Стрелка вверх: стержень + конус наконечника (как в оригинале —
    «arrow» стреляет по своей оси Y)."""
    shaft_h = h * 0.62
    head_r = r * 1.35
    head_h = h * 0.38
    shaft_low = _circle_points(r * 0.45, 0.0, 12)
    shaft_high = _circle_points(r * 0.45, shaft_h, 12)
    head_base = _circle_points(head_r, shaft_h, 12)
    apex = (0.0, h, 0.0)
    edges = (_edges_ring(shaft_low) + _edges_ring(shaft_high)
             + _edges_between(shaft_low, shaft_high)[::4]
             + _edges_ring(head_base))
    return edges + [(head_base[i], apex) for i in range(0, len(head_base), 4)]


def lathe_wire(r: float = 60.0, h: float = 100.0) -> list:
    """Токарная деталь: вазообразный профиль (низ шире, горлышко уже)."""
    profile = [(r * 1.0, 0.0), (r * 1.15, h * 0.3), (r * 0.8, h * 0.65),
               (r * 0.95, h * 0.85), (r * 0.6, h)]
    edges = []
    for k in range(len(profile)):
        ring = _circle_points(profile[k][0], profile[k][1], 12)
        edges += _edges_ring(ring)
        if k + 1 < len(profile):
            next_ring = _circle_points(profile[k + 1][0], profile[k + 1][1], 12)
            edges += _edges_between(ring, next_ring)[::3]
    return edges


def sphere_wire(r: float = 55.0) -> list:
    """Сфера: 3 широты + 4 меридиана."""
    edges = []
    for lat_y, lat_r in ((0.5 + r, 0.0), (0.5 + r * 0.71, r * 0.71),
                         (0.5, r), (0.5 - r * 0.71, r * 0.71)):
        ring = _circle_points(lat_r, lat_y, 20)
        edges += _edges_ring(ring)
    for phase in (0.0, math.pi / 2.0):
        meridian = []
        for i in range(16):
            a = math.pi * i / 15.0
            meridian.append((r * math.sin(a) * math.cos(phase),
                             0.5 + r * math.cos(a),
                             r * math.sin(a) * math.sin(phase)))
        edges += [(meridian[i], meridian[i + 1]) for i in range(len(meridian) - 1)]
    return edges


def torus_wire(r: float = 55.0, tube: float = 18.0) -> list:
    edges = []
    for k in range(8):
        a = 2 * math.pi * k / 8
        cx, cz = r * math.cos(a), r * math.sin(a)
        ring = []
        for i in range(12):
            b = 2 * math.pi * i / 12
            # кольцо сечения в плоскости (радиус, вертикаль)
            ring.append((cx + tube * math.cos(b) * math.cos(a),
                         0.5 + r * 0.0 + tube * math.sin(b) + tube,
                         cz + tube * math.cos(b) * math.sin(a)))
        edges += _edges_ring(ring)
    # внешняя/внутренняя экваториальные линии
    for radius in (r + tube, r - tube):
        ring = _circle_points(radius, 0.5 + tube, 24)
        edges += _edges_ring(ring)
    return edges


def capsule_wire(r: float = 40.0, h: float = 100.0) -> list:
    """Капсула: цилиндр + полусферы сверху/снизу."""
    low = _circle_points(r, r, 16)
    high = _circle_points(r, h - r, 16)
    edges = (_edges_ring(low) + _edges_ring(high)
             + _edges_between(low, high)[::4])
    for top in (True, False):
        cap = []
        for i in range(8):
            a = math.pi * i / 7.0
            y = (h if top else 0.0) + (r * math.cos(a) if top else -r * math.cos(a))
            rr = r * math.sin(a)
            cap.append((rr, y, 0.0) if i in (0, 7) else (rr * math.cos(a * 0), y, rr))
        cap = [(r * math.sin(math.pi * i / 7.0),
                (h if top else 0.0) + (r * math.cos(math.pi * i / 7.0) if top
                                        else -r * math.cos(math.pi * i / 7.0)),
                0.0) for i in range(8)]
        edges += [(cap[i], cap[i + 1]) for i in range(7)]
    return edges


def pipe_wire(r: float = 50.0, h: float = 100.0) -> list:
    """Труба с коленом: вертикальный участок + отгиб (L-образно)."""
    bend = h * 0.5
    a = _circle_points(r, 0.0)
    b = _circle_points(r, bend)
    c = [(b[i][0] + bend, bend, b[i][2]) for i in range(len(b))]
    return (_edges_ring(a) + _edges_ring(b) + _edges_between(a, b)[::4]
            + _edges_ring(c) + _edges_between(b, c)[::4])


def spring_wire(r: float = 40.0, h: float = 120.0, coils: int = 6) -> list:
    points = []
    n = coils * 16
    for i in range(n + 1):
        t = i / n
        a = 2 * math.pi * coils * t
        points.append((r * math.cos(a), h * t, r * math.sin(a)))
    return [(points[i], points[i + 1]) for i in range(n)]


def gear_wire(r: float = 60.0, h: float = 22.0, teeth: int = 12) -> list:
    """Шестерня: два зубчатых кольца + спицы (стоит ребром, ось Y —
    толщина)."""
    def tooth_ring(radius: float, y: float) -> list:
        pts = []
        for i in range(teeth * 2):
            a = 2 * math.pi * i / (teeth * 2)
            rr = radius * (1.0 if i % 2 == 0 else 0.82)
            pts.append((rr * math.cos(a), y, rr * math.sin(a)))
        return pts

    top = tooth_ring(r, h)
    bottom = tooth_ring(r, 0.0)
    edges = _edges_ring(top) + _edges_ring(bottom)
    edges += _edges_between(bottom, top)[::3]
    hub_top = _circle_points(r * 0.25, h, 10)
    hub_bottom = _circle_points(r * 0.25, 0.0, 10)
    return edges + _edges_ring(hub_top) + _edges_ring(hub_bottom) + \
        _edges_between(hub_bottom, hub_top)[::3]


def extrude_wire(w: float = 100.0, h: float = 100.0, d: float = 30.0) -> list:
    """Вытянутая звезда/скоба: контур + его копия «в глубину»."""
    def star(scale: float, depth: float) -> list:
        pts = []
        for i in range(10):
            a = math.pi * i / 5.0 - math.pi / 2.0
            rr = scale * (1.0 if i % 2 == 0 else 0.55)
            pts.append((rr * math.cos(a) * 1.3, h / 2.0 + rr * math.sin(a), depth))
        return pts
    front = star(w / 2.0, d / 2.0)
    back = star(w / 2.0, -d / 2.0)
    return _edges_ring(front) + _edges_ring(back) + _edges_between(front, back)[::2]


def blob_wire(r: float = 55.0) -> list:
    """Неровный шар: сфера с шумом радиуса (детерминированный «шум»)."""
    edges = []
    for lat in (0.25, 0.5, 0.75):
        ring = []
        y = r * math.cos(math.pi * lat)
        lat_r = r * math.sin(math.pi * lat)
        for i in range(16):
            a = 2 * math.pi * i / 16
            wobble = 1.0 + 0.18 * math.sin(i * 2.4 + lat * 9.0)
            ring.append((lat_r * wobble * math.cos(a),
                         0.5 + r + y, lat_r * wobble * math.sin(a)))
        edges += _edges_ring(ring)
    top = (0.0, 0.5 + 2 * r, 0.0)
    bottom = (0.0, 0.5, 0.0)
    for i in range(0, 16, 4):
        a = 2 * math.pi * i / 16
        edges.append((top, (r * 1.1 * math.sin(math.pi * 0.25) * math.cos(a),
                             0.5 + r + r * math.cos(math.pi * 0.25),
                             r * 1.1 * math.sin(math.pi * 0.25) * math.sin(a))))
    return edges


def poly_wire(r: float = 60.0, points: int = 6) -> list:
    """Призма: многоугольник + его копия сверху."""
    n = max(3, min(12, points))
    low = [(r * math.cos(2 * math.pi * i / n), 0.0, r * math.sin(2 * math.pi * i / n))
           for i in range(n)]
    high = [(x, r * 1.2, z) for x, _, z in low]
    return _edges_ring(low) + _edges_ring(high) + _edges_between(low, high)


def surface_wire(w: float = 120.0, d: float = 120.0) -> list:
    """Волнистая поверхность (сетка из синусов)."""
    lines = []
    n = 8
    for i in range(n + 1):
        t = i / n
        row = []
        for j in range(n + 1):
            s = j / n
            row.append((w * (s - 0.5),
                        0.5 + 18.0 * math.sin(3.0 * s * math.pi) * math.cos(3.0 * t * math.pi),
                        d * (t - 0.5)))
        lines += [(row[j], row[j + 1]) for j in range(n)]
    for j in range(n + 1):
        col = []
        for i in range(n + 1):
            t = i / n
            s = j / n
            col.append((w * (s - 0.5),
                        0.5 + 18.0 * math.sin(3.0 * s * math.pi) * math.cos(3.0 * t * math.pi),
                        d * (t - 0.5)))
        lines += [(col[i], col[i + 1]) for i in range(n)]
    return lines


# ---------------------------------------------------------------------------


WIREFRAMES = {
    "box": box_wire, "cyl": cyl_wire, "cone": cone_wire, "tube": tube_wire,
    "arrow": arrow_wire, "lathe": lathe_wire, "sphere": sphere_wire,
    "torus": torus_wire, "capsule": capsule_wire, "pipe": pipe_wire,
    "spring": spring_wire, "gear": gear_wire, "extrude": extrude_wire,
    "blob": blob_wire, "poly": poly_wire, "surface": surface_wire,
}

FIGURE_KINDS = sorted(WIREFRAMES)


def _number(text: str, default: float) -> float:
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return default


def figure_wire(kind: str, options: dict) -> list:
    """Каркас фигуры по имени и опциям (r/h/w/d/turn/и т.д.)."""
    maker = WIREFRAMES.get((kind or "").strip().lower())
    if maker is None:
        return []
    opts = {k: _number(v, 0.0) for k, v in options.items()}
    r = opts.get("r", 0.0) or 55.0
    h = opts.get("h", 0.0) or 100.0
    w = opts.get("w", 0.0) or 110.0
    d = opts.get("d", 0.0)
    points = int(opts.get("points", 0.0) or 6)
    coils = int(opts.get("coils", 0.0) or 6)
    teeth = int(opts.get("teeth", 0.0) or 12)
    if kind == "box":
        return box_wire(w, h, d or w)
    if kind == "cyl":
        return cyl_wire(r, h)
    if kind == "cone":
        return cone_wire(r, h)
    if kind == "tube":
        return tube_wire(r, h, r * 0.6 if d else None)
    if kind == "arrow":
        return arrow_wire(r * 0.6, h)
    if kind == "lathe":
        return lathe_wire(r, h)
    if kind == "sphere":
        return sphere_wire(r)
    if kind == "torus":
        return torus_wire(r, r * 0.32)
    if kind == "capsule":
        return capsule_wire(r * 0.7, h)
    if kind == "pipe":
        return pipe_wire(r, h)
    if kind == "spring":
        return spring_wire(r * 0.6, h, max(3, min(12, coils)))
    if kind == "gear":
        return gear_wire(r, max(14.0, h * 0.22), max(6, min(24, teeth)))
    if kind == "extrude":
        return extrude_wire(w, h, d or w * 0.3)
    if kind == "blob":
        return blob_wire(r)
    if kind == "poly":
        return poly_wire(r, points)
    if kind == "surface":
        return surface_wire(w, d or w)
    return []


def rotate_edges(edges: list, turn_deg: float, spin_deg: float) -> list:
    """Поворот каркаса: turn — вокруг X (наклон к зрителю), spin — вокруг Y."""
    if not turn_deg and not spin_deg:
        return edges
    turn = math.radians(turn_deg)
    spin = math.radians(spin_deg)
    ct, st = math.cos(turn), math.sin(turn)
    cs, ss = math.cos(spin), math.sin(spin)

    def rot(p):
        x, y, z = p
        # вокруг Y (spin)
        x1, z1 = x * cs + z * ss, -x * ss + z * cs
        # вокруг X (turn)
        y2, z2 = y * ct - z1 * st, y * st + z1 * ct
        return (x1, y2, z2)

    return [(rot(a), rot(b)) for a, b in edges]


def edges_bounds(edges: list) -> tuple[float, float, float, float]:
    """2D-габариты каркаса (для рамки фигуры)."""
    if not edges:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for edge in edges for p in edge]
    ys = [p[1] for edge in edges for p in edge]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    return (x0, y0, x1 - x0, y1 - y0)
