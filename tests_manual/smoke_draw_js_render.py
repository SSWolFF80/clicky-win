"""Смоук: JS-программа «ракета» → марки → фигура → примитивы → PNG-доказательство.

Полный путь ответа модели:
  ```js-блок → draw_js (QJSEngine) → марки → draw_scene.apply_marks
  → figure3d (меш + свет + камера) → примитивы → рендер в PNG.

  python tests_manual\\smoke_draw_js_render.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from clicky_win.draw_js import run_drawing_program
from clicky_win.draw_scene import SceneBuilder, build_scene, strip_ops


ROCKET_ANSWER = """вот ракета — корпус, нос и сопло.
```js
const f = figure(420, 120, 440, 560);
const body = f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });
const nose = f.cone({ r: 34, h: 70, at: [0, 170, 0], mat: 'paint:red' });
const nozzle = f.cone({ r: 30, h: 40, at: [0, -85, 0], mat: 'paint:red' });
f.label([0, 250, 0], 'сопло');
say('вот корпус и нос');
```"""


def main() -> int:
    # QApplication раньше всего остального (нужен шрифтам draw_pieces)
    from PySide6.QtWidgets import QApplication

    global _QAPP
    _QAPP = QApplication.instance() or QApplication([])

    # 1. программа → марки
    from clicky_win.draw_js import extract_program

    program = extract_program(ROCKET_ANSWER)
    assert program and "figure(420" in program
    marks, says, error = run_drawing_program(program, (1280.0, 800.0))
    assert error is None, f"ошибка программы: {error}"
    assert any(m["do"] == "stage3d" for m in marks), "нет stage3d"
    assert sum(1 for m in marks if m["do"] == "part3d") == 3, "не 3 части"
    assert says == ["вот корпус и нос"]
    print(f"1. программа ракеты: {len(marks)} марок, say={says} — ок")

    # 2. марки → сцена (через build_scene, как в приложении)
    scene = build_scene(ROCKET_ANSWER, (1280.0, 800.0))
    assert scene.pieces, "фигура не построена"
    roles = {p.role for p in scene.pieces}
    assert "figure" in roles, f"нет figure: {roles}"
    fig = [p for p in scene.pieces if p.role == "figure"][0]
    kinds = {prim.kind for prim in fig.prims}
    assert "poly" in kinds, f"нет залитых полигонов: {kinds}"
    # сплошные тела: полигонов достаточно много, не 3 каркасные линии
    filled = [p for p in fig.prims if p.fill and p.fill_alpha > 0]
    assert len(filled) >= 30, f"залитых полигонов мало: {len(filled)}"
    print(f"2. фигура: {len(fig.prims)} примитивов, залитых {len(filled)} "
          f"(сплошные тела, не каркас) — ок")

    # 3. у фигуры есть «бумага» под ней (примитивы роли paper)
    paper_prims = [p for p in fig.prims if p.role == "paper"]
    assert paper_prims, "нет бумаги под фигурой"
    print(f"3. бумага под фигурой: {len(paper_prims)} примитивов — ок")

    # 4. текст без блока — чистый, озвучивается
    spoken = strip_ops(ROCKET_ANSWER)
    assert "figure" not in spoken and "```" not in spoken
    assert "корпус" in spoken
    print("4. озвучка без JS-кода — ок")

    # 5. теговый фолбэк не сломан (метки на реальном экране)
    tagged = "так. [POINT:100,100:кнопка]"
    scene2 = build_scene(tagged, (1280.0, 800.0))
    tagged2 = ("смотри. [FRAME:200,200,120,60:панель][BEAT]"
               "[ARROW:300,300,500,300:дальше]")
    scene3 = build_scene(tagged2, (1280.0, 800.0))
    assert scene3.pieces, "теги перестали работать"
    assert {p.role for p in scene3.pieces} >= {"frame", "arrow"}
    print("5. старые теги работают как фолбэк — ок")

    # 6. рендер в PNG: пиксельное доказательство
    from PySide6.QtGui import QImage, QPainter, QColor

    app = QApplication.instance() or QApplication([])
    from clicky_win import draw_pieces as dp

    # соберём все примитивы сцены
    prims: list[tuple[dp.Prim, int]] = []
    for piece in scene.pieces + scene.labels:
        for prim in piece.prims:
            prims.append((prim, piece.beat))
    image = QImage(1280, 800, QImage.Format.Format_ARGB32)
    image.fill(QColor("#20242B"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    from clicky_win.overlay import ClickyOverlay

    # рисуем примитивы напрямую через _paint_prim оверлея
    class _FakeOverlay:
        _paint_prim = ClickyOverlay._paint_prim
        _paint_prim_arrowhead = ClickyOverlay._paint_prim_arrowhead

        def __init__(self):
            from types import SimpleNamespace

            # _paint_prim не читает app_config напрямую — нужен только
            # атрибут, чтобы self.app_config существовал
            self.app_config = SimpleNamespace(
                ui=SimpleNamespace(draw_animations=True))

    fake = _FakeOverlay()
    from PySide6.QtCore import QPointF

    for prim, _beat in prims:
        fake._paint_prim(painter, prim, QPointF(0, 0), 1.0)
    painter.end()
    out = Path(__file__).resolve().parent / "out" / "rocket_js.png"
    out.parent.mkdir(exist_ok=True)
    image.save(str(out))
    print(f"6. PNG: {out} ({out.stat().st_size} байт)")

    # пиксельная проверка: в области фигуры есть НЕ-фоновые пиксели
    region = image.copy(420, 120, 440, 560)
    changed = 0
    for yy in range(0, region.height(), 8):
        for xx in range(0, region.width(), 8):
            c = region.pixelColor(xx, yy)
            if c.name().upper() not in ("#20242B",):
                changed += 1
    total = (region.width() // 8) * (region.height() // 8)
    share = changed / max(1, total)
    assert share > 0.25, f"фигура не закрасила область: {share:.0%}"
    print(f"   закраска области фигуры: {share:.0%} пикселей ≠ фон — ок")

    print("=== смок рендера JS-рисовалки OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
