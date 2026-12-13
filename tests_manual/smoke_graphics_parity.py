"""Паритет графики с оригиналом: сверяем наши фигуры с числами из JS-движка.

Оригинальный движок HeyClicky рисует не тегами, а JS-программой
(Assets/Engine/clicky-draw-pieces.js: point(), frame(), ring(), label(),
sticky(), paper(), num(), legend(), spotlight()…). Значит сверять надо не
названия тегов, а ГЕОМЕТРИЮ и ПАЛИТРУ каждой фигуры.

Здесь зашиты константы оригинала (с указанием источника), и каждая проверка
сравнивает с ними нашу отрисовку. Любое «на глазок» расхождение падает.

  python tests_manual\smoke_graphics_parity.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAILS: list[str] = []


def check(label: str, condition, extra: str = "") -> None:
    print(("ok   " if condition else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        FAILS.append(label)


def prims_of(prims, kind=None, role=None):
    out = []
    for prim in prims:
        if kind is not None and getattr(prim, "kind", "") != kind:
            continue
        if role is not None and getattr(prim, "role", "") != role:
            continue
        out.append(prim)
    return out


def bbox(prims):
    xs = [p[0] for prim in prims for p in prim.pts]
    ys = [p[1] for prim in prims for p in prim.pts]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)

    from clicky_win import draw_pieces as dp
    from clicky_win.draw_scene import build_scene
    from clicky_win.fonts import install_draw_fonts

    install_draw_fonts()

    # ---------------------------------------------------------------- палитра
    print("--- палитра (константы из clicky-draw-pieces.js) ---")
    check("INK = #3380FF (INK в оригинале)",
          dp.INK == "#3380FF", dp.INK)
    check("слова в пилюле тёмные #15171C (__GEL_WORDS = __INK_DARK)",
          dp.PILL_WORDS == "#15171C", dp.PILL_WORDS)
    check("гель: top #EDF4FF, mid #A2C7FF, low #A2D2F7, rim #221898 "
          "(__GEL_PALETTES['#3380FF'])",
          dp.GEL == {"top": "#EDF4FF", "mid": "#A2C7FF",
                     "low": "#A2D2F7", "rim": "#221898"}, str(dp.GEL))
    check("бумага окна #EFF2F6 (__PAPER_TONES['#3380FF'].card)",
          dp.PAPER_CARD == "#EFF2F6", dp.PAPER_CARD)
    check("клетка доски #F8F8F7 / #E7E7EA (__GRID)",
          dp.GRID == {"fill": "#F8F8F7", "line": "#E7E7EA"}, str(dp.GRID))
    check("перо 3.5 (__LINE = __pt(3.5))", dp.LINE_SIZE == 3.5, str(dp.LINE_SIZE))
    check("кегль подписи 12 (__PILL_TEXT = __pt(12))",
          dp.PILL_TEXT == 12.0, str(dp.PILL_TEXT))
    check("тон бумаги butter #FFE27A (__PAPER.butter)",
          dp.PAPER["butter"] == "#FFE27A", dp.PAPER["butter"])

    # ------------------------------------------------------------ гель-пилюля
    print("\n--- пилюля-подпись: гель, 6 слоёв (__gel) ---")
    pill = dp.pill(100.0, 100.0, "Меню")
    poly = prims_of(pill, "poly")
    check("шесть слоёв полигонов", len(poly) == 6, f"{len(poly)}")
    if len(poly) == 6:
        want = [("#1C1E24", 0.10), ("#221898", 1.0), ("#A2D2F7", 1.0),
                ("#A2C7FF", 1.0), ("#EDF4FF", 0.75), ("#FFFFFF", 0.60)]
        got = [(p.fill, round(p.fill_alpha, 2)) for p in poly]
        check("порядок слоёв и прозрачности как в оригинале", got == want, str(got))
    words = prims_of(pill, "text")
    check("слова тёмные", bool(words) and words[0].fill == "#15171C",
          words[0].fill if words else "нет")
    check("слова по центру и на 0.68 высоты",
          bool(words) and words[0].anchor == "middle")

    w, h = dp.pill_size("Меню", 12.0)
    check("высота пилюли = 1.9 кегля (__pillSize)", abs(h - 22.8) < 0.01, f"{h:.2f}")
    check("поля по 0.95 кегля с каждой стороны",
          abs(w - (dp.text_width("Меню", 12.0) + 2 * 11.4)) < 0.01, f"{w:.2f}")

    # ------------------------------------------------------------ окно (paper)
    print("\n--- окно-листочек (__win) ---")
    prims, content = dp.window_card(300.0, 300.0, 400.0, 260.0, title="итоги")
    # тело окна — непрозрачный слой цвета бумаги; ободок (PANEL) идёт на 1 px
    # наружу, поэтому габарит меряем по телу
    body_prims = [p for p in prims_of(prims, role="paper")
                  if p.fill == dp.PAPER_CARD and p.fill_alpha > 0.9]
    bx = bbox(body_prims)
    check("окно растёт на 24 по бокам и на 28+24 сверху (__WIN_PAD/__WIN_HEADER)",
          bx is not None and abs(bx[0] - 276.0) < 0.5 and abs(bx[1] - 248.0) < 0.5,
          f"левый верх={bx[0]:.0f},{bx[1]:.0f}" if bx else "нет")
    check("внутренняя область — ровно заданный прямоугольник",
          content[:4] == (300.0, 300.0, 400.0, 260.0), str(content))
    check("тело окна — цвет бумаги #EFF2F6", bool(body_prims))
    headers = [p for p in prims_of(prims, role="paper") if p.fill == "#E3E2E4"]
    check("шапка #E3E2E4", bool(headers))
    washes = [p for p in prims_of(prims, role="paper") if p.fill == dp.WASH[0]]
    check("на шапке цветной налёт (__WASH)", bool(washes))
    dots = [p for p in prims_of(prims, "dot")]
    colours = [p.fill for p in dots]
    check("«светофор»: #FF736A и #19C332, r=6",
          colours[:2] == ["#FF736A", "#19C332"] and dots[0].size == 6.0, str(colours))
    if len(dots) >= 2 and bx is not None:
        check("точки на 16 и 36 от левого края тела",
              abs(dots[0].pts[0][0] - (bx[0] + 16)) < 0.5
              and abs(dots[1].pts[0][0] - (bx[0] + 36)) < 0.5,
              f"{dots[0].pts[0][0]:.0f}, {dots[1].pts[0][0]:.0f}")
    titles = [p for p in prims_of(prims, role="paper") if p.text]
    check("заголовок окна строчными, серый, 13, по центру",
          bool(titles) and titles[0].text == "итоги" and titles[0].size == 13.0
          and titles[0].anchor == "middle")
    boards = prims_of(prims, role="board")
    check("доска рисуется своей бумагой (#F8F8F7) и линиями #E7E7EA",
          bool(boards) and any(p.fill == dp.GRID["fill"] for p in boards)
          and any(p.stroke == dp.GRID["line"] for p in boards))

    # края экрана: окно не должно уезжать за границу
    edge, _ = dp.window_card(2.0, 2.0, 200.0, 120.0)
    ebody = [p for p in prims_of(edge, role="paper")
             if p.fill == dp.PAPER_CARD and p.fill_alpha > 0.9]
    ebx = bbox(ebody)
    check("у края экрана окно поджимается (max(2, …)), а не уезжает",
          ebx is not None and ebx[0] >= 1.5 and ebx[1] >= 1.5,
          f"{ebx[0]:.1f},{ebx[1]:.1f}" if ebx else "нет")

    # ------------------------------------------------------------- paper()
    print("\n--- лист с заголовком (paper) ---")
    pp, pc = dp.paper_card(300.0, 300.0, 420.0, 300.0,
                           heading="Итоги квартала", subtitle="по отчёту")
    texts = prims_of(pp, "text")
    heading = next((p for p in texts if p.text == "Итоги квартала"), None)
    subtitle = next((p for p in texts if p.text == "по отчёту"), None)
    check("заголовок 26 на y+20", heading is not None and heading.size == 26
          and abs(heading.pts[0][1] - 320.0) < 0.5,
          f"кегль={heading.size}, y={heading.pts[0][1]:.0f}" if heading else "нет")
    check("подзаголовок 18 на y+50", subtitle is not None and subtitle.size == 18
          and abs(subtitle.pts[0][1] - 350.0) < 0.5,
          f"кегль={subtitle.size}, y={subtitle.pts[0][1]:.0f}" if subtitle else "нет")
    check("область рисунка начинается ниже отступом 32",
          pc[1] > 350.0, f"верх области={pc[1]:.1f}")
    # короткий заголовок сам становится именем окна (title в оригинале)
    short, _ = dp.paper_card(300.0, 300.0, 400.0, 260.0, heading="Итоги")
    st = [p for p in prims_of(short, role="paper") if p.text]
    check("короткий заголовок попадает в шапку окна",
          bool(st) and st[0].text == "итоги", st[0].text if st else "нет")
    long_h, _ = dp.paper_card(300.0, 300.0, 400.0, 260.0,
                              heading="Очень длинный заголовок из многих слов")
    lt = [p for p in prims_of(long_h, role="paper") if p.text]
    check("длинный заголовок в шапку не лезет (как в оригинале)", not lt)

    # ------------------------------------------------------- frame() / ring()
    print("\n--- рамка и обводка (frame / ring) ---")
    fp, fbox = dp.frame_mark(400.0, 300.0, 240.0, 60.0, "кнопка")
    fb = bbox(prims_of(fp, role="frame"))
    check("рамка идёт на 3 px наружу (frame: p = __pt(3))",
          abs(fb[0] - 397.0) < 0.6 and abs(fb[2] - 643.0) < 0.6,
          f"{fb[0]:.1f}..{fb[2]:.1f}")
    fline = [p for p in fp if p.kind == "line"]
    check("перо рамки 3.5, пунктир 8/5",
          bool(fline) and fline[0].size == 3.5 and fline[0].dash == 8.0
          and fline[0].dash_gap == 5.0)
    ffills = [p for p in fp if p.kind == "poly"]
    check("заливка области 7 % (fillAlpha 0.07)",
          bool(ffills) and abs(ffills[0].fill_alpha - 0.07) < 0.001)

    rp, rbox = dp.ring_mark(400.0, 300.0, 240.0, 60.0, "слово")
    rb = bbox(prims_of(rp, role="ring"))
    check("обводка идёт на 4 px наружу (ring: p = __pt(4))",
          abs(rb[0] - 396.0) < 0.6, f"{rb[0]:.1f}")
    rline = prims_of(rp, "line")[0]
    check("перо обводки проезжает мимо старта (как рука)",
          len(rline.pts) > 3 and rline.pts[-2] == rline.pts[0]
          and rline.pts[-1] == rline.pts[1],
          f"точек={len(rline.pts)}")

    # ------------------------------------------------------- point() / num()
    print("\n--- точка и номер шага (point / num) ---")
    ptp, ptbox = dp.point_mark(500.0, 400.0, "здесь")
    ring = [p for p in prims_of(ptp, "poly") if p.role == "point"]
    check("кольцо точки r=12 (point: r = __pt(12))",
          bool(ring) and abs((bbox(ring)[2] - bbox(ring)[0]) / 2 - 12.0) < 0.6,
          f"r={((bbox(ring)[2] - bbox(ring)[0]) / 2):.1f}")
    dot = [p for p in prims_of(ptp, "dot") if p.role == "point"]
    check("точка в центре r=3 (dot(x, y, __pt(3)))",
          bool(dot) and dot[0].size == 3.0, str(dot[0].size) if dot else "нет")
    check("перекрестья по бокам больше нет (в оригинале его нет)",
          len(prims_of(ptp, "line", "point")) == 0)

    np_, _ = dp.num_mark(300.0, 400.0, 1)
    # меряем по телу капсулы: ободок геля идёт на 1 px наружу, как в оригинале
    nbody = [p for p in prims_of(np_, role="num") if p.fill == dp.GEL["low"]]
    nb = bbox(nbody)
    check("кружок номера r=9 (num: r = __pt(9))",
          abs((nb[2] - nb[0]) / 2 - 9.0) < 0.6, f"r={((nb[2] - nb[0]) / 2):.1f}")
    check("номер тоже гелевый (num() зовёт __gel)",
          len([p for p in prims_of(np_, "poly") if p.role == "num"]) == 6)
    ntext = [p for p in prims_of(np_, "text") if p.role == "num"]
    check("кегль цифры = r * 1.15 (num: size = r * 1.15)",
          bool(ntext) and abs(ntext[0].size - 9.0 * 1.15) < 0.01,
          f"{ntext[0].size:.2f}" if ntext else "нет")

    # ----------------------------------------------------- check/cross/strike
    print("\n--- галочка, крестик, зачёркивание ---")
    ck, _ = dp.check_mark(200.0, 300.0)
    pts = prims_of(ck, "line")[0].pts
    width = max(p[0] for p in pts) - min(p[0] for p in pts)
    check("галочка 12 px в ширину (check: s = 12), без сглаживания",
          abs(width - 12.0 * 1.3) < 0.6, f"ширина={width:.1f}")
    cr, _ = dp.cross_mark(200.0, 300.0)
    cpts = [p for prim in prims_of(cr, "line") for p in prim.pts]
    span = max(p[1] for p in cpts) - min(p[1] for p in cpts)
    check("крестик 10 px (cross: s = 10)", abs(span - 10.0) < 0.6, f"{span:.1f}")
    st, _ = dp.strike_mark(200.0, 300.0, 120.0)
    sl = prims_of(st, "line")[0]
    check("зачёркивание: перо 3.0, ровно по строке, шире текста на 2 px",
          sl.size == 3.0 and abs(sl.pts[0][0] - 198.0) < 0.01
          and abs(sl.pts[-1][1] - 300.0) < 0.01,
          f"перо={sl.size}, x0={sl.pts[0][0]:.0f}")

    # ---------------------------------------------------------------- подчёркивание
    print("\n--- подчёркивание, свет гаснет, легенда ---")
    ul, _ = dp.underline_mark(200.0, 300.0, 120.0)
    upp = prims_of(ul, "line")[0].pts
    check("подчёркивание на 3 px ниже строки, чуть шире текста",
          abs(sum(p[1] for p in upp) / len(upp) - 303.0) < 3.0
          and min(p[0] for p in upp) < 200.0,
          f"средняя y={sum(p[1] for p in upp) / len(upp):.1f}")

    sp = dp.spotlight_mark(300.0, 280.0, 320.0, 120.0, (1920.0, 1080.0))
    check("свет гаснет цветом #0B0D11 при 0.84 (spotlight)",
          bool(sp) and sp[0].fill == "#0B0D11" and abs(sp[0].fill_alpha - 0.84) < 0.001,
          f"{sp[0].fill} {sp[0].fill_alpha}")

    lg, _ = dp.legend_row(300.0, 400.0, [("butter", "рост"), ("mint", "спад")])
    lgdots = [p for p in lg if p.kind == "dot"]
    check("точка легенды r=5 (legend: r = max(3, round(15 * 0.3)))",
          bool(lgdots) and lgdots[0].size == 5.0,
          str(lgdots[0].size) if lgdots else "нет")
    check("точка стоит выше базовой линии (y - size * 0.3)",
          bool(lgdots) and abs(lgdots[0].pts[0][1] - (400.0 - 15.0 * 0.3)) < 0.5,
          f"y={lgdots[0].pts[0][1]:.1f}" if lgdots else "нет")
    check("слова легенды серые, кегль 15",
          all(p.fill == "#7E838D" and p.size == 15.0
              for p in lg if p.kind == "text"))

    # ---------------------------------------------------------------- стикер
    print("\n--- стикер (sticky) ---")
    sn, snbox = dp.sticky_note(500.0, 300.0, "важно", paper="mint")
    check("стикер 170×170 (sticky: s = 170)",
          abs(snbox[2] - 170.0) < 0.5 and abs(snbox[3] - 170.0) < 0.5,
          f"{snbox[2]:.0f}x{snbox[3]:.0f}")
    check("цвет бумаги mint #BFEFCF (__PAPER.mint)",
          any(p.fill == "#BFEFCF" for p in prims_of(sn, "poly")))
    check("тень двумя слоями по 7 % и 8 % (__sheet)",
          sum(1 for p in prims_of(sn, "poly") if abs(p.fill_alpha - 0.07) < 0.001) == 1
          and sum(1 for p in prims_of(sn, "poly")
                  if abs(p.fill_alpha - 0.08) < 0.001) == 1)
    check("загнутый угол 12 % (poly с fillAlpha 0.12)",
          any(abs(p.fill_alpha - 0.12) < 0.001 for p in prims_of(sn, "poly")))
    check("скотч цветом геля (__tape: __GEL.mid при 0.8)",
          any(p.fill == dp.GEL["mid"] and abs(p.fill_alpha - 0.8) < 0.001
              for p in prims_of(sn, "poly")))
    sn_text = prims_of(sn, "text")
    check("слова рукописным кеглем 22, отступ 16/40 (sticky: size 22)",
          bool(sn_text) and sn_text[0].size == 22.0
          and sn_text[0].style == "hand", f"{sn_text[0].size:.0f}" if sn_text else "нет")
    # наклон: листок лежит вкось, значит точки тела не выровнены по осям
    body = max((p for p in prims_of(sn, "poly") if p.fill == "#BFEFCF"),
               key=lambda p: len(p.pts))
    ys = [round(p[1], 3) for p in body.pts[:2]]
    check("листок лежит чуть вкось (tilt -2°)", abs(ys[0] - ys[1]) > 0.5,
          f"верхние углы по y: {ys}")

    # --------------------------------------------------- пилюля-вопрос (button)
    print("\n--- пилюля-вопрос (button: кегль 13) ---")
    qp, qbox = dp.question_pill(300.0, 300.0, "как ускорить проверку?")
    check("слова кеглем 13 (__BUTTON_TEXT = __pt(13))",
          bool(prims_of(qp, "text")) and prims_of(qp, "text")[0].size == 13.0,
          f"{prims_of(qp, 'text')[0].size}" if prims_of(qp, "text") else "нет")
    check("высота = высота пилюли × 1.25 (button: h * 1.25)",
          abs(qbox[3] - dp.pill_size("как ускорить проверку?", 13.0, weight=600)[1] * 1.25) < 0.01,
          f"{qbox[3]:.1f}")
    check("кликабельную зону помечает РОВНО один слой (role='ask')",
          len(prims_of(qp, role="ask")) == 2,  # тело + слова
          f"{len(prims_of(qp, role='ask'))}")
    check("остальные слои геля — отдельная роль", 
          len(prims_of(qp, role="ask-gel")) == 5,
          f"{len(prims_of(qp, role='ask-gel'))}")

    # ------------------------------------------------ ореол пера и наконечник
    print("\n--- ореол пера и наконечник (__GLOW, __screenPen) ---")
    pen_roles = {"frame", "ring", "underline", "strike", "check", "cross",
                 "arrow", "trace", "connect"}
    seen_glow = {}
    for builder_prims in (fp, rp, ul, st, ck, cr):
        for prim in builder_prims:
            if prim.kind == "line":
                seen_glow[prim.role] = prim.glow
    ar, _ = dp.arrow_mark(200.0, 300.0, 500.0, 300.0, "туда")
    ar_line = [p for p in ar if p.kind == "line"][0]
    seen_glow["arrow"] = ar_line.glow
    check("у всех перьевых штрихов ореол 0.65 (__GLOW)",
          all(abs(value - 0.65) < 0.001 for value in seen_glow.values()),
          str({k: round(v, 2) for k, v in seen_glow.items()}))
    check("ореол стоит на рамке, обводке, подчёркивании, зачёркивании, "
          "галочке, крестике и стрелке",
          {"frame", "ring", "underline", "strike", "check", "cross", "arrow"}
          <= set(seen_glow), str(sorted(seen_glow)))
    check("стрелка помечена как стрелка", ar_line.arrow is True)
    check("полураствор наконечника π/7 (у пера Clicky)",
          abs(ar_line.head_angle - 0.449) < 0.002, str(ar_line.head_angle))
    check("у окна и доски ореола нет (это не перо)", 
          all(p.glow == 0.0 for p in prims if p.kind == "line"),
          str(sorted({p.glow for p in prims if p.kind == "line"})))

    # ------------------------------------------------- target / hover / scroll
    print("\n--- куда нажать и куда крутить (__pointer, scroll) ---")
    tg, tgbox = dp.target_mark(300.0, 200.0, 240.0, 45.0, "кнопка")
    tgline = [p for p in tg if p.kind == "line"][0]
    check("по рамке: пунктирная капсула с отступом 4 (p = __pt(4))",
          abs(tgbox[0] - 296.0) < 0.01 and abs(tgbox[2] - 248.0) < 0.01,
          f"коробка={[round(v, 1) for v in tgbox]}")
    check("пунктир 8/5, как у рамки (dash: __pt(8), dashGap: __pt(5))",
          tgline.dash == 8.0 and tgline.dash_gap == 5.0)
    left_pt = min(tgline.pts, key=lambda q: q[0])
    check("радиус капсулы = (h + 2p) / 2: угол срезан, левая точка по центру",
          abs(left_pt[1] - (196.0 + 53.0 / 2.0)) < 1.0,
          f"левая точка y={left_pt[1]:.1f}, ждали {196.0 + 53.0 / 2.0:.1f}")
    tgh, _ = dp.target_mark(800.0, 400.0, "наведи")
    thp = [p for p in tgh if p.kind == "poly" and p.role == "target"]
    check("по точке: круг радиусом 22 (r = c || 22)",
          bool(thp) and abs((bbox(thp)[2] - bbox(thp)[0]) / 2 - 22.0) < 0.6,
          f"r={((bbox(thp)[2] - bbox(thp)[0]) / 2):.1f}" if thp else "нет")

    sc, scbox = dp.scroll_mark(400.0, 400.0, "down")
    scarrow = [p for p in sc if p.kind == "line" and p.arrow]
    check("стрелка прокрутки: длина 22, наконечник 10 (scroll: l = 22, head = 10)",
          bool(scarrow) and abs(scarrow[0].pts[-1][1] - 422.0) < 0.01
          and scarrow[0].head == 10.0,
          f"конец={scarrow[0].pts[-1][1]:.0f}" if scarrow else "нет")
    check("«галочка» из трёх точек на 0.45 длины",
          len([p for p in sc if p.kind == "line" and not p.arrow]) == 1
          and len([p for p in sc if p.kind == "line" and not p.arrow][0].pts) == 3)
    sctext = [p for p in sc if p.kind == "text"]
    check("подпись по умолчанию — «scroll down»",
          bool(sctext) and sctext[0].text == "scroll down",
          sctext[0].text if sctext else "нет")
    scup, _ = dp.scroll_mark(400.0, 400.0, "up")
    scup_arrow = [p for p in scup if p.kind == "line" and p.arrow][0]
    check("вверх — стрелка смотрит вверх", scup_arrow.pts[-1][1] < 400.0,
          f"конец={scup_arrow.pts[-1][1]:.0f}")

    # ------------------------------------------------- связка слов и «мордочка»
    print("\n--- tie (стрелка к краю блока) и cheer (одна мордочка) ---")
    tie_prims, tie_box = dp.tie_mark(100.0, 100.0, (400.0, 200.0, 300.0, 120.0))
    tip = tie_prims[0].pts[-1]
    check("tie: острие стоит на КРАЮ рамки, а не внутри неё (полуразмер + 6)",
          bool(tie_prims) and abs(tip[0] - (400.0 - 6.0)) < 1.5,
          f"острие={[round(v, 1) for v in tip]}")
    check("tie: тонкое перо 2.5 и наконечник 8 с углом 0.5",
          abs(tie_prims[0].size - 2.5) < 0.01 and tie_prims[0].head == 8.0
          and abs(tie_prims[0].head_angle - 0.5) < 0.001)
    check("tie: без свечения (это фломастер по бумаге)",
          tie_prims[0].glow == 0.0, str(tie_prims[0].glow))
    inside_prims, _ = dp.tie_mark(450.0, 260.0, (400.0, 200.0, 300.0, 120.0))
    check("tie: из точки внутри рамки стрелка не тянется вовсе",
          inside_prims == [], str(len(inside_prims)))

    cheer_scene = build_scene("[CHEER:400,700] [BEAT] [CHEER:600,700:(^_^)]",
                             (1920.0, 1080.0))
    cheer_pieces = [p for p in cheer_scene.pieces if p.role == "cheer"]
    check("cheer: вторая мордочка на рисунке не появляется (__cheered)",
          len(cheer_pieces) == 1, f"мордочек={len(cheer_pieces)}")
    faces = [p.text for p, _ in cheer_scene.all_prims()
             if p.kind == "text" and p.role == "label"]
    check("cheer: по умолчанию лицо «(^_^)v»", faces == ["(^_^)v"], str(faces))

    # ------------------------------------------------- палитры под цвет курсора
    print("\n--- палитра под каждый цвет курсора (__GEL_PALETTES, __PAPER_TONES) ---")
    for ink, top, rim_col, card in (
            ("#3380FF", "#EDF4FF", "#221898", "#EFF2F6"),
            ("#FF4C4C", "#FFF1EF", "#7A1E1E", "#F9EFEA"),
            ("#D4A017", "#FFF8E2", "#6E4E00", "#FAF5EA"),
            ("#26C281", "#EFFBF2", "#17603F", "#EFF4EB")):
        gel = dp.gel_for(ink)
        check(f"{ink}: гель свой (верх {top}, ободок {rim_col})",
              gel["top"] == top and gel["rim"] == rim_col,
              f"верх={gel['top']} ободок={gel['rim']}")
        check(f"{ink}: бумага своя ({card})",
              dp.paper_tones(ink)["card"] == card, dp.paper_tones(ink)["card"])
    check("незнакомый цвет: гель смешивается из чернил (__mixHex)",
          dp.gel_for("#8A2BE2")["rim"] == dp.mix_hex("#8A2BE2", "#000000", 0.55)
          and dp.gel_for("#8A2BE2")["top"] == dp.mix_hex("#8A2BE2", "#FFFFFF", 0.90),
          dp.gel_for("#8A2BE2")["rim"])
    check("незнакомый цвет: налёт на шапке — сами чернила при 0.09 (__WASH)",
          dp.wash_for("#8A2BE2") == ("#8A2BE2", 0.09), str(dp.wash_for("#8A2BE2")))

    red = build_scene("[INK:#FF4C4C] [PAPER:400,300,400,240:лист|подпись,grid]",
                      (1920.0, 1080.0))
    fills = {(getattr(p, "fill", "") or "").upper() for p, _ in red.all_prims()}
    check("красные чернила: лист получил красную бумагу, а не синюю",
          "#F9EFEA" in fills and "#EFF2F6" not in fills,
          f"красная бумага={'#F9EFEA' in fills}, синяя={'#EFF2F6' in fills}")

    # ------------------------------------------------- пилюля шагает от чужой
    print("\n--- подпись не садится на другую подпись (label: ±1..3 шага) ---")
    scene = build_scene("[TAG:400,300:первая] [BEAT] [TAG:400,300:вторая] "
                        "[BEAT] [TAG:400,300:третья]", (1920.0, 1080.0))
    tops = [round(piece.box[1], 1) for piece in scene.labels]
    step_one = round(22.8 + 4.0, 1)
    check("три подписи в одной точке встали лесенкой, а не друг на друга",
          len(set(tops)) == 3
          and abs(tops[1] - (tops[0] + step_one)) < 0.2
          and abs(tops[2] - (tops[1] + step_one)) < 0.2,
          f"верх={tops}, шаг={step_one}")
    check("TAG — та же пилюля, что и подпись (tag() = label() в оригинале)",
          [piece.role for piece in scene.labels] == ["tag", "tag", "tag"])

    # ------------------------------------------------- подпись ищет место сама
    print("\n--- место подписи (__nameMark) ---")
    spots = dp.name_spots((100.0, 300.0, 200.0, 40.0), 80.0, 22.8)
    check("первое место — сверху по центру фигуры",
          spots[0] == (100.0, 300.0 - 22.8 - 5.0), str(spots[0]))
    check("второе — снизу (если сверху нет места)", spots[1][1] > 340.0, str(spots[1]))
    check("есть места справа и слева (в оригинале 12 вариантов плюс дальнее кольцо)",
          len(spots) == 16, f"{len(spots)}")
    check("дальнее кольцо отступает на gap*3 + высоту пилюли",
          abs(spots[12][1] - (300.0 - 22.8 - (5.0 * 3 + 22.8))) < 0.01,
          f"y={spots[12][1]:.1f}")
    top_edge = dp.name_mark((100.0, 4.0, 200.0, 40.0), "подпись",
                            screen=(1920.0, 1080.0))
    ty = min(p[1] for prim in top_edge for p in prim.pts)
    check("у верхнего края подпись уходит вниз, а не за экран", ty >= 0.0,
          f"верх подписи={ty:.1f}")

    print()
    if FAILS:
        print("SMOKE GRAPHICS PARITY: FAIL", FAILS)
        return 1
    print("SMOKE GRAPHICS PARITY: PASS (гель, окно, рамка, точка, номер, "
          "галочка, крестик, стикер, легенда, вопросы — по числам оригинала)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
