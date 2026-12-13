import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay


class FakeShot:
    def __init__(self):
        self.index = 1
        self.is_primary = True
        self.origin_x = self.origin_y = 0
        self.width, self.height = 1920, 1080
        self.capture_width, self.capture_height = 1568, 882
        self.jpeg_bytes = b""


app = QApplication.instance() or QApplication(sys.argv)
config = load_config(app_dir() / "config.toml")
config.ui.animate_pointing = False
config.ui.draw_sounds = False

space = DrawingSpace.for_screenshots([FakeShot()])
program = build_scene("[FRAME:900,527,160,90:кнопка]", (1568.0, 882.0))
mapped = space.map_prims(program.all_prims())

print("исходные примитивы:")
for prim, beat in program.all_prims():
    print(f"  {prim.kind} {prim.role} pts={[tuple(round(v) for v in p) for p in prim.pts]}"
          f" size={prim.size:.1f} text={prim.text!r}")
print("пересчитанные:")
for prim, beat in mapped:
    print(f"  {prim.kind} {prim.role} pts={[tuple(round(v) for v in p) for p in prim.pts]}"
          f" size={prim.size:.1f} text={prim.text!r}")

overlay = ClickyOverlay(config, pointer_only=True)
overlay.set_window_geometry_to_virtual_desktop()
overlay.show()
for _ in range(4):
    app.processEvents()

overlay.set_drawing(mapped, beats=program.beats, step_seconds=0.0)
overlay._sketch_started = time.monotonic() - 30.0
for _ in range(6):
    app.processEvents()
image = overlay.grab().toImage()
print(f"размер снимка оверлея: {image.width()}x{image.height()}")

xs, ys = [], []
for y in range(image.height()):
    for x in range(image.width()):
        if image.pixelColor(x, y).alpha() > 24:
            xs.append(x)
            ys.append(y)
print(f"всего краски: {len(xs)} px")
if xs:
    print(f"габарит краски: x={min(xs)}..{max(xs)} y={min(ys)}..{max(ys)}")
