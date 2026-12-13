"""Рендер figure()-сцен: сплошные освещённые тела, как в HeyClicky.

Порт Metal-стейджа оригинала (three.js kernel + studio light) на QPainter:
части сцены строятся мешами (draw_mesh), камера кадрирует объект (tilt 15°,
fov 35°, медленный поворот spin), треугольники сортируются по глубине и
заливаются диффузным светом с бликом. Фигура стоит на «бумаге» Clicky,
если экран загружен (как standStage в оригинале), подписи — пилюли.

Выход — список dp.Prim (kind="poly" с fill), поэтому всё дальнейшее
(биты, правки, перетаскивание, запись видео) работает как с 2D-рисунком.
"""

from __future__ import annotations

import math

from . import draw_mesh as dm
from . import draw_pieces as dp

# Студийный свет оригинала ("look: studio"): ключевой сверху-спереди,
# заполняющий слева, слабый контровой. Диффуз + блик по Блинну-Фонгу.
KEY_LIGHT = dm.norm3((0.45, 0.8, 0.55))
FILL_LIGHT = dm.norm3((-0.6, 0.15, 0.35))
RIM_LIGHT = dm.norm3((0.0, -0.4, -0.9))

# Материалы (FIGURE_MATERIALS в оригинале; тон берём из REAL_TONES)
MATERIALS = {
    "steel": {"base": "#9AA3AD", "metal": 0.85, "rough": 0.35},
    "alu": {"base": "#C4CBD3", "metal": 0.8, "rough": 0.4},
    "aluminum": {"base": "#C4CBD3", "metal": 0.8, "rough": 0.4},
    "aluminium": {"base": "#C4CBD3", "metal": 0.8, "rough": 0.4},
    "titanium": {"base": "#8D949C", "metal": 0.8, "rough": 0.45},
    "chrome": {"base": "#D6DCE2", "metal": 0.95, "rough": 0.12},
    "brass": {"base": "#B9946F", "metal": 0.9, "rough": 0.3},
    "copper": {"base": "#B87352", "metal": 0.9, "rough": 0.3},
    "gold": {"base": "#D6A83C", "metal": 0.95, "rough": 0.22},
    "iron": {"base": "#6D4A2F", "metal": 0.6, "rough": 0.5},
    "black": {"base": "#2C2E33", "metal": 0.2, "rough": 0.6},
    "rubber": {"base": "#3A3C40", "metal": 0.0, "rough": 0.9},
    "glass": {"base": "#DDE8F0", "metal": 0.1, "rough": 0.05, "alpha": 0.55},
    "water": {"base": "#8AAFCC", "metal": 0.05, "rough": 0.08, "alpha": 0.7},
    "wood": {"base": "#B9946F", "metal": 0.0, "rough": 0.7},
    "ceramic": {"base": "#E8E6E1", "metal": 0.05, "rough": 0.25},
    "paper": {"base": "#E4D9C2", "metal": 0.0, "rough": 0.85},
    "gloss": {"base": "#C1604F", "metal": 0.3, "rough": 0.15},
    "paint": {"base": "#A8352D", "metal": 0.25, "rough": 0.2},
    "plastic": {"base": "#D8A287", "metal": 0.0, "rough": 0.45},
    "soft": {"base": "#C7848F", "metal": 0.0, "rough": 0.8},
    "matte": {"base": "#8B8E93", "metal": 0.0, "rough": 0.9},
    "metal": {"base": "#9AA3AD", "metal": 0.85, "rough": 0.35},
}

# REAL_TONES из оригинала (engine REAL_TONES)
REAL_TONES = {
    "ink": "#2C2E33", "white": "#E8E6E1", "grey": "#8B8E93",
    "butter": "#E0C477", "sun": "#D6A83C", "orange": "#C9692E",
    "peach": "#D8A287", "coral": "#C1604F", "red": "#A8352D",
    "pink": "#C7848F", "lilac": "#9E92C0", "violet": "#5D4D90",
    "sky": "#8AAFCC", "blue": "#2F5689", "mint": "#94BCA2",
    "leaf": "#53794A", "brown": "#6D4A2F", "tan": "#B9946F",
    "cream": "#E4D9C2",
}


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    text = hex_color.lstrip("#")
    if len(text) != 6:
        return (42, 46, 51)
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return (42, 46, 51)


def _shade(base: tuple[int, int, int], factor: float) -> str:
    r, g, b = (max(0, min(255, int(c * factor))) for c in base)
    return f"#{r:02X}{g:02X}{b:02X}"


