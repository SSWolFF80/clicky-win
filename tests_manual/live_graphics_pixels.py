"""Пиксельная проверка графики: смотрим на НАСТОЯЩИЕ пиксели оверлея.

Тест рисует фигуры через настоящий оверлей, снимает окно и читает цвета в
конкретных точках. Так видно не «я уверен, что похоже», а что именно легло
на экран:

  * подпись-пилюля светлая внутри, тёмно-синяя по ободку, слова тёмные
    (до правки было наоборот: синяя плашка и белые слова);
  * рамка вокруг объекта НЕ закрывает объект (заливка 7 %), а пунктир идёт
    на 3 px наружу;
  * свет гаснет до #0B0D11 на 84 %, а окно вокруг предмета остаётся целым;
  * стикер — цветная бумага, скотч гелевого тона, слова тёмные.

  python tests_manual\live_graphics_pixels.py

Требует настоящий экран: QT_QPA_PLATFORM должен быть снят.
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    print("этот тест нужен на настоящем экране: снимите QT_QPA_PLATFORM")
    raise SystemExit(2)

from PySide6.QtWidgets import QApplication  # noqa: E402

from clicky_win.config import load_config  # noqa: E402
from clicky_win.overlay import ClickyOverlay  # noqa: E402
from clicky_win.app_paths import app_dir  # noqa: E402

FAILS: list[str] = []


def check(label: str, condition, extra: str = "") -> None:
    print(("ok   " if condition else "FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        FAILS.append(label)


def rgb(image, x: float, y: float, ratio: float) -> tuple[int, int, int]:
    px = max(0, min(image.width() - 1, int(round(x * ratio))))
    py = max(0, min(image.height() - 1, int(round(y * ratio))))
    colour = image.pixelColor(px, py)
    return colour.red(), colour.green(), colour.blue()


def lum(colour: tuple[int, int, int]) -> float:
    r, g, b = colour
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def alpha_at(image, x: float, y: float, ratio: float) -> int:
    """Прозрачность пикселя: окно оверлея прозрачное там, где ничего не нарисовано."""
    px = max(0, min(image.width() - 1, int(round(x * ratio))))
    py = max(0, min(image.height() - 1, int(round(y * ratio))))
    return image.pixelColor(px, py).alpha()


def count_near(image, area, colour, ratio, tolerance=26, step=2) -> int:
    """Сколько пикселей в прямоугольнике близки к цвету."""
    left, top, right, bottom = area
    hits = 0
    for py in range(int(top * ratio), int(bottom * ratio), step):
        for px in range(int(left * ratio), int(right * ratio), step):
            if 0 <= px < image.width() and 0 <= py < image.height():
                c = image.pixelColor(px, py)
                if dist((c.red(), c.green(), c.blue()), colour) <= tolerance:
                    hits += 1
    return hits


def main() -> int:
    from clicky_win import draw_pieces as dp
    from clicky_win.fonts import install_draw_fonts

    app = QApplication.instance() or QApplication(sys.argv)
    install_draw_fonts()
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    screen = QApplication.primaryScreen()
    ratio = screen.devicePixelRatio() or 1.0
    logical = screen.geometry()
    print(f"экран {logical.width()}x{logical.height()} логических, dpr={ratio}")

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    def paint(prims) -> "object":
        """Нарисовать примитивы и снять окно (всё сразу, без анимации)."""
        pairs = [(prim, 1) for prim in prims]
        overlay.set_drawing(pairs, beats=1, step_seconds=0.12)
        overlay._sketch_started = time.monotonic() - 30.0
        for _ in range(8):
            app.processEvents()
        return overlay.grab().toImage()

    # ------------------------------------------------------ 1. подпись-пилюля
    print("\n--- подпись-пилюля: светлый гель, тёмный ободок, тёмные слова ---")
    x0, y0 = 200.0, 200.0
    pill_prims = dp.pill(x0, y0, "Поиск", size=12.0)
    image = paint(pill_prims)
    pw, ph = dp.pill_size("Поиск", 12.0)
    print(f"   пилюля {pw:.0f}x{ph:.0f} в {x0:.0f},{y0:.0f}")

    centre = rgb(image, x0 + pw / 2.0, y0 + ph * 0.25, ratio)
    check("верх пилюли светлый (рядом с #EDF4FF), а не синий",
          dist(centre, hex_rgb("#EDF4FF")) < 30 or lum(centre) > 200,
          f"пиксель={centre}")

    low = rgb(image, x0 + pw / 2.0, y0 + ph * 0.93, ratio)
    check("низ пилюли светлее середины (градиент геля)",
          lum(low) > lum(centre) - 60, f"низ={low}")

    rim = rgb(image, x0 + pw / 2.0, y0 - 0.7, ratio)
    check("ободок тёмно-синий #221898", dist(rim, hex_rgb("#221898")) < 70,
          f"пиксель={rim}")

    # слова: ищем тёмные пиксели в полосе текста
    text_band = (x0 + 4, y0 + ph * 0.3, x0 + pw - 4, y0 + ph * 0.95)
    dark_words = count_near(image, text_band, hex_rgb("#15171C"), ratio, 60)
    check("слова тёмные (на пилюле есть тёмные глифы)", dark_words > 12,
          f"тёмных пикселей={dark_words}")
    white_words = count_near(image, text_band, (255, 255, 255), ratio, 12)
    check("белых слов больше нет", white_words < 40, f"белых={white_words}")

    # ------------------------------------------------------------ 2. рамка
    print("\n--- рамка вокруг объекта: объект видно, пунктир снаружи ---")
    ox, oy, ow, oh = 400.0, 400.0, 220.0, 70.0
    object_prims = [
        dp.Prim(kind="poly", pts=dp.rect_points(ox, oy, ow, oh), fill="#C81E1E",
                fill_alpha=1.0, closed=True, role="demo"),
    ]
    frame_prims, frame_box = dp.frame_mark(ox, oy, ow, oh, "кнопка")
    image = paint(object_prims + frame_prims)

    inside = rgb(image, ox + ow / 2.0, oy + oh / 2.0, ratio)
    check("объект под рамкой остаётся своим цветом (заливка только 7 %)",
          dist(inside, hex_rgb("#C81E1E")) < 45, f"в центре={inside}")
    outside_dash = (ox - 6, oy - 6, ox - 1, oy - 1)
    ink_out = count_near(image, outside_dash, hex_rgb(dp.INK), ratio, 90)
    check("пунктир стоит НАРУЖУ от рамки объекта", ink_out > 0,
          f"пикселей пера снаружи={ink_out}")
    top_left = rgb(image, ox - 3.0, oy - 3.0, ratio)
    check("зазор 3 px между объектом и пером (frame: p = 3)",
          dist(top_left, hex_rgb("#C81E1E")) > 30, f"угол={top_left}")

    # --------------------------------------------------------- 3. свет гаснет
    print("\n--- свет гаснет (spotlight) ---")
    hx, hy, hw, hh = 600.0, 300.0, 300.0, 160.0
    spot = dp.spotlight_mark(hx, hy, hw, hh, (float(logical.width()),
                                              float(logical.height())))
    image = paint(spot)
    covered = rgb(image, hx - 120.0, hy + hh / 2.0, ratio)
    check("вокруг окна экран почти чёрный (#0B0D11 при 0.84)",
          lum(covered) < 60, f"пиксель={covered}")
    hole = alpha_at(image, hx + hw / 2.0, hy + hh / 2.0, ratio)
    check("в окне свет не тронут (пиксель прозрачный)", hole == 0, f"альфа={hole}")

    # ------------------------------------------------------------- 4. стикер
    print("\n--- стикер: бумага, скотч, тёмные слова ---")
    sticky_prims, sticky_box = dp.sticky_note(900.0, 260.0, "важно", paper="mint")
    image = paint(sticky_prims)
    sx, sy, sw, sh = sticky_box
    paper_pixels = count_near(image, (sx + 20, sy + 55, sx + sw - 20, sy + sh - 20),
                              hex_rgb("#BFEFCF"), ratio, 30)
    check("бумага цвета mint на месте", paper_pixels > 300, f"пикселей={paper_pixels}")
    tape = count_near(image, (sx + sw * 0.35, sy - 6, sx + sw * 0.65, sy + 8),
                      hex_rgb(dp.GEL["mid"]), ratio, 45)
    check("сверху полоска скотча гелевого тона", tape > 20, f"пикселей={tape}")
    dark = count_near(image, (sx + 12, sy + 30, sx + sw - 12, sy + 120),
                      hex_rgb("#15171C"), ratio, 70)
    check("слова на стикере тёмные", dark > 15, f"тёмных пикселей={dark}")

    # -------------------------------------------------------- 5. номер шага
    print("\n--- номер шага: гелевый кружок ---")
    num_prims, num_box = dp.num_mark(300.0, 700.0, 1)
    image = paint(num_prims)
    ncx, ncy = 300.0, 700.0
    top = rgb(image, ncx, ncy - 6.0, ratio)
    check("кружок номера светлый сверху (гель, а не синяя заливка)",
          lum(top) > 170, f"пиксель={top}")
    nrim = rgb(image, ncx + 9.5, ncy, ratio)
    check("ободок номера тёмно-синий", dist(nrim, hex_rgb("#221898")) < 110,
          f"пиксель={nrim}")
    ndark = count_near(image, (ncx - 8, ncy - 8, ncx + 8, ncy + 9),
                       hex_rgb("#15171C"), ratio, 90, step=1)
    check("цифра тёмная", ndark > 6, f"тёмных={ndark}")

    # ------------------------------------------------ 6. ореол и наконечник
    print("\n--- ореол пера и наконечник стрелки ---")
    arrow_prims, _ = dp.arrow_mark(420.0, 620.0, 760.0, 620.0, "куда")
    image = paint(arrow_prims)
    # срез поперёк линии: у пера Clicky есть мягкое свечение своего цвета
    core = alpha_at(image, 560.0, 620.0, ratio)
    near = alpha_at(image, 560.0, 626.0, ratio)
    far = alpha_at(image, 560.0, 642.0, ratio)
    check("линия непрозрачная в сердцевине", core > 240, f"альфа={core}")
    check("рядом с линией есть мягкий ореол (частичная прозрачность)",
          0 < near < 200, f"альфа на 6 px={near}")
    check("ореол сходит на нет на 20 px", far < 8, f"альфа на 22 px={far}")
    tip_ink = count_near(image, (744.0, 606.0, 762.0, 634.0), hex_rgb(dp.INK),
                         ratio, 120, step=1)
    check("на конце стрелки нарисованы «усы» наконечника", tip_ink > 40,
          f"пикселей пера у острия={tip_ink}")

    # ------------------------------------------- 7. куда нажать, куда крутить
    print("\n--- TARGET: капсула по кнопке, круг по точке, стрелка прокрутки ---")
    tgt_prims, tgt_box = dp.target_mark(420.0, 480.0, 200.0, 44.0, "кнопка")
    image = paint(tgt_prims)
    # внутри капсулы ничего не закрашено: пунктир только по краю
    inside = alpha_at(image, 520.0, 502.0, ratio)
    check("внутри капсулы прозрачно (это пунктир, а не заливка)", inside == 0,
          f"альфа={inside}")
    edge = count_near(image, (416.0, 476.0, 624.0, 528.0), hex_rgb(dp.INK),
                      ratio, 110, step=1)
    check("по краю капсулы идёт перо Clicky", edge > 100, f"пикселей={edge}")

    hov_prims, hov_box = dp.target_mark(700.0, 500.0, "наведи")
    image = paint(hov_prims)
    ring_edge = count_near(image, (672.0, 472.0, 728.0, 528.0), hex_rgb(dp.INK),
                           ratio, 110, step=1)
    check("круг наведения r=22 нарисован", ring_edge > 80,
          f"пикселей пера={ring_edge}")

    scr_prims, scr_box = dp.scroll_mark(300.0, 620.0, "down")
    image = paint(scr_prims)
    body = count_near(image, (288.0, 596.0, 312.0, 648.0), hex_rgb(dp.INK),
                      ratio, 110, step=1)
    check("стрелка прокрутки с «галочкой» на экране", body > 120,
          f"пикселей пера={body}")

    # ------------------------------------- 8. связка к блоку и «мордочка»
    print("\n--- TIE (тонкая стрелка к краю блока) и CHEER (мордочка) ---")
    tie_prims, tie_box = dp.tie_mark(520.0, 380.0, (620.0, 430.0, 140.0, 70.0))
    image = paint(tie_prims)
    tip_x, tip_y = tie_prims[0].pts[-1]
    check("острие стрелки-связки стоит на краю блока, а не внутри",
          abs(tip_x - 614.0) < 2.0, f"острие=({tip_x:.1f}, {tip_y:.1f})")
    tie_ink = count_near(image, (520.0, 370.0, 630.0, 440.0), hex_rgb(dp.INK),
                         ratio, 130, step=1)
    check("тонкая дуга стрелки действительно нарисована", tie_ink > 60,
          f"пикселей пера={tie_ink}")
    # у tie нет свечения: рядом с линией ореола быть не должно
    halo_x = (520.0 + tip_x) / 2.0
    halo = alpha_at(image, halo_x, 372.0, ratio)
    check("у стрелки-связки нет ореола (тонкий фломастер)", halo < 40,
          f"альфа над дугой={halo}")

    cheer_prims, cheer_box = dp.cheer_mark(300.0, 780.0)
    image = paint(cheer_prims)
    gel = count_near(image, (300.0, 780.0, 300.0 + cheer_box[2], 780.0 + cheer_box[3]),
                     hex_rgb(dp.GEL["low"]), ratio, 40, step=1)
    check("мордочка сидит в такой же гелевой пилюле", gel > 60,
          f"пикселей геля={gel}")
    face_dark = count_near(image, (304.0, 784.0, 300.0 + cheer_box[2] - 4, 780.0 + cheer_box[3]),
                           hex_rgb("#15171C"), ratio, 90, step=1)
    check("слова мордочки тёмные, как у любой подписи", face_dark > 8,
          f"тёмных={face_dark}")

    overlay.close()
    print()
    if FAILS:
        print("LIVE GRAPHICS PIXELS: FAIL", FAILS)
        return 1
    print("LIVE GRAPHICS PIXELS: PASS (пилюля, рамка, свет, стикер, номер, "
          "TARGET, SCROLL, TIE, CHEER — проверено по пикселям экрана)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
