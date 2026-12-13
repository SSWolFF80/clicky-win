import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_scene import build_scene

text = "[STICKY:900,180:mint:не забыть про край]"
scene = build_scene(text, (1920.0, 1080.0))
for piece in scene.pieces:
    print(piece.pid, piece.role, piece.box)
    for prim in piece.prims[:8]:
        print("   ", prim.kind, repr(prim.fill), prim.fill_alpha, repr(prim.text[:24]), prim.pts[:2])