def material_for(params: dict) -> dict:
    """Материал части: из mat: 'steel' / 'paint:red' / 'glow:orange' или цвета."""
    out = dict(MATERIALS["gloss"])
    mat = str(params.get("mat") or "").strip()
    if not mat:
        # явные цвета рецепта
        color = params.get("color")
        if isinstance(color, str) and color:
            base = REAL_TONES.get(color.lower(), color)
            out.update(base=base, metal=0.15, rough=0.4)
        return out
    kind, _, tint = mat.lower().partition(":")
    kind, tint = kind.strip(), tint.strip()
    if kind in MATERIALS:
        out.update(MATERIALS[kind])
    if tint:
        base = REAL_TONES.get(tint, tint if tint.startswith("#") else None)
        if base:
            out["base"] = base
    return out


def part_pose(params: dict):
    """(pos, rot, scale, axis) части из её параметров."""
    pos = dm.v3(params.get("at", params.get("pos")), (0.0, 0.0, 0.0))
    rot = dm.v3(params.get("rot", params.get("rotate")), (0.0, 0.0, 0.0))
    scale = params.get("scale", 1.0)
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        scale = 1.0
    axis = params.get("axis")
    return pos, rot, scale, axis


class StageCamera:
    """Камера stage3d: tilt 15°, fov 35°, лёгкий поворот (spin 0.7)."""

    def __init__(self, tilt: float = 15.0, fov: float = 35.0,
                 turn: float = 0.0, zoom: float = 1.0):
        self.tilt = math.radians(_clamp_deg(tilt))
        self.fov = math.radians(max(10.0, min(80.0, fov)))
        self.turn = math.radians(_clamp_deg(turn))
        self.zoom = max(0.5, min(3.0, zoom))

    def frame(self, box, w: float, h: float):
        """Матрица кадрирования: объект вписан в прямоугольник сцены.

        Как three.js PerspectiveCamera: дистанция = (полудиагональ объекта)
        / tan(fov/2), с запасом 1.15 на наклон камеры (tilt сокращает
        проекцию по вертикали) — объект занимает ~70-85% кадра, как
        «figure framed in the middle» в оригинале (standStage).
        """
        (minx, miny, minz), (maxx, maxy, maxz) = box
        cx = (minx + maxx) / 2.0
        cy = (miny + maxy) / 2.0
        cz = (minz + maxz) / 2.0
        # половина диагонали bbox (самая дальняя точка от центра)
        half = max(
            math.sqrt((maxx - cx) ** 2 + (maxy - cy) ** 2 + (maxz - cz) ** 2),
            1e-3)
        dist = half / math.tan(self.fov / 2.0) * 1.15
        cos_t, sin_t = math.cos(self.tilt), math.sin(self.tilt)
        cos_r, sin_r = math.cos(self.turn), math.sin(self.turn)
        # позиция камеры: tilt — наклон ОТ ГОРИЗОНТАЛИ (15° = сбоку, чуть
        # приподнята), как camera.tilt в stage3d оригинала. turn — обход
        # вокруг вертикали.
        eye_offset = (dist * cos_t * cos_r, dist * sin_t, dist * cos_t * sin_r)
        return _CameraView(eye_offset, (cx, cy, cz), self.fov, w, h, self.zoom)


