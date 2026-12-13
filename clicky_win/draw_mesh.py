"""3D-ядро рисунка: сплошные освещённые тела, как в оригинале.

Порт clicky-three-parts.js (рецепты → three.js-геометрия → Metal) на
Python: каждая часть строится сеткой треугольников с нормалями,
проецируется камерой stage3d (tilt 15°, fov 35°, медленный поворот) и
рисуется QPainter'ом с диффузным светом + бликом. Никаких каркасов:
в оригинале figure() — это настоящий 3D со студийным освещением.

Единицы — мировые (как в рецептах оригинала: r=0.5, h=1 по умолчанию);
камера кадрирует объект по габаритам сцены.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# --------------------------------------------------------------------- vec3

def v3(value, default=(0.0, 0.0, 0.0)):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return (float(value[0]), float(value[1]), float(value[2]))
        except (TypeError, ValueError):
            return default
    return default


def add3(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul3(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def dot3(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm3(a):
    length = math.sqrt(dot3(a, a)) or 1.0
    return (a[0] / length, a[1] / length, a[2] / length)


def axis_vector(axis):
    """'x' | '-z' | [x, y, z] → единичный вектор (как axis3() в оригинале)."""
    if isinstance(axis, str):
        text = axis.strip().lower()
        if len(text) <= 2 and text.lstrip("-") in ("x", "y", "z"):
            sign = -1.0 if text.startswith("-") else 1.0
            name = text.lstrip("-")
            vec = [0.0, 0.0, 0.0]
            vec["xyz".index(name)] = sign
            return tuple(vec)
    return None


# --------------------------------------------------------------------- mesh

@dataclass
class Mesh:
    """Сетка треугольников: вершины (x, y, z) и индексы (a, b, c)."""

    positions: list[tuple[float, float, float]] = field(default_factory=list)
    triangles: list[tuple[int, int, int]] = field(default_factory=list)
    normals: list[tuple[float, float, float]] = field(default_factory=list)

    MAX_VERTICES = 120000          # как MAX_VERTICES в clicky-three-parts.js

    def add(self, p: tuple[float, float, float]) -> int:
        self.positions.append(p)
        if len(self.positions) > Mesh.MAX_VERTICES:
            raise MemoryError("слишком много вершин в 3D-части")
        return len(self.positions) - 1

    def tri(self, a: int, b: int, c: int) -> None:
        self.triangles.append((a, b, c))

    def compute_normals(self) -> None:
        """Нормали по вершинам: усреднённые нормали граней (computeVertexNormals)."""
        acc = [(0.0, 0.0, 0.0)] * len(self.positions)
        for a, b, c in self.triangles:
            pa, pb, pc = self.positions[a], self.positions[b], self.positions[c]
            n = cross3(sub3(pb, pa), sub3(pc, pa))
            for i in (a, b, c):
                acc[i] = add3(acc[i], n)
        self.normals = [norm3(n) for n in acc]

    def transformed(self, pos=(0, 0, 0), rot=(0, 0, 0), scale=1.0,
                    axis=None) -> "Mesh":
        """Повёрнутая/сдвинутая копия (поворот XYZ в градусах, как three.js)."""
        out = Mesh()
        rx, ry, rz = (math.radians(rot[0]), math.radians(rot[1]),
                      math.radians(rot[2]))
        cos_x, sin_x = math.cos(rx), math.sin(rx)
        cos_y, sin_y = math.cos(ry), math.sin(ry)
        cos_z, sin_z = math.cos(rz), math.sin(rz)
        # поворот к оси: quarter turn из axis в +Y (натуральная ось большинства частей)
        turn = None
        if axis is not None:
            target = axis if isinstance(axis, (list, tuple)) else axis_vector(axis)
            if target:
                target = norm3(target)
                if abs(dot3(target, (0.0, 1.0, 0.0))) < 0.999:
                    turn = quat_between((0.0, 1.0, 0.0), target)
        for p in self.positions:
            q = (p[0] * scale, p[1] * scale, p[2] * scale)
            if turn is not None:
                q = quat_apply(turn, q)
            # Rx · Ry · Rz (Euler 'XYZ' в three.js)
            q = (q[0] * cos_y + q[2] * sin_y,
                 q[1],
                 -q[0] * sin_y + q[2] * cos_y)
            q = (q[0],
                 q[1] * cos_x - q[2] * sin_x,
                 q[1] * sin_x + q[2] * cos_x)
            q = (q[0] * cos_z - q[1] * sin_z,
                 q[0] * sin_z + q[1] * cos_z,
                 q[2])
            out.positions.append(add3(q, pos))
        out.triangles = list(self.triangles)
        out.compute_normals()
        return out


def quat_between(a, b):
    """Кватернион из единичного a в единичный b (setFromUnitVectors)."""
    c = cross3(a, b)
    d = dot3(a, b)
    if abs(d + 1.0) < 1e-9:
        # противоположные векторы: любой перпендикуляр
        perp = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 0.0, 1.0)
        axis = norm3(cross3(a, perp))
        return (axis[0], axis[1], axis[2], 0.0)
    return (c[0], c[1], c[2], 1.0 + d)


def quat_apply(q, v):
    """Поворот вектора кватернионом (x, y, z, w)."""
    x, y, z, w = q
    qv = (x, y, z)
    uv = cross3(qv, v)
    uuv = cross3(qv, uv)
    return add3(v, add3(mul3(uv, 2.0 * w), mul3(uuv, 2.0)))


# ------------------------------------------------------------------ recipes

def _num(value, default):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _pos(value, default):
    result = _num(value, default)
    return max(1e-4, result)


def _clamp(value, low, high):
    return max(low, min(high, value))


def _lathe(profile: list[tuple[float, float]], segments: int,
           arc: float = 360.0) -> Mesh:
    """Тело вращения: профиль [[r, y], ...] вокруг оси Y (LatheGeometry)."""
    mesh = Mesh()
    seg = max(8, min(128, int(segments)))
    total = _clamp(arc, 1.0, 360.0) * math.pi / 180.0
    points = profile or [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    points = points[:400]
    for i in range(seg + 1):
        angle = total * i / seg
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        for r, y in points:
            if r < 0:
                r = 0.0
            mesh.positions.append((r * cos_a, y, r * sin_a))
    row = len(points)
    for i in range(seg):
        for j in range(row - 1):
            a = i * row + j
            mesh.triangles.append((a, a + row, a + 1))
            mesh.triangles.append((a + 1, a + row, a + row + 1))
    mesh.compute_normals()
    return mesh


def _round_rect_mesh(w: float, h: float, d: float, r: float,
                     steps: int = 3) -> Mesh:
    """Скруглённый брусок (RoundedBoxGeometry), r — радиус фаски."""
    mesh = Mesh()
    r = min(r, w * 0.45, h * 0.45, d * 0.45)
    if r <= 0.0005:
        return box_mesh(w, h, d)
    # сэмплируем поверхность сферы-«скругления»: сетка (u, v) на каждой грани
    # проще: пересечение трёх сдвинутых боксов + соединение — но честный способ:
    # сэмплируем суперэллипсоид, близкий к RoundedBox
    for i in range(steps + 1):
        u = i / steps
        for j in range(steps + 1):
            v = j / steps
            mesh.positions.append(_round_box_point(w, h, d, r, u, v, 0.0))
    # соединяем в сетку (упрощённо: полоса треугольников)
    for i in range(steps):
        for j in range(steps):
            a = i * (steps + 1) + j
            mesh.triangles.append((a, a + steps + 1, a + 1))
            mesh.triangles.append((a + 1, a + steps + 1, a + steps + 2))
    mesh.compute_normals()
    return mesh


def _round_box_point(w: float, h: float, d: float, r: float,
                     u: float, v: float, unused: float) -> tuple[float, float, float]:
    """Точка на поверхности скруглённого бруска (параметризация по сфере)."""
    # нормализуем в сферические координаты
    theta = u * math.pi * 2.0
    phi = v * math.pi
    sx = math.sin(phi) * math.cos(theta)
    sy = math.cos(phi)
    sz = math.sin(phi) * math.sin(theta)
    # «раздуваем» к скруглённому параллелепипеду
    kx = w / 2.0 - r
    ky = h / 2.0 - r
    kz = d / 2.0 - r
    nx = sx * kx + math.copysign(r, sx) if kx > 0 else sx * w / 2.0
    ny = sy * ky + math.copysign(r, sy) if ky > 0 else sy * h / 2.0
    nz = sz * kz + math.copysign(r, sz) if kz > 0 else sz * d / 2.0
    return (nx, ny, nz)


def box_mesh(w: float = 1.0, h: float = 1.0, d: float = 1.0) -> Mesh:
    mesh = Mesh()
    hw, hh, hd = w / 2.0, h / 2.0, d / 2.0
    corners = [(-hw, -hh, -hd), (hw, -hh, -hd), (hw, hh, -hd), (-hw, hh, -hd),
               (-hw, -hh, hd), (hw, -hh, hd), (hw, hh, hd), (-hw, hh, hd)]
    for c in corners:
        mesh.add(c)
    faces = [(0, 1, 2, 3, (0, 0, -1)), (5, 4, 7, 6, (0, 0, 1)),
             (4, 0, 3, 7, (-1, 0, 0)), (1, 5, 6, 2, (1, 0, 0)),
             (3, 2, 6, 7, (0, 1, 0)), (4, 5, 1, 0, (0, -1, 0))]
    for a, b, c, dd, _n in faces:
        mesh.triangles.append((a, b, c))
        mesh.triangles.append((a, c, dd))
    mesh.compute_normals()
    return mesh


def sphere_mesh(r: float, seg: int = 24, dome: bool = False) -> Mesh:
    mesh = Mesh()
    rows = max(6, seg * 2 // 3)
    phi_max = math.pi / 2.0 if dome else math.pi
    for j in range(rows + 1):
        phi = phi_max * j / rows
        for i in range(seg + 1):
            theta = math.pi * 2.0 * i / seg
            mesh.positions.append((r * math.sin(phi) * math.cos(theta),
                                   r * math.cos(phi),
                                   r * math.sin(phi) * math.sin(theta)))
    for j in range(rows):
        for i in range(seg):
            a = j * (seg + 1) + i
            mesh.triangles.append((a, a + seg + 1, a + 1))
            mesh.triangles.append((a + 1, a + seg + 1, a + seg + 2))
    mesh.compute_normals()
    return mesh


def cyl_mesh(r: float, h: float, top: float | None = None,
             seg: int = 32, arc: float = 360.0, open_: bool = False) -> Mesh:
    """Цилиндр/конус/усечённый конус (top=0 — конус)."""
    if top is None:
        top = r
    mesh = Mesh()
    total = _clamp(arc, 1.0, 360.0) * math.pi / 180.0
    for i in range(seg + 1):
        angle = total * i / seg
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        mesh.positions.append((top * cos_a, h / 2.0, top * sin_a))
        mesh.positions.append((r * cos_a, -h / 2.0, r * sin_a))
    for i in range(seg):
        a = i * 2
        mesh.triangles.append((a, a + 2, a + 1))
        mesh.triangles.append((a + 1, a + 2, a + 3))
    if not open_:
        if top > 0.0005:
            top_center = mesh.add((0.0, h / 2.0, 0.0))
            for i in range(seg):
                a = i * 2
                mesh.triangles.append((top_center, a + 2, a))
        if r > 0.0005:
            bottom_center = mesh.add((0.0, -h / 2.0, 0.0))
            for i in range(seg):
                a = i * 2
                mesh.triangles.append((bottom_center, a + 1, a + 3))
    mesh.compute_normals()
    return mesh


def torus_mesh(r: float, tube: float, seg: int = 32, ring: int = 48) -> Mesh:
    mesh = Mesh()
    for j in range(ring + 1):
        theta = math.pi * 2.0 * j / ring
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        for i in range(seg + 1):
            phi = math.pi * 2.0 * i / seg
            rr = r + tube * math.cos(phi)
            mesh.positions.append((rr * cos_t, tube * math.sin(phi),
                                   rr * sin_t))
    for j in range(ring):
        for i in range(seg):
            a = j * (seg + 1) + i
            mesh.triangles.append((a, a + seg + 1, a + 1))
            mesh.triangles.append((a + 1, a + seg + 1, a + seg + 2))
    mesh.compute_normals()
    return mesh


def capsule_mesh(r: float, h: float, seg: int = 24) -> Mesh:
    """Капсула: цилиндр + полусферы (CapsuleGeometry)."""
    body = max(0.0, h)
    mesh = Mesh()
    rows = max(6, seg // 2)
    # верхняя полусфера + бок + нижняя
    for j in range(rows * 2 + 1):
        t = j / (rows * 2)
        phi = t * math.pi
        y = r * math.cos(phi)
        if y > 0:
            y = body / 2.0 + y
        else:
            y = -body / 2.0 + y
        rr = r * math.sin(phi)
        for i in range(seg + 1):
            theta = math.pi * 2.0 * i / seg
            mesh.positions.append((rr * math.cos(theta), y,
                                   rr * math.sin(theta)))
    for j in range(rows * 2):
        for i in range(seg):
            a = j * (seg + 1) + i
            mesh.triangles.append((a, a + seg + 1, a + 1))
            mesh.triangles.append((a + 1, a + seg + 1, a + seg + 2))
    mesh.compute_normals()
    return mesh


def tube_mesh(points: list[tuple[float, float, float]], r: float,
              seg: int = 12) -> Mesh:
    """Труба вдоль кривой через точки (TubeGeometry по Catmull-Rom)."""
    pts = [p for p in points if p][:200]
    if len(pts) < 2:
        pts = [(0, 0, 0), (0, 1, 0)]
    curve = catmull_rom(pts, max(16, min(400, len(pts) * 24)))
    mesh = Mesh()
    # «рамки» вдоль кривой
    frames = []
    for i, p in enumerate(curve):
        tangent = norm3(sub3(curve[min(i + 1, len(curve) - 1)],
                             curve[max(i - 1, 0)]))
        ref = (0.0, 0.0, 1.0) if abs(tangent[1]) > 0.9 else (0.0, 1.0, 0.0)
        normal = norm3(cross3(ref, tangent))
        binormal = norm3(cross3(tangent, normal))
        frames.append((p, tangent, normal, binormal))
    for p, _t, n, b in frames:
        for k in range(seg + 1):
            angle = math.pi * 2.0 * k / seg
            offset = add3(mul3(n, math.cos(angle) * r),
                          mul3(b, math.sin(angle) * r))
            mesh.positions.append(add3(p, offset))
    for i in range(len(frames) - 1):
        for k in range(seg):
            a = i * (seg + 1) + k
            mesh.triangles.append((a, a + seg + 1, a + 1))
            mesh.triangles.append((a + 1, a + seg + 1, a + seg + 2))
    mesh.compute_normals()
    return mesh


def arrow_mesh(points: list[tuple[float, float, float]], r: float = 0.04,
               head: float | None = None, head_r: float | None = None) -> Mesh:
    """Стрелка потока: труба по точкам + конус на конце (arrow в оригинале)."""
    pts = [p for p in points if p][:200]
    if len(pts) < 2:
        pts = [(0, 0, 0), (1, 0, 0)]
    length = polyline_length(pts)
    if head is None:
        head = r * 5.0
    head = min(head, length * 0.6)
    if head_r is None:
        head_r = r * 2.6
    shaft_pts = trim_polyline(pts, length - head)
    mesh = tube_mesh(shaft_pts, r)
    # конус на конце
    tip = pts[-1]
    base = shaft_pts[-1] if shaft_pts else pts[0]
    direction = norm3(sub3(tip, base))
    cone = cyl_mesh(head_r, head, top=0.0001)
    quat = quat_between((0.0, 1.0, 0.0), direction)
    out = Mesh()
    for p in cone.positions:
        out.positions.append(quat_apply(quat, (p[0], p[1] - head / 2.0, p[2])))
    base_index = len(out.positions)
    for p in mesh.positions:
        out.positions.append(p)
    out.triangles = list(cone.triangles)
    for a, b, c in mesh.triangles:
        out.triangles.append((base_index + a, base_index + b, base_index + c))
    out.compute_normals()
    return out


def polyline_length(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def trim_polyline(pts, keep: float):
    if keep <= 0:
        return [pts[0]]
    out = [pts[0]]
    left = keep
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if seg <= left:
            out.append(pts[i + 1])
            left -= seg
        else:
            t = left / seg if seg > 0 else 0.0
            out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t,
                        pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t,
                        pts[i][2] + (pts[i + 1][2] - pts[i][2]) * t))
            break
    return out


def catmull_rom(points, samples: int):
    if len(points) < 2:
        return list(points)
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(samples // max(1, len(points) - 1)):
            t = s / max(1, samples // max(1, len(points) - 1))
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
                0.5 * ((2 * p1[2]) + (-p0[2] + p2[2]) * t +
                       (2 * p0[2] - 5 * p1[2] + 4 * p2[2] - p3[2]) * t2 +
                       (-p0[2] + 3 * p1[2] - 3 * p2[2] + p3[2]) * t3),
            ))
    out.append(points[-1])
    return out


def spring_mesh(r: float, h: float, coils: float, wire: float = 0.06) -> Mesh:
    """Пружина: трубка по спирали (Helix в оригинале)."""
    coils = _clamp(coils, 0.25, 60.0)
    points = []
    steps = int(_clamp(coils * 40, 16, 600))
    for i in range(steps + 1):
        t = i / steps
        a = t * coils * math.pi * 2.0
        points.append((r * math.cos(a), -h / 2.0 + h * t, r * math.sin(a)))
    return tube_mesh(points, wire, seg=10)


def gear_mesh(r: float, teeth: int, w: float, tooth: float,
              hole: float = 0.0) -> Mesh:
    """Шестерня в плоскости xy, ось вдоль z (ExtrudeGeometry в оригинале)."""
    teeth = _clamp(int(teeth), 6, 200)
    tooth = _clamp(tooth, r * 0.02, r * 0.5)
    mesh = Mesh()
    ring = teeth * 4
    for side in (1.0, -1.0):
        z = w / 2.0 * side
        for i in range(ring):
            a = (i / ring) * math.pi * 2.0
            rr = r if i % 4 < 2 else r - tooth
            mesh.positions.append((rr * math.cos(a), rr * math.sin(a), z))
    # боковые стенки
    for i in range(ring):
        a = (i / ring) * math.pi * 2.0
        rr = r if i % 4 < 2 else r - tooth
        mesh.positions.append((rr * math.cos(a), rr * math.sin(a), -w / 2.0))
        mesh.positions.append((rr * math.cos(a), rr * math.sin(a), w / 2.0))
    # крышки
    top_start = 0
    bottom_start = ring
    for i in range(ring):
        j = (i + 1) % ring
        mesh.triangles.append((top_start + i, top_start + j, bottom_start + j))
        mesh.triangles.append((top_start + i, bottom_start + j, bottom_start + i))
    # стенки
    wall_start = ring * 2
    for i in range(ring):
        j = (i + 1) % ring
        a0 = wall_start + i * 2
        a1 = wall_start + j * 2
        mesh.triangles.append((a0, a1, a0 + 1))
        mesh.triangles.append((a0 + 1, a1, a1 + 1))
    mesh.compute_normals()
    return mesh


def lathe_mesh(profile: list, seg: int = 48, axis=None) -> Mesh:
    pts = []
    for p in profile or []:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            try:
                pts.append((max(0.0, float(p[0])), float(p[1])))
            except (TypeError, ValueError):
                continue
    return _lathe(pts or [(0, 0), (1, 0), (1, 1), (0, 1)], seg)


# ------------------------------------------------------------------ build

def build_part(kind: str, params: dict) -> Mesh:
    """Построить часть по рецепту (как clickyThreeBuild в оригинале)."""
    kind = "cyl" if kind == "cylinder" else kind
    if kind == "box":
        size = params.get("size") or [params.get("w", 1), params.get("h", 1),
                                      params.get("d", 1)]
        w = _pos(size[0] if len(size) > 0 else 1, 1)
        h = _pos(size[1] if len(size) > 1 else 1, 1)
        d = _pos(size[2] if len(size) > 2 else 1, 1)
        r = _num(params.get("r", params.get("bevel", 0)), 0)
        if r > 0.0005:
            return _round_rect_mesh(w, h, d, min(r, min(w, h, d) * 0.45))
        return box_mesh(w, h, d)
    if kind == "cyl":
        r = _pos(params.get("r"), 0.5)
        top = max(0.0, _num(params.get("top", r), r))
        h = _pos(params.get("h"), 1.0)
        return cyl_mesh(r, h, top=top,
                        seg=_clamp(int(_num(params.get("seg"), 32)), 3, 128),
                        arc=_num(params.get("arc"), 360.0),
                        open_=params.get("open") is True)
    if kind == "cone":
        return cyl_mesh(_pos(params.get("r"), 0.5), _pos(params.get("h"), 1),
                        top=0.0001)
    if kind == "tube":
        r = _pos(params.get("r"), 1.0)
        inner = _clamp(_num(params.get("inner", r * 0.8), r * 0.8), 0,
                       r * 0.999)
        h = _pos(params.get("h"), 1.0)
        # кольцевой профиль
        profile = [(inner, -h / 2), (r, -h / 2), (r, h / 2), (inner, h / 2),
                   (inner, -h / 2)]
        return _lathe(profile, 48)
    if kind == "arrow":
        pts = [v3(p) for p in (params.get("points") or []) if v3(p)]
        return arrow_mesh(pts, _pos(params.get("r"), 0.04),
                          _num(params.get("head"), None) if params.get("head") is not None else None,
                          _num(params.get("headR"), None) if params.get("headR") is not None else None)
    if kind == "lathe":
        return lathe_mesh(params.get("profile") or [], 48)
    if kind == "sphere":
        return sphere_mesh(_pos(params.get("r"), 0.5), seg=24,
                           dome=params.get("dome") is True)
    if kind == "torus":
        # тор лежит плоско, отверстие вдоль Y (как в оригинале)
        mesh = torus_mesh(_pos(params.get("r"), 1.0),
                          _pos(params.get("tube"), 0.2))
        quat = quat_between((0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
        out = Mesh()
        for p in mesh.positions:
            out.positions.append(quat_apply(quat, p))
        out.triangles = list(mesh.triangles)
        out.compute_normals()
        return out
    if kind == "capsule":
        return capsule_mesh(_pos(params.get("r"), 0.3),
                            max(0.0, _num(params.get("h"), 1)))
    if kind == "pipe":
        pts = [v3(p) for p in (params.get("points") or []) if v3(p)]
        return tube_mesh(pts, _pos(params.get("r"), 0.1))
    if kind == "spring":
        return spring_mesh(_pos(params.get("r"), 0.5),
                           _pos(params.get("h"), 2.0),
                           _num(params.get("coils"), 8),
                           _pos(params.get("wire"), 0.06))
    if kind == "gear":
        r = _pos(params.get("r"), 1.0)
        return gear_mesh(r, _num(params.get("teeth"), 16),
                         _pos(params.get("w"), 0.3),
                         _clamp(_num(params.get("tooth", r * 0.14), r * 0.14),
                                r * 0.02, r * 0.5),
                         _num(params.get("hole"), 0))
    if kind == "extrude":
        # плоская форма с глубиной (shape/holes)
        return _extrude_mesh(params)
    if kind == "blob":
        return blob_mesh(params)
    if kind == "poly":
        return _poly_mesh(params)
    if kind == "surface":
        return _surface_mesh(params)
    # неизвестный вид — маленький бокс, чтобы не падать (как warn в оригинале)
    return box_mesh(1, 1, 1)


# ------------------------------------------------------------------- blob

def blob_mesh(params: dict) -> Mesh:
    """Органический ком — как blob() в clicky-three-parts.js.

    Даны balls ([x, y, z, r]) и sticks ([x1,y1,z1,x2,y2,z2,r,r2]) — это
    они, плавно слитые (метаболы: smooth union полей расстояний, сетка
    surface nets). Без них — icosphere с буграми (seed/lumps/squash),
    НЕ ровный шар: «лягушка» из ровных сфер и была бубликом.
    """
    balls = _blob_balls(params)
    sticks = _blob_sticks(params)
    if balls or sticks:
        mesh = _soft_shape(balls, sticks, params)
        if mesh is not None and mesh.positions:
            return mesh
    # одиночный ком: органический icosphere (как blob() без balls/sticks)
    return _lumpy_sphere(params)


def _blob_balls(params: dict) -> list[tuple[float, float, float, float]]:
    out = []
    for b in (params.get("balls") or [])[:64]:
        if isinstance(b, (list, tuple)) and len(b) >= 4:
            try:
                x, y, z, r = float(b[0]), float(b[1]), float(b[2]), float(b[3])
            except (TypeError, ValueError):
                continue
            if r > 0:
                out.append((x, y, z, r))
        elif isinstance(b, dict):
            at = b.get("at") or (0, 0, 0)
            if isinstance(at, (list, tuple)) and len(at) >= 3:
                try:
                    out.append((float(at[0]), float(at[1]), float(at[2]),
                                _pos(b.get("r"), 0.5)))
                except (TypeError, ValueError):
                    continue
    return out


def _blob_sticks(params: dict) -> list[tuple]:
    """[x1,y1,z1,x2,y2,z2,r,r2] | {from, to, r, r2} → кортеж примитива."""
    out = []
    for s in (params.get("sticks") or [])[:64]:
        if isinstance(s, (list, tuple)) and len(s) >= 7 \
                and isinstance(s[0], (int, float)):
            try:
                values = [float(v) for v in s[:8]]
            except (TypeError, ValueError):
                continue
            if len(values) < 8:
                values.append(values[6])
            out.append(tuple(values))
        elif isinstance(s, dict):
            a, b = s.get("from"), s.get("to")
            if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) \
                    and len(a) >= 3 and len(b) >= 3:
                try:
                    r = _pos(s.get("r"), 0.2)
                    r2 = _pos(s.get("r2"), r)
                    out.append((float(a[0]), float(a[1]), float(a[2]),
                                float(b[0]), float(b[1]), float(b[2]), r, r2))
                except (TypeError, ValueError):
                    continue
    return out


def _soft_shape(balls, sticks, params: dict):
    """Метаболы: smooth union полей расстояний, изолиния surface nets.

    Как softShape() в оригинале (smin, «Blender's metaballs»), только проще:
    равномерная сетка вокруг всех примитивов (без иерархических блоков —
    примитивов максимум 128, а не тысячи).
    """
    prims = []  # (kind, a, d, inv_dd, r1, r2)
    for x, y, z, r in balls:
        prims.append((0, (x, y, z), (0.0, 0.0, 0.0), 0.0, r, r))
    for x1, y1, z1, x2, y2, z2, r1, r2 in sticks:
        d = (x2 - x1, y2 - y1, z2 - z1)
        dd = dot3(d, d)
        prims.append((1, (x1, y1, z1), d, 1.0 / dd if dd > 1e-12 else 0.0,
                      r1, r2))
    if not prims:
        return None
    mean_r = sum((p[4] + p[5]) / 2.0 for p in prims) / len(prims)
    blend = _clamp(_num(params.get("blend"), mean_r * 0.5), 0.0, mean_r * 4.0)
    quarter_k = blend * 0.25
    inv_k = 1.0 / blend if blend > 0 else 0.0

    def field(x, y, z):
        best = 1e9
        for kind, a, d, inv_dd, r1, r2 in prims:
            px, py, pz = x - a[0], y - a[1], z - a[2]
            if kind == 0:
                dist = math.sqrt(px * px + py * py + pz * pz) - r1
            else:
                h = (px * d[0] + py * d[1] + pz * d[2]) * inv_dd
                h = 0.0 if h < 0 else (1.0 if h > 1 else h)
                qx, qy, qz = px - d[0] * h, py - d[1] * h, pz - d[2] * h
                dist = math.sqrt(qx * qx + qy * qy + qz * qz) \
                    - (r1 + (r2 - r1) * h)
            if dist < best + blend:
                if blend > 0 and best < 1e8:
                    m = blend - abs(best - dist)
                    m = m * m * inv_k * 0.25 if m > 0 else 0.0
                    best = min(best, dist) - m
                elif dist < best:
                    best = dist
        return best

    # габарит с запасом на плавность
    lo = [min(p[1][i] - max(p[4], p[5])
              for p in prims) - blend * 0.3 for i in range(3)]
    lo = [min(lo[i], *[p[1][i] + p[2][i] - max(p[4], p[5]) for p in prims])
          for i in range(3)]
    hi = [max(p[1][i] + max(p[4], p[5])
              for p in prims) + blend * 0.3 for i in range(3)]
    hi = [max(hi[i], *[p[1][i] + p[2][i] + max(p[4], p[5]) for p in prims])
          for i in range(3)]
    span = max(hi[i] - lo[i] for i in range(3))
    if span <= 0:
        return None
    step = span / 36.0
    nx = max(2, int(math.ceil((hi[0] - lo[0]) / step)) + 1)
    ny = max(2, int(math.ceil((hi[1] - lo[1]) / step)) + 1)
    nz = max(2, int(math.ceil((hi[2] - lo[2]) / step)) + 1)
    # не больше ~90k сэмплов
    while nx * ny * nz > 90000:
        step *= 1.3
        nx = max(2, int(math.ceil((hi[0] - lo[0]) / step)) + 1)
        ny = max(2, int(math.ceil((hi[1] - lo[1]) / step)) + 1)
        nz = max(2, int(math.ceil((hi[2] - lo[2]) / step)) + 1)
    return _surface_nets(field, lo, step, nx, ny, nz)


def _surface_nets(field, lo, step, nx, ny, nz) -> Mesh | None:
    """Surface nets: точка в каждой ячейке, через которую проходит изоповерх-
    ность; квад по каждому пересечённому ребру, наружу от поля (внутри < 0).
    Как surfaceNets() в оригинале.
    """
    cx, cy, cz = nx - 1, ny - 1, nz - 1
    if cx < 1 or cy < 1 or cz < 1:
        return None
    values = [0.0] * (nx * ny * nz)
    sampled = [False] * (nx * ny * nz)

    def sample(x, y, z):
        i = x + nx * (y + ny * z)
        if not sampled[i]:
            values[i] = field(lo[0] + x * step, lo[1] + y * step,
                              lo[2] + z * step)
            sampled[i] = True
        return values[i]

    cell_point: list[int] = [-1] * (cx * cy * cz)
    positions: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    crossed: list[int] = []
    edge_a = [0, 2, 4, 6, 0, 1, 4, 5, 0, 1, 2, 3]
    edge_b = [1, 3, 5, 7, 2, 3, 6, 7, 4, 5, 6, 7]
    e = step * 0.5
    mesh = Mesh()

    def cross_cell(x, y, z):
        sx = sy = sz = 0.0
        crossings = 0
        for k in range(12):
            a, b = edge_a[k], edge_b[k]
            va, vb = corner[a], corner[b]
            if (va < 0) == (vb < 0):
                continue
            t = va / (va - vb)
            sx += (a & 1) + ((b & 1) - (a & 1)) * t
            sy += ((a >> 1) & 1) + (((b >> 1) & 1) - ((a >> 1) & 1)) * t
            sz += ((a >> 2) & 1) + (((b >> 2) & 1) - ((a >> 2) & 1)) * t
            crossings += 1
        px = lo[0] + (x + sx / crossings) * step
        py = lo[1] + (y + sy / crossings) * step
        pz = lo[2] + (z + sz / crossings) * step
        # нормаль — градиент поля по четырём сэмплам (как в оригинале)
        a_ = field(px + e, py - e, pz - e)
        b_ = field(px - e, py - e, pz + e)
        c_ = field(px - e, py + e, pz - e)
        d_ = field(px + e, py + e, pz + e)
        gx, gy, gz = a_ - b_ - c_ + d_, -a_ - b_ + c_ + d_, -a_ + b_ - c_ + d_
        gl = math.sqrt(gx * gx + gy * gy + gz * gz) or 1.0
        cell_point[x + cx * (y + cy * z)] = len(positions)
        positions.append((px, py, pz))
        normals.append((gx / gl, gy / gl, gz / gl))
        crossed.extend((x, y, z))

    corner = [0.0] * 8
    for z in range(cz):
        for y in range(cy):
            for x in range(cx):
                inside = 0
                for c in range(8):
                    corner[c] = sample(x + (c & 1), y + ((c >> 1) & 1),
                                       z + (c >> 2))
                    if corner[c] < 0:
                        inside += 1
                if inside not in (0, 8):
                    cross_cell(x, y, z)
    if not positions:
        return None

    def cell(x, y, z):
        if x < 0 or y < 0 or z < 0 or x >= cx or y >= cy or z >= cz:
            return -1
        return cell_point[x + cx * (y + cy * z)]

    def quad(a, b, c, d, outward):
        if a < 0 or b < 0 or c < 0 or d < 0:
            return
        if outward:
            mesh.triangles.extend(((a, b, c), (a, c, d)))
        else:
            mesh.triangles.extend(((a, c, b), (a, d, c)))

    for i in range(0, len(crossed), 3):
        x, y, z = crossed[i], crossed[i + 1], crossed[i + 2]
        base = x + nx * (y + ny * z)
        here = values[base] < 0
        if (values[base + 1] < 0) != here:
            quad(cell(x, y - 1, z - 1), cell(x, y, z - 1), cell(x, y, z),
                 cell(x, y - 1, z), here)
        if (values[base + nx] < 0) != here:
            quad(cell(x - 1, y, z - 1), cell(x - 1, y, z), cell(x, y, z),
                 cell(x, y, z - 1), here)
        if (values[base + nx * ny] < 0) != here:
            quad(cell(x - 1, y - 1, z), cell(x, y - 1, z), cell(x, y, z),
                 cell(x - 1, y, z), here)
    mesh.positions = positions
    mesh.normals = normals
    return mesh


def _lumpy_sphere(params: dict) -> Mesh:
    """Icosphere с буграми — blob() без balls/sticks (seed/lumps/squash).

    Как в оригинале: k = 1 + lumps·sin(x·3.1+seed)·sin(y·2.7+seed·1.7)·
    sin(z·3.3+seed·0.6), затем сжатие по Y (squash).
    """
    r = _pos(params.get("r"), 1.0)
    detail = _clamp(int(_num(params.get("detail"), 3)), 1, 5)
    seed = _num(params.get("seed"), 1.0)
    lumps = _clamp(_num(params.get("lumps"), 0.12), 0.0, 0.22)
    size = params.get("size")
    if isinstance(size, (list, tuple)) and len(size) >= 3:
        try:
            sx, sy, sz = float(size[0]), float(size[1]), float(size[2])
        except (TypeError, ValueError):
            sx = sy = sz = r
    else:
        squash = _num(params.get("squash"), 1.0)
        sx, sy, sz = r, r * squash, r
    mesh = _icosphere(1.0, detail)
    out = Mesh()
    for px, py, pz in mesh.positions:
        n = math.sin(px * 3.1 + seed) * math.sin(py * 2.7 + seed * 1.7) \
            * math.sin(pz * 3.3 + seed * 0.6)
        k = 1.0 + lumps * n
        out.positions.append((px * sx * k, py * sy * k, pz * sz * k))
    out.triangles = list(mesh.triangles)
    out.compute_normals()
    return out


def _icosphere(r: float, detail: int) -> Mesh:
    """Икосфера (IcosahedronGeometry(r, detail)) — честная, с подразбиением."""
    t = (1.0 + math.sqrt(5.0)) / 2.0
    base = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
            (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
            (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
             (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
             (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    verts = [norm3((float(x), float(y), float(z))) for x, y, z in base]
    tris = list(faces)
    for _ in range(max(0, detail)):
        cache: dict[tuple[int, int], int] = {}

        def mid_edge(i, j):
            key = (min(i, j), max(i, j))
            if key in cache:
                return cache[key]
            a, b = verts[i], verts[j]
            verts.append(norm3(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2,
                                (a[2] + b[2]) / 2)))
            cache[key] = len(verts) - 1
            return cache[key]

        next_tris = []
        for a, b, c in tris:
            ab, bc, ca = mid_edge(a, b), mid_edge(b, c), mid_edge(c, a)
            next_tris.extend(((a, ab, ca), (b, bc, ab), (c, ca, bc),
                              (ab, bc, ca)))
        tris = next_tris
    mesh = Mesh()
    mesh.positions = [(v[0] * r, v[1] * r, v[2] * r) for v in verts]
    mesh.triangles = tris
    mesh.compute_normals()
    return mesh


def _extrude_mesh(params: dict) -> Mesh:
    shape = [p for p in (params.get("shape") or []) if isinstance(p, (list, tuple))]
    depth = _pos(params.get("depth"), 0.3)
    if len(shape) < 3:
        shape = [(0, 0), (1, 0), (1, 1)]
    mesh = Mesh()
    for x, y in shape:
        mesh.positions.append((float(x), float(y), -depth / 2.0))
    base = len(mesh.positions)
    for x, y in shape:
        mesh.positions.append((float(x), float(y), depth / 2.0))
    n = len(shape)
    for i in range(n):
        j = (i + 1) % n
        mesh.triangles.append((i, j, base + j))
        mesh.triangles.append((i, base + j, base + i))
        # крышки
        mesh.triangles.append((i, base + i, base + j))
        mesh.triangles.append((i, base + j, j))
    mesh.compute_normals()
    return mesh


def _poly_mesh(params: dict) -> Mesh:
    faces = int(_num(params.get("faces"), 20))
    r = _pos(params.get("r"), 0.5)
    if faces == 4:
        return _regular_pyramid(r, 3)
    if faces == 6:
        return box_mesh(r * 1.15, r * 1.15, r * 1.15)
    if faces == 8:
        return _regular_pyramid(r, 4, both=True)
    if faces == 12:
        return _dodecahedron(r)
    return sphere_mesh(r, seg=16)   # 20 = икосаэдр ~ сфера с гранями


def _regular_pyramid(r, sides, both=False):
    mesh = Mesh()
    apex = mesh.add((0, r, 0))
    ring = []
    for i in range(sides):
        a = 2 * math.pi * i / sides
        ring.append(mesh.add((r * 0.7 * math.cos(a), -r * 0.3,
                              r * 0.7 * math.sin(a))))
    for i in range(sides):
        mesh.triangles.append((apex, ring[i], ring[(i + 1) % sides]))
    if both:
        apex2 = mesh.add((0, -r, 0))
        for i in range(sides):
            mesh.triangles.append((apex2, ring[(i + 1) % sides], ring[i]))
    mesh.compute_normals()
    return mesh


def _dodecahedron(r):
    # упрощение: икосаэдр (визуально близко при малых размерах)
    return sphere_mesh(r * 0.85, seg=10)


def _surface_mesh(params: dict) -> Mesh:
    rows = params.get("grid") or []
    mesh = Mesh()
    columns = 0
    valid = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            pts = [v3(p) for p in row if v3(p)]
            if len(pts) >= 2:
                valid.append(pts)
                columns = max(columns, len(pts))
    if len(valid) < 2 or columns < 2:
        return box_mesh(1, 1, 1)
    for row in valid:
        for p in row:
            mesh.positions.append(p)
    for j in range(len(valid) - 1):
        for i in range(min(len(valid[j]), len(valid[j + 1])) - 1):
            a = j * columns + i
            b = (j + 1) * columns + i
            mesh.triangles.append((a, b, a + 1))
            mesh.triangles.append((a + 1, b, b + 1))
    mesh.compute_normals()
    return mesh
