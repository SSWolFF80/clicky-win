"""Смок движка рисования: все фигуры оригинала строятся и правятся.

Проверяем то, чего раньше не было: окна-листочки, стикеры, вырезки, легенда,
графики (столбики/линия), таймлайн, spotlight, шаги-биты и ПРАВКИ
(move/moveTo/scale/recolor/erase) — то есть рисунок можно менять по ходу ответа.

  python tests_manual\smoke_draw_pieces.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_pieces import TONES
from clicky_win.draw_scene import build_scene, parse_ops, strip_ops

SCREEN = (1920.0, 1080.0)

FULL = """вот как это устроено.

[POINT:120,80:меню пуск]
[SPOTLIGHT:100,60,240,60]
[FRAME:400,200,300,120:панель]
[RING:120,80,60,40:пуск]
[UNDERLINE:400,340,200]
[STRIKE:400,380,180]
[CHECK:640,340]
[CROSS:700,340]
[NUM:400,420:1]
[TAG:460,420:важно]
[ARROW:700,260,900,260:переход]
[CONNECT:700,300,900,340:связь]
[TRACE:1000,200 1100,240 1050,320 980,280:регион,close]
[WRITE:1000,400:подпись]
[PAPER:400,500,520,320:конвейер|три шага,grid]
[STICKY:960,560:mint:не забыть]
[RECEIPT:400,860,250:список|первое|второе]
[CLIPPING:700,860,340:факт|тело факта|источник]
[LEGEND:1100,880:sky=рост,leaf=спад]
[BARS:1100,500,360,220:цены|10,20,15|янв,фев,мар]
[LINECHART:1100,740,360,120:тренд|3,7,5,9]
[TIMELINE:400,1000,600:2020=старт,2024=финиш]
[SOURCES:1100,1010:вики,отчёт]
"""

EDITS = """[PAPER:400,400,400,200:шаги|,grid]
[ARROW:420,460,700,460]
[BEAT]
[MOVE:arrow1,0,40]
[RECOLOR:arrow1,#E5484D]
[BEAT]
[ERASE:paper1]
[BEAT]
[SCALE:arrow1,1.5]
"""


def main():
    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    print("--- разбор команд ---")
    ops = parse_ops(FULL)
    names = [op.name for op in ops]
    print("   команды:", " ".join(names))
    check("все команды распознаны", len(ops) >= 22)
    check("spotlight найден", "SPOTLIGHT" in names)
    check("графики найдены", "BARS" in names and "LINECHART" in names)
    check("окно-листочек найден", "PAPER" in names)

    print("--- сборка сцены ---")
    scene = build_scene(FULL, SCREEN)
    # подписи-пилюли (в том числе TAG: в оригинале tag() = label()) живут
    # отдельным списком scene.labels, поэтому роли собираем по обоим
    roles = [p.role for p in scene.pieces] + [p.role for p in scene.labels]
    print(f"   фигур: {len(scene.pieces)}, подписей: {len(scene.labels)}, "
          f"роли: {sorted(set(roles))}")
    for need in ("point", "frame", "ring", "arrow", "connect", "trace", "paper",
                 "sticky", "receipt", "clipping", "chart", "timeline", "legend",
                 "num", "tag", "check", "cross", "strike", "underline"):
        check(f"фигура «{need}» построена", need in roles)
    check("примитивов много (рисунок насыщенный)",
          len(scene.all_prims()) > 120)
    check("заголовок листа на месте", any(p.role == "heading" for p in scene.pieces))

    box = scene.box_of_all()
    print(f"   габарит рисунка: {box}")
    check("габарит посчитан", box is not None and box[2] > 300 and box[3] > 300)

    print("--- текст без команд ---")
    clean = strip_ops(FULL)
    print(f"   {clean!r}")
    check("служебные теги убраны из речи",
          "[" not in clean and "PAPER" not in clean)
    check("смысл ответа сохранён", "вот как это устроено" in clean)

    print("--- шаги-биты ---")
    beats_scene = build_scene(EDITS, SCREEN)
    print(f"   шагов: {beats_scene.beats}")
    check("биты распознаны (3+ шага)", beats_scene.beats >= 3)

    print("--- правки ---")
    arrow = next((p for p in beats_scene.pieces if p.role == "arrow"), None)
    check("стрелка после правок на месте", arrow is not None)
    if arrow:
        # стрелка нарисована на y=460, потом MOVE на +40 и SCALE 1.5 вокруг центра
        y_values = [py for prim in arrow.prims for _px, py in prim.pts]
        mid = (min(y_values) + max(y_values)) / 2.0
        print(f"   центр стрелки по y после MOVE: {mid:.1f} (ожидали ~500)")
        check("MOVE сдвинул фигуру вниз", mid > 480)
        check("RECOLOR перекрасил", arrow.color.lower() == "#e5484d")
        check("стрелка окрашена в красный", all(
            (p.stroke or "").lower() in ("", "#e5484d") for p in arrow.prims))
        xs = [px for prim in arrow.prims for px, _py in prim.pts]
        ys = [py for prim in arrow.prims for _px, py in prim.pts]
        span = max(max(xs) - min(xs), max(ys) - min(ys))
        print(f"   длина стрелки после SCALE: {span:.1f} (было 280, ждём ~420)")
        check("SCALE изменил размер", span > 380)

    check("ERASE убрал лист", not any(
        p.role == "paper" for p in beats_scene.pieces))

    print("--- палитра ---")
    check("тона оригинала на месте", TONES["ink"] == "#30333A" and
          TONES["butter"] == "#FFD84D" and len(TONES) >= 19)

    print("SMOKE DRAW PIECES:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
