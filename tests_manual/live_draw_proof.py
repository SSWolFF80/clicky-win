"""Доказательство пикселями: окно-листочек, график, стикер и стрелки реально рисуются.

Берём богатую сцену (как презентацию), показываем на оверлее и считаем пиксели по
зонам: лист-окно (светлая доска), столбики (акцентная заливка), стикер (жёлтый),
стрелка (штрих). Если зоны пустые — рисуем не то.

  QT_QPA_PLATFORM=offscreen python tests_manual\live_draw_proof.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

PROGRAM = """объясняю схемой.

[SPOTLIGHT:1500,60,300,60]
[PAPER:240,180,620,380:как устроено|три части,grid]
[STICKY:900,180:mint:не забыть про край]
[BARS:260,300,560,200:цены|10,25,15|янв,фев,мар]
[LEGEND:900,300:sky=рост,leaf=спад]
[ARROW:280,600,860,600:переход]
[NUM:280,660:1]
[CHECK:340,660]
"""


def ink(img, box=None) -> int:
    """Пиксели «рисунка»: акцентная синева, светлая доска окна, жёлтый стикер."""
    x0, y0, x1, y1 = box if box else (0, 0, img.width(), img.height())
    px = 0
    for y in range(int(y0), int(y1), 2):
        for x in range(int(x0), int(x1), 2):
            c = img.pixelColor(x, y)
            if c.alpha() < 20:
                continue
            if c.blue() > 140 and c.blue() > c.red() + 25:
                px += 1
            elif c.red() > 215 and c.green() > 195 and c.blue() < 160:
                px += 1
            elif c.green() > 180 and c.blue() > 150 and c.red() < 210:
                px += 1
    return px


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(6):
        app.processEvents()

    scene = build_scene(PROGRAM, (1920.0, 1080.0))
    print(f"фигур в сцене: {len(scene.pieces)}, шагов: {scene.beats}, "
          f"примитивов: {len(scene.all_prims())}")
    print("роли:", sorted({p.role for p in scene.pieces}))

    base = ink(overlay.grab().toImage())
    overlay.set_drawing(scene.all_prims(), beats=scene.beats, step_seconds=0.5)
    app.processEvents()
    overlay._sketch_started = time.monotonic() - 30.0   # всё уже дорисовано
    for _ in range(10):
        app.processEvents()
        time.sleep(0.01)
    img = overlay.grab().toImage()
    img.save(str(OUT / "draw_full.png"))
    total = ink(img)
    print(f"пикселей рисунка: фон={base}, с рисунком={total}")

    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    check("рисунок появился (много пикселей)", total > base + 1500)
    check("сцена насыщенная (много фигур)", len(scene.pieces) >= 8)
    check("среди фигур есть окно-листочек",
          any(p.role == "paper" for p in scene.pieces))
    check("среди фигур есть график", any(p.role == "chart" for p in scene.pieces))
    check("среди фигур есть стикер", any(p.role == "sticky" for p in scene.pieces))

    # точечные зоны: доска окна, столбики, стикер
    zones = {
        "лист-окно": (270, 220, 800, 520),
        "график": (280, 320, 780, 470),
        "стикер": (900, 180, 1100, 300),
        "стрелка": (280, 570, 870, 630),
    }
    for name, box in zones.items():
        count = ink(img, box)
        print(f"   зона «{name}»: {count} пикселей")
        check(f"зона «{name}» нарисована", count > 60)

    overlay.clear_drawing()
    for _ in range(4):
        app.processEvents()
    after = ink(overlay.grab().toImage())
    check("clear_drawing убирает рисунок", after < total / 3)

    overlay.close()
    print("LIVE DRAW PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
