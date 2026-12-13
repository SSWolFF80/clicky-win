"""Рендер доказательств: лягушка / поршень / круговорот — PNG."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win.draw_scene import build_scene

OUT = Path(__file__).resolve().parent / "proof"
OUT.mkdir(exist_ok=True)

SCREEN = (1920.0, 1080.0)

PROGRAMS = {
    "frog": """
const f = figure(760, 180, 400, 460);
const body = f.blob({ balls: [[0, 0, 0, 55], [0, 58, 8, 40], [-24, 88, 26, 12], [24, 88, 26, 12]],
  sticks: [[-42, -18, 0, -78, -50, 8, 11], [42, -18, 0, 78, -50, 8, 11],
           [-14, -52, 10, -30, -120, 14, 9], [14, -52, 10, 30, -120, 14, 9]],
  mat: 'paint:green' });
f.label([0, 88, 26], 'глаза', { side: 'right' });
f.label([0, 0, 0], 'тело', { side: 'left' });
f.label([-78, -50, 8], 'лапка', { side: 'left' });
say('вот лягушка — тело, глаза и лапки');
askNext([['а жаба?', 'чем жаба отличается от лягушки?']]);
""",
    "piston": """
const f = figure(700, 170, 460, 500);
const wall = f.tube({ r: 95, inner: 80, h: 260, at: [0, 60, 0], mat: 'steel' });
const ring = f.torus({ r: 62, tube: 8, at: [0, 120, 0], mat: 'brass' });
const piston = f.cyl({ r: 60, h: 110, at: [0, 60, 0], mat: 'chrome' });
const rod = f.box({ w: 22, h: 130, d: 22, at: [0, -60, 0], rot: [0, 0, 8], mat: 'iron' });
const crank = f.cyl({ r: 55, h: 26, at: [0, -140, 0], axis: 'z', mat: 'steel' });
const motion = f.arrow([[0, -30, 40], [0, -110, 40]], { r: 5 });
f.label([0, 120, 0], 'кольцо', { side: 'right' });
f.label([0, 60, 0], 'поршень', { side: 'left' });
f.label([0, -60, 0], 'шатун', { side: 'right' });
f.label([0, -140, 0], 'коленвал', { side: 'left' });
f.label([0, -70, 40], 'ход', { side: 'right' });
say('поршень ходит в цилиндре, кольцо держит давление, шатун крутит коленвал');
askNext([['а рабочие такты?', 'какие четыре такта у двигателя?']]);
""",
    "cycle": """
paper(430, 160, 640, 460, { title: 'круговорот воды', board: 'grid' });
num(490, 260, 1);
write(530, 262, 'солнце испаряет воду');
arrow([[560, 300], [640, 230]]);
num(810, 250, 2);
write(850, 252, 'пар собирается в облака');
arrow([[900, 300], [980, 380]]);
num(900, 480, 3);
write(940, 482, 'дождь падает на землю');
arrow([[880, 540], [760, 580]]);
num(600, 560, 4);
write(640, 562, 'реки несут воду в океан');
arrow([[560, 540], [480, 420]]);
say('вода ходит по кругу: испарение, облака, дождь, реки');
askNext([['а углерод?', 'расскажи круговорот углерода'], ['почему идёт дождь?', 'откуда берётся дождь?']]);
""",
}


def render(name: str, program: str) -> None:
    scene = build_scene(f"```js\n{program}\n```", SCREEN)
    image = QImage(int(SCREEN[0]), int(SCREEN[1]),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0xFF10141C)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    # рисуем все примитивы сцены в последний бит
    max_beat = max((p.beat for p in scene.pieces + scene.labels), default=0)
    for piece in scene.pieces + scene.labels:
        for prim in piece.prims:
            if prim.kind == "poly" and prim.fill:
                painter.setPen(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor(prim.fill))
                pts = [__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(x, y) for x, y in prim.pts]
                if len(pts) >= 3:
                    painter.drawPolygon(pts)
            elif prim.kind == "text":
                painter.setPen(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor("#FFFFFF"))
                painter.setFont(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont("Segoe UI", 12))
                painter.drawText(int(prim.pts[0][0]), int(prim.pts[0][1]), prim.text or "")
    painter.end()
    path = OUT / f"{name}.png"
    image.save(str(path))
    pieces = len(scene.pieces) + len(scene.labels)
    print(f"{name}: {pieces} фигур, {path.name} сохранён")


for name, program in PROGRAMS.items():
    render(name, program)
print("готово")
