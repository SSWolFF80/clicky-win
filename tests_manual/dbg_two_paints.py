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


def bbox(image):
    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 24:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None, 0
    return (min(xs), min(ys), max(xs), max(ys)), len(xs)


app = QApplication.instance() or QApplication(sys.argv)
config = load_config(app_dir() / "config.toml")
config.ui.animate_pointing = False
config.ui.draw_sounds = False

space = DrawingSpace.for_screenshots([FakeShot()])
print("identity:", space.identity, "scale:", space.size_scale())
program = build_scene("[FRAME:900,527,160,90:кнопка]", (1568.0, 882.0))
mapped = space.map_prims(program.all_prims())
print("mapped pts count:", sum(len(p.pts) for p, _ in mapped))

overlay = ClickyOverlay(config, pointer_only=True)
overlay.set_window_geometry_to_virtual_desktop()
overlay.show()
for _ in range(4):
    app.processEvents()


def paint(prims, label):
    overlay.set_drawing(prims, beats=program.beats, step_seconds=0.0)
    overlay._sketch_started = time.monotonic() - 30.0
    for _ in range(6):
        app.processEvents()
    image = overlay.grab().toImage()
    box, total = bbox(image)
    print(f"{label}: краски={total} габарит={box}")
    return image


paint(mapped, "пересчитанный")
paint(program.all_prims(), "исходный")
