import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.notch import ClickyNotch
from clicky_win.overlay import VoiceState

app = QApplication.instance() or QApplication(sys.argv)
config = load_config(app_dir() / "config.toml")
config.ui.mode = "notch"
config.ui.draw_sounds = False

print("screens:", [(s.geometry().width(), s.geometry().height(), s.devicePixelRatio())
                   for s in QApplication.screens()])
print("virtual:", QApplication.primaryScreen().virtualGeometry())

notch = ClickyNotch(config)
layer = notch.pointer_layer
print("сразу после создания: geometry=", layer.geometry(), "visible=", layer.isVisible())
print("  window size:", layer.size(), "dpr:", layer.devicePixelRatioF())

notch.set_state(VoiceState.TALKING)
notch.update_response_text("вот схема")
for _ in range(8):
    app.processEvents()
print("после состояния: geometry=", layer.geometry(), "visible=", layer.isVisible())

img = layer.grab().toImage()
print("grab:", img.width(), "x", img.height())

notch.set_drawing([], beats=1, step_seconds=0.0)
print("после set_drawing: geometry=", layer.geometry(), "visible=", layer.isVisible())
img = layer.grab().toImage()
print("grab:", img.width(), "x", img.height())
print("notch window geometry:", notch.window.geometry())
