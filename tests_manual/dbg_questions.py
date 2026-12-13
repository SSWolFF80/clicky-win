import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_scene import build_scene, _split_label, _pipe_parts

body = "100,360:900:как ускорить?|что делать с ошибками?"
print("split:", _split_label(body))
print("pipe:", _pipe_parts(_split_label(body)[1]))

scene = build_scene(f"[QUESTIONS:{body}]", (1920.0, 1080.0))
for piece in scene.pieces:
    print(piece.pid, piece.role, piece.box)
    for prim in piece.prims:
        print("   ", prim.kind, repr(prim.text)[:40], prim.pts[:1])
