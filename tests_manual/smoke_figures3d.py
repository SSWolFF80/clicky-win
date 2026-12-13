"""Смок 3D-фигур: 16 примитивов оригинального ядра (clicky-three-parts.js).

Проверяет:
1. Все 16 видов генерируют непустой каркас с рёбрами конечной длины.
2. Поворот turn/spin меняет проекцию (фигура живая, не плоская).
3. Тег [FIGURE:...] строится в сцену: примитивы + рамка + роль figure.
4. Дикае параметры не роняют генератор (r=0, coils=1000, teeth=-5).
5. Габариты: box(w,h,d) реально шире, чем box(w/2,h,d).

  python tests_manual\\smoke_figures3d.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win import figures3d
from clicky_win.draw_scene import build_scene

EXPECTED = {"box", "cyl", "cone", "tube", "arrow", "lathe", "sphere", "torus",
            "capsule", "pipe", "spring", "gear", "extrude", "blob", "poly",
            "surface"}


def main():
    # 1. все 16 видов дают каркас
    assert set(figures3d.FIGURE_KINDS) == EXPECTED, \
        f"набор фигур не совпадает: {set(figures3d.FIGURE_KINDS) ^ EXPECTED}"
    for kind in figures3d.FIGURE_KINDS:
        edges = figures3d.figure_wire(kind, {})
        assert edges, f"{kind}: пустой каркас"
        for a, b in edges[:50]:
            assert all(isinstance(v, float) and abs(v) < 1e4 for v in (*a, *b)), \
                f"{kind}: дикие координаты {a}-{b}"
    print(f"1. все {len(EXPECTED)} фигур генерируют каркас (рёбра конечны) — ок")

    # 2. поворот меняет проекцию
    edges = figures3d.figure_wire("gear", {})
    flat = figures3d.rotate_edges(edges, 0.0, 0.0)
    turned = figures3d.rotate_edges(edges, 35.0, 20.0)
    assert flat == edges, "нулевой поворот должен быть тождественным"
    assert flat != turned, "поворот не изменил каркас"
    # спин меняет X-габарит шестерни (она ребром)
    b_flat = figures3d.edges_bounds(flat)
    b_turn = figures3d.edges_bounds(turned)
    assert (b_flat[2] != b_turn[2]) or (b_flat[3] != b_turn[3]), \
        "габариты после поворота не изменились"
    print("2. turn/spin поворачивают каркас (габариты меняются) — ок")

    # 3. тег FIGURE строится в сцену
    text = ("смотри. [FIGURE:600,400,1.0:gear:r=70,turn=30,teeth=14] "
            "[BEAT] [FIGURE:900,400,1.5:sphere:r=60]")
    scene = build_scene(text, (1920.0, 1080.0))
    figures = [p for p in scene.pieces if p.role == "figure"]
    assert len(figures) == 2, f"фигур в сцене не 2: {len(figures)}"
    lines = [prim for piece in figures for prim in piece.prims]
    assert lines, "примитивов нет"
    # все линии конечны и рядом со своей точкой постановки
    for prim in lines[:20]:
        (x1, y1), (x2, y2) = prim.pts
        assert -500 < x1 < 2500 and -500 < y1 < 1600, f"линия улетела: {prim.pts}"
    print(f"3. [FIGURE:…] в сцене: 2 фигуры, {len(lines)} линий, координаты в норме — ок")

    # 4. дикие параметры не роняют
    for kind in figures3d.FIGURE_KINDS:
        wild = figures3d.figure_wire(kind, {"r": "0", "h": "-5", "w": "abc",
                                            "coils": "1000", "teeth": "-3",
                                            "points": "99"})
        assert wild is not None, f"{kind} упал на диких параметрах"
    print("4. дикие параметры (r=0, coils=1000, teeth=-3) не роняют генератор — ок")

    # 5. размеры уважаются
    wide = figures3d.edges_bounds(figures3d.figure_wire("box", {"w": 200, "h": 90, "d": 90}))
    narrow = figures3d.edges_bounds(figures3d.figure_wire("box", {"w": 100, "h": 90, "d": 90}))
    assert wide[2] > narrow[2] + 40, f"ширина box не уважается: {wide[2]} vs {narrow[2]}"
    # spring: больше витков — длиннее каркас
    short = figures3d.figure_wire("spring", {"coils": 3})
    long_ = figures3d.figure_wire("spring", {"coils": 9})
    assert len(long_) > len(short) * 1.5, \
        f"витки не влияют на длину: {len(short)} vs {len(long_)}"
    print("5. размеры (w, coils) влияют на каркас — ок")

    print("=== смок 3D-фигур OK ===")


if __name__ == "__main__":
    main()
