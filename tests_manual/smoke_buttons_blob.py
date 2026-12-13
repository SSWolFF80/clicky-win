"""Smoke: button()/askNext()/blob()/label3d side+follow — вся цепочка.

QJSEngine → марки → build_scene → примитивы. Проверяем:
1. button(x, y, 'текст', {ask}) даёт кликабельную пилюлю (role "ask").
2. askNext([...]) даёт до трёх пилюль рядом.
3. f.blob({balls, sticks}) — метаболы: вершин больше сферы, тело НЕ шар
   (радиусы точек варьируются сильнее, чем у сферы).
4. f.label(..., {side}) — пилюля с ВЫНОСКОЙ-стрелкой (prim line+arrow).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

app = QApplication([])

from clicky_win.draw_js import run_drawing_program

SCREEN = (1920.0, 1080.0)

fails = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        fails.append(name)


# ------------------------------------------------------------- 1. button()
marks, says, err = run_drawing_program("""
button(400, 500, 'а что внутри?', { ask: 'как устроен поршень внутри?' });
""", SCREEN)
check("button(): нет ошибки JS", err is None, str(err))
btn = [m for m in marks if m.get("do") == "button"]
check("button(): марка do=button", len(btn) == 1)
if btn:
    b = btn[0]
    check("button(): текст сохранён", b.get("text") == "а что внутри?")
    check("button(): kind=ask", b.get("kind") == "ask")
    check("button(): ask-вопрос сохранён",
          b.get("value") == "как устроен поршень внутри?")

from clicky_win.draw_scene import build_scene

scene = build_scene("```js\nbutton(400, 500, 'а что внутри?', "
                    "{ ask: 'как устроен поршень?' });\n```", SCREEN)
ask_pieces = [p for p in scene.pieces if p.role == "ask"]
check("button(): кликабельная пилюля в сцене (role=ask)", len(ask_pieces) == 1)
if ask_pieces:
    box = ask_pieces[0].box
    check("button(): зона клика непустая", box[2] > 20 and box[3] > 20,
          f"{box[2]:.0f}x{box[3]:.0f}px")

# ------------------------------------------------------------- 2. askNext()
scene2 = build_scene("```js\naskNext([['а жаба?', 'чем жаба отличается?'], "
                     "['покажи схему', 'нарисуй схему мотора']]);\n```", SCREEN)
ask2 = [p for p in scene2.pieces if p.role == "ask"]
check("askNext(): одна группа пилюль", len(ask2) == 1)
if ask2:
    polys = [p for p in ask2[0].prims if p.role == "ask" and p.kind == "poly"]
    texts = [p for p in ask2[0].prims if p.role == "ask" and p.kind == "text"]
    check("askNext(): две пилюли (тела)", len(polys) == 2, f"{len(polys)}")
    check("askNext(): две подписи", len(texts) == 2, f"{len(texts)}")
    check("askNext(): тексты на месте",
          {t.text for t in texts} == {"а жаба?", "покажи схему"})

# nextQuestions — центр экрана
scene2b = build_scene("```js\nnextQuestions([['что дальше?', 'что дальше?']]);"
                      "\n```", SCREEN)
ask2b = [p for p in scene2b.pieces if p.role == "ask"]
check("nextQuestions(): пилюля по центру",
      len(ask2b) == 1 and abs(ask2b[0].box[1] - 540) < 60,
      f"y={ask2b[0].box[1]:.0f}" if ask2b else "нет")

# ------------------------------------------------------------- 3. blob()
marks3, _s, err3 = run_drawing_program("""
const f = figure(700, 200, 440, 420);
f.blob({ balls: [[0, 0, 0, 55], [0, 55, 10, 38], [-22, 82, 26, 12], [22, 82, 26, 12]],
         sticks: [[-38, -20, 0, -70, -45, 8, 11], [38, -20, 0, 70, -45, 8, 11]],
         mat: 'paint:green' });
