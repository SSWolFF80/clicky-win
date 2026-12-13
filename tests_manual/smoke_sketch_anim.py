"""Смок анимации объяснения: штрих реально «вырастает», а не появляется целиком.

  python tests_manual\smoke_sketch_anim.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.sketch_anim import (arrow_needs_head, circle_outline, ease_out,
                                    highlight_alpha, polyline_length,
                                    polyline_reveal, progress_at, rect_outline,
                                    shape_timing, text_slide)


def main():
    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # --- 1. штрих растёт постепенно ---
    line = [(0.0, 0.0), (100.0, 0.0)]
    lens = []
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        pts, tip = polyline_reveal(line, t)
        length = polyline_length(pts)
        lens.append(length)
        print(f"     t={t:<5} длина видимого штриха={length:6.1f}")
    check("1) в начале штрих не нарисован", lens[0] < 1.0)
    check("1) в середине нарисована примерно половина", 40 <= lens[2] <= 60)
    check("1) в конце штрих целиком", abs(lens[-1] - 100.0) < 0.5)
    check("1) длина растёт монотонно", lens == sorted(lens))

    # --- 2. рамка обводится по периметру ---
    outline = rect_outline(10, 20, 100, 60)
    perimeter = polyline_length(outline)
    pts, _ = polyline_reveal(outline, 0.5)
    half = polyline_length(pts)
    print(f"     периметр рамки={perimeter:.1f}, при t=0.5 видно={half:.1f}")
    check("2) половина периметра ≈ половина рамки", abs(half - perimeter / 2) < 1.0)
    check("2) рамка замкнута (5 точек)", len(outline) == 5)

    # --- 3. круг чертится дугой ---
    circle = circle_outline(0, 0, 50, segments=36)
    pts, _ = polyline_reveal(circle, 0.25)
    arc = polyline_length(pts) / polyline_length(circle)
    print(f"     доля начерченной окружности при t=0.25 = {arc:.3f}")
    check("3) дуга соответствует доле", 0.20 <= arc <= 0.30)

    # --- 4. наконечник стрелки появляется не сразу ---
    check("4) на 50% наконечника нет", not arrow_needs_head(0.5))
    check("4) на 95% наконечник есть", arrow_needs_head(0.95))

    # --- 5. фигуры идут по очереди, как в рассказе ---
    d0, dur0 = shape_timing(0)
    d1, _ = shape_timing(1)
    d3, _ = shape_timing(3)
    print(f"     задержки: 1-я={d0:.2f} c, 2-я={d1:.2f} c, 4-я={d3:.2f} c")
    check("5) первая фигура начинается сразу", d0 == 0.0)
    check("5) следующие — позже", d0 < d1 < d3)
    check("5) в момент 0 первая ещё не готова", progress_at(0.0, d0, dur0) == 0.0)
    check("5) через 1 c первая готова", progress_at(1.0, d0, dur0) >= 0.99)
    check("5) третья в это время ещё не начата",
          progress_at(0.1, d3, dur0) == 0.0)

    # --- 6. плавность и пределы ---
    check("6) ease_out(0)=0", ease_out(0.0) == 0.0)
    check("6) ease_out(1)=1", ease_out(1.0) == 1.0)
    check("6) ease_out не выходит за границы", ease_out(-5) == 0.0 and ease_out(9) == 1.0)
    check("6) ease_out замедляется к концу", (ease_out(0.5) - ease_out(0.4)) >
          (ease_out(1.0) - ease_out(0.9)))

    # --- 7. подпись всплывает ---
    dy0, a0 = text_slide(0.0)
    dy1, a1 = text_slide(1.0)
    print(f"     подпись: начало dy={dy0:.1f} alpha={a0:.2f}; конец dy={dy1:.1f} alpha={a1:.2f}")
    check("7) в начале подпись смещена вниз и прозрачна", dy0 > 0 and a0 == 0.0)
    check("7) в конце подпись на месте и видна", abs(dy1) < 0.01 and a1 == 1.0)

    # --- 8. маркер пульсирует, но не мигает в ноль ---
    levels = [highlight_alpha(1.0, age) for age in (0.0, 0.4, 0.8, 1.2, 1.6)]
    spread = max(levels) - min(levels)
    print(f"     маркер: уровни={[round(v, 1) for v in levels]}, размах={spread:.1f}")
    check("8) маркер пульсирует", spread > 5.0)
    check("8) маркер не гаснет в ноль", min(levels) > 50.0)

    print("SMOKE SKETCH ANIM:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
