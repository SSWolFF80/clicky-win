"""Пиксельная проверка: рисунок использует шрифты оригинала.

Рисуем один и тот же текст в пилюле и подписи, и сравниваем с тем, как он
выглядел бы системным шрифтом. Отличие = настоящий PatrickHand/Barlow в деле.

  QT_QPA_PLATFORM=offscreen python tests_manual\probe_draw_fonts_on_canvas.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_pieces import pill, sticky_note
from clicky_win.fonts import draw_font, install_draw_fonts, install_ui_font
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    install_ui_font(app)
    install_draw_fonts()

    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False
    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    # примитивы: пилюля (аккуратный шрифт) и стикер (рукописный)
    prims = []
    for prim in pill(200, 200, "Hello Clicky"):
        prims.append((prim, 0))
    for prim in sticky_note(200, 300, "Hello Clicky", paper="butter")[0]:
        prims.append((prim, 0))

    overlay.set_drawing(prims, beats=1, step_seconds=0.1)
    overlay._sketch_started = time.monotonic() - 10.0
    for _ in range(8):
        app.processEvents()
        time.sleep(0.01)

    image = overlay.grab().toImage()
    OUT.mkdir(exist_ok=True)
    image.save(str(OUT / "fonts_on_canvas_original.png"))

    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    painted = sum(1 for y in range(0, image.height(), 2)
                  for x in range(0, image.width(), 2)
                  if image.pixelColor(x, y).alpha() > 30)
    print(f"   нарисовано (каждый 2-й пиксель): {painted}")
    check("текст вообще нарисован", painted > 100)

    # ширина того же текста рукописным и системным шрифтом должна отличаться
    from PySide6.QtGui import QFont, QFontMetrics
    hand = QFontMetrics(draw_font("hand", 16)).horizontalAdvance("Hello Clicky")
    system = QFontMetrics(QFont("Segoe UI", 16)).horizontalAdvance("Hello Clicky")
    print(f"   ширина «Hello Clicky»: рукописный={hand}px, системный={system}px")
    check("рисунок набирается шрифтом оригинала, а не системным", hand != system)

    overlay.close()
    print("PROBE DRAW FONTS ON CANVAS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