say('вот лягушка');
""", SCREEN)
check("blob(balls/sticks): нет ошибки JS", err3 is None, str(err3))

scene3 = build_scene("```js\nconst f = figure(700, 200, 440, 420);\n"
                     "f.blob({ balls: [[0, 0, 0, 55], [0, 55, 10, 38], "
                     "[-22, 82, 26, 12], [22, 82, 26, 12]], sticks: "
                     "[[-38, -20, 0, -70, -45, 8, 11], [38, -20, 0, 70, -45, 8, 11]] "
                     "});\n```", SCREEN)
fig = [p for p in scene3.pieces if p.role == "figure"]
check("blob(balls/sticks): сцена построилась", bool(fig))
if fig:
    tri_count = len(fig[0].prims)
    # одна сфера seg=24 давала ~1152 треугольника; метаболы дают больше
    # и ГЛАВНОЕ — тело нерегулярное
    check("blob(balls/sticks): меш метаболов (не сфера)",
          tri_count > 400, f"{tri_count} прим-полигонов")
    # расстояния вершин от центра варьируются (у сферы — постоянны)
    pts = [p.pts for p in fig[0].prims if p.kind == "poly"]
    if pts:
        import math
        cx = 700 + 220
        cy = 200 + 210
        dists = []
        for tri in pts[:400]:
            for px, py in tri:
                dists.append(math.hypot(px - cx, py - cy))
        spread = (max(dists) - min(dists)) / max(dists) if dists else 0
        check("blob(balls/sticks): тело органическое (радиус гуляет)",
              spread > 0.25, f"разброс радиусов {spread:.2f}")

# одиночный blob = бугристая икосфера, не шар
scene3b = build_scene("```js\nconst f = figure(700, 200, 440, 420);\n"
                      "f.blob({ r: 60, seed: 3, lumps: 0.18 });\n```", SCREEN)
fig3b = [p for p in scene3b.pieces if p.role == "figure"]
check("blob(r): бугристая икосфера построилась", bool(fig3b))
if fig3b:
    import math
    pts = [p.pts for p in fig3b[0].prims if p.kind == "poly"]
    cx, cy = 700 + 220, 200 + 210
    dists = [math.hypot(px - cx, py - cy)
             for tri in pts for px, py in tri]
    spread = (max(dists) - min(dists)) / max(dists) if dists else 0
    check("blob(r): ком, не шар (радиус гуляет)", spread > 0.1,
          f"разброс {spread:.2f}")

# ------------------------------------------------- 4. label3d со стрелками
scene4 = build_scene("```js\nconst f = figure(700, 200, 440, 420);\n"
                     "const p = f.cyl({ r: 40, h: 160, at: [0, 20, 0] });\n"
                     "f.label([0, 120, 0], 'поршень', { side: 'right' });\n"
                     "f.label([0, -60, 0], 'основание', { side: 'left' });\n```",
                     SCREEN)
fig4 = [p for p in scene4.pieces if p.role == "figure"]
check("label3d: сцена с подписями построилась", bool(fig4))
if fig4:
    ties = [p for p in fig4[0].prims
            if p.kind == "line" and p.role == "label-tie"]
    check("label3d: ВЫНОСКИ-стрелки к частям (2 шт)", len(ties) == 2,
          f"{len(ties)}")
    check("label3d: стрелки с наконечниками",
          all(p.arrow for p in ties))
    # стороны разные: одна слева от сцены, другая справа
    if len(ties) == 2:
        xs = [p.pts[0][0] for p in ties]
        stage_l, stage_r = 700, 700 + 440
        lefts = [x for x in xs if x < stage_l]
        rights = [x for x in xs if x > stage_r]
        check("label3d: подписи СБОКУ слева и справа",
              len(lefts) >= 1 and len(rights) >= 1)

print()
if fails:
    print(f"ИТОГ: {len(fails)} FAIL: {fails}")
    sys.exit(1)
print("ИТОГ: все проверки PASS")