def _clamp_deg(value: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    while v > 180.0:
        v -= 360.0
    while v < -180.0:
        v += 360.0
    return v


class _CameraView:
    def __init__(self, eye, target, fov, w, h, zoom):
        self.eye = eye
        self.target = target
        forward = dm.norm3(dm.sub3(target, eye))
        self.forward = forward
        right = dm.norm3(dm.cross3(forward, (0.0, 1.0, 0.0)))
        up = dm.cross3(right, forward)
        self.right, self.up = right, up
        # фокусное расстояние в пикселях: половина кадра / tan(fov/2).
        # Умножаем на zoom (ручной зум камеры). Дистанция до объекта уже
        # «в» z каждой точки: ближние края крупнее, дальние мельче —
        # честная перспектива, как у three.js PerspectiveCamera.
        self.focal = (min(w, h) / 2.0) / math.tan(fov / 2.0) * zoom

    def project(self, p):
        rel = dm.sub3(p, self.eye)
        x = dm.dot3(rel, self.right)
        y = dm.dot3(rel, self.up)
        z = dm.dot3(rel, self.forward)
        if z <= 0.05:
            z = 0.05
        s = self.focal / z
        return x * s, -y * s, z


# --------------------------------------------------------------------- сцена

def build_stage_prims(stage: dict, parts: list[dict], ink: str = dp.INK,
                      paper: bool = True) -> tuple[list[dp.Prim], tuple]:
    """Сцена + части → примитивы оверлея.

    stage: марка stage3d {at: [x, y], w, h, camera: {...}}
    parts: марки part3d {stage, kind, params}
    Возвращает (prims, box_экрана) — box для реестра фигур.
    """
    x, y = stage.get("at", (0, 0))
    w = max(24.0, float(stage.get("w", 400)))
    h = max(24.0, float(stage.get("h", 300)))
    camera = stage.get("camera") or {}
    cam = StageCamera(tilt=_num(camera.get("tilt"), 15.0),
                      fov=_num(camera.get("fov"), 35.0),
                      turn=_num(camera.get("turn"), 0.0),
                      zoom=_num(camera.get("zoom"), 1.0))

    # строим все части (мировые единицы)
    meshes: list[tuple[dm.Mesh, dict]] = []
    for part in parts:
        params = dict(part.get("params") or {})
        if part.get("kind") == "group":
            continue
        try:
            base = dm.build_part(str(part.get("kind") or "box"), params)
        except Exception:
            continue
        pos, rot, scale, axis = part_pose(params)
        try:
            mesh = base.transformed(pos=pos, rot=rot, scale=scale, axis=axis)
        except Exception:
            continue
        meshes.append((mesh, material_for(params)))
    if not meshes:
        return [], (x, y, 0.0, 0.0)

    # габарит сцены — для кадра камеры и «бумаги»
    all_pts = [p for mesh, _ in meshes for p in mesh.positions]
    if not all_pts:
        return [], (x, y, 0.0, 0.0)
    minv = tuple(min(p[i] for p in all_pts) for i in range(3))
    maxv = tuple(max(p[i] for p in all_pts) for i in range(3))
    view = cam.frame((minv, maxv), w, h)

    # проекция и свет: собираем треугольники с освещением
    prims: list[dp.Prim] = []
    if paper:
        prims.extend(_stage_paper(x, y, w, h, ink))
    triangles = []
    for mesh, material in meshes:
        alpha = float(material.get("alpha", 1.0))
        for a, b, c in mesh.triangles:
            pa, pb, pc = mesh.positions[a], mesh.positions[b], mesh.positions[c]
            na, nb, nc = (mesh.normals[a] if mesh.normals else (0, 1, 0),
                          mesh.normals[b] if mesh.normals else (0, 1, 0),
                          mesh.normals[c] if mesh.normals else (0, 1, 0))
            ax, ay, za = view.project(pa)
            bx, by, zb = view.project(pb)
            cx_, cy_, zc = view.project(pc)
            depth = (za + zb + zc) / 3.0
            colour = _lit_colour(pa, na, material)
            colour_b = _lit_colour(pb, nb, material)
            colour_c = _lit_colour(pc, nc, material)
            triangles.append((depth, (ax, ay), (bx, by), (cx_, cy_),
                              (colour, colour_b, colour_c), alpha))
    # художественная сортировка: дальние раньше
    triangles.sort(key=lambda t: -t[0])

    # треугольник → poly-примитив (заливка средним цветом).
    # Проекция центрирована на target (= центр объекта), поэтому смещаем
    # её в ЦЕНТР прямоугольника сцены, а не в его угол.
    ox, oy = x + w / 2.0, y + h / 2.0
    for depth, pa, pb, pc, colours, alpha in triangles:
        colour = colours[0]
        prims.append(dp.Prim(kind="poly",
                              pts=[(ox + pa[0], oy + pa[1]),
                                   (ox + pb[0], oy + pb[1]),
                                   (ox + pc[0], oy + pc[1])],
                              fill=colour, fill_alpha=alpha,
                              stroke="", role="figure"))
    # контур сцены: мягкая рамка, как у фигуры на бумаге
    box = (x, y, w, h)
    return prims, box


def _num(value, default):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _lit_colour(p, n, material: dict) -> str:
    """Освещение по Блинну-Фонгу: ключ + заполняющий + контровой + блик."""
    base = _hex_rgb(str(material.get("base", "#9AA3AD")))
    metal = float(material.get("metal", 0.3))
    rough = max(0.05, float(material.get("rough", 0.4)))
    n = dm.norm3(n)
    eye = dm.norm3((0.3, 0.5, 0.9))
    diffuse = max(0.0, dm.dot3(n, KEY_LIGHT)) * 0.62 \
        + max(0.0, dm.dot3(n, FILL_LIGHT)) * 0.25 \
        + max(0.0, dm.dot3(n, RIM_LIGHT)) * 0.12
    # ambient
    diffuse += 0.28
    # блик: полувектор между светом и глазом
    half = dm.norm3(dm.add3(KEY_LIGHT, eye))
    spec = max(0.0, dm.dot3(n, half)) ** (2.0 / rough)
    spec_strength = spec * (0.25 + metal * 0.6)
    r, g, b = base
    r = min(255, int(r * diffuse + 255 * spec_strength))
    g = min(255, int(g * diffuse + 255 * spec_strength))
    b = min(255, int(b * diffuse + 255 * spec_strength))
    return f"#{r:02X}{g:02X}{b:02X}"


def _stage_paper(x: float, y: float, w: float, h: float,
                 ink: str) -> list[dp.Prim]:
    """Лист Clicky под фигурой (как standStage: тень, бумага, лёгкий поворот)."""
    import math as _math

    prims: list[dp.Prim] = []
    # мягкая тень
    prims.append(dp.Prim(kind="poly",
                          pts=_round_pts(x + 3, y + 6, w, h, 14),
                          fill="#1C1E24", fill_alpha=0.14, stroke="",
                          role="paper"))
    # бумага с лёгким поворотом (как у полароида)
    prims.append(dp.Prim(kind="poly",
                          pts=_round_pts(x, y, w, h, 14),
                          fill="#F7F4EC", fill_alpha=1.0, stroke="",
                          role="paper"))
    prims.append(dp.Prim(kind="poly",
                          pts=_round_pts(x, y, w, h, 14),
                          fill="", fill_alpha=0.0, stroke=ink, size=1.6,
                          alpha=0.55, role="paper"))
    return prims


def _round_pts(x, y, w, h, r, steps: int = 4):
    pts: list[tuple[float, float]] = []
    corners = [(x + w - r, y + r, -math.pi / 2), (x + w - r, y + h - r, 0),
               (x + r, y + h - r, math.pi / 2), (x + r, y + r, math.pi)]
    for cx, cy, a0 in corners:
        for k in range(steps + 1):
            a = a0 + k * math.pi / (2 * steps)
            pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def figure_prims(stage: dict, parts: list[dict],
                 ink: str = dp.INK) -> tuple[list[dp.Prim], tuple]:
    """figure() из JS-программы → примитивы (плюс подписи label3d).

    Подпись — как label3d оригинала: сбоку от сцены (side: 'left'|'right',
    по умолчанию чередуем, чтобы не слипались), на высоте своей точки, и
    ЛИНИЯ-ВЫНОСКА со стрелкой ведёт от пилюли к самой точке в проекции.
    """
    prims, box = build_stage_prims(stage, parts, ink=ink)
    x, y, w, h = box
    labels = [p for p in parts
              if p.get("do") == "label3d" and p.get("text")]
    for index, part in enumerate(labels):
        text = str(part["text"])
        point = dm.v3(part.get("point"), (0.0, 0.0, 0.0))
        side = part.get("side")
        if side not in ("left", "right"):
            side = "left" if index % 2 == 0 else "right"
        # проекция точки — через камеру той же сцены: подпись ведёт ровно
        # к названному месту фигуры
        px, py = _project_point(stage, parts, point, x, y, w, h)
        # пилюля у края сцены, на высоте точки
        pw, _ph = dp.pill_size(text)
        if side == "right":
            lx = x + w + 18.0
        else:
            lx = x - 18.0 - pw
        ly = max(y + 14.0, min(y + h - 10.0, py))
        prims.extend(_label_pill(lx, ly, text, ink))
        # выноска: от края пилюли к точке, со стрелкой (как tie() оригинала)
        start_x = lx if side == "right" else lx + pw
        prims.append(dp.Prim(kind="line",
                             pts=[(start_x, ly), (px, py)],
                             stroke=ink, size=1.8, alpha=0.85,
                             arrow=True, role="label-tie"))
    return prims, box


def _project_point(stage: dict, parts: list[dict], point,
                   x: float, y: float, w: float, h: float):
    """Спроецировать мировую точку той же камерой, что и сцена."""
    camera = stage.get("camera") or {}
    cam = StageCamera(tilt=_num(camera.get("tilt"), 15.0),
                      fov=_num(camera.get("fov"), 35.0),
                      turn=_num(camera.get("turn"), 0.0),
                      zoom=_num(camera.get("zoom"), 1.0))
    # габарит построенных мешей — как в build_stage_prims
    meshes = []
    for part in parts:
        params = dict(part.get("params") or {})
        if part.get("kind") == "group":
            continue
        try:
            base = dm.build_part(str(part.get("kind") or "box"), params)
        except Exception:
            continue
        pos, rot, scale, axis = part_pose(params)
        try:
            mesh = base.transformed(pos=pos, rot=rot, scale=scale, axis=axis)
        except Exception:
            continue
        meshes.append(mesh)
    if not meshes:
        return x + w / 2.0, y + h / 2.0
    all_pts = [p for mesh in meshes for p in mesh.positions]
    minv = tuple(min(p[i] for p in all_pts) for i in range(3))
    maxv = tuple(max(p[i] for p in all_pts) for i in range(3))
    view = cam.frame((minv, maxv), w, h)
    sx, sy, _z = view.project(dm.v3(point, (0.0, 0.0, 0.0)))
    return x + w / 2.0 + sx, y + h / 2.0 + sy


def _label_pill(x: float, y: float, text: str, ink: str) -> list[dp.Prim]:
    from .draw_pieces import pill

    return pill(x, y, text, color=ink)
