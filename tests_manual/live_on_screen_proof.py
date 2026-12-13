"""Живое доказательство ①+②(3D) на РЕАЛЬНОМ рабочем столе.

Ставит настоящий оверлей Clicky (слой указателя поверх экрана), по реальной точке
берёт РЕАЛЬНУЮ рамку элемента через UI Automation (①) и рисует скетчи в лёгкой
3D-сцене (②), которая «дышит». Затем делает ДВА снимка реального экрана с шагом
0.55 c и считает изменившиеся пиксели: если скетчи объёмно двигаются — разница
большая; плоский слой дал бы ~ноль. Плюс проверка, что рамка ① реально на экране.

  python tests_manual/live_on_screen_proof.py

Сохраняет tests_manual/out/live_proof.png (кадр B) и live_proof_a.png (кадр A).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QGuiApplication, QImage

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay
from clicky_win.pointing import (ScreenShot, parse_point_tag, parse_sketch_tags,
                                 resolve_point_to_screen, resolve_sketch_to_physical)
from clicky_win.app import ClickyApp
from clicky_win.uia import element_frame_at
from clicky_win.win_zorder import force_topmost

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


def grab(app) -> QImage:
    import mss
    with mss.mss() as sct:
        mon = sct.monitors[1]
        img = sct.grab({"left": mon["left"], "top": mon["top"],
                        "width": mon["width"], "height": mon["height"]})
        qimg = QImage(img.rgb, img.width, img.height, img.width * 3,
                      QImage.Format.Format_RGB888)
        return qimg.copy()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")

    screen = QGuiApplication.primaryScreen()
    geo = screen.geometry()
    dpr = screen.devicePixelRatio()
    phys_w, phys_h = round(geo.width() * dpr), round(geo.height() * dpr)
    shot = ScreenShot(index=1, origin_x=0, origin_y=0, width=geo.width(), height=geo.height(),
                      capture_width=phys_w, capture_height=phys_h, is_primary=True, jpeg_bytes=b'')

    model_answer = ("вот кнопка «Пуск» — она внизу слева. держи её, дальше меню приложений. "
                    "[POINT:35,1056:кнопка Пуск]"
                    "[SKETCH:arrow 300,1000 70,1050]"
                    "[SKETCH:highlight 0,1032 120,48]"
                    "[SKETCH:text 150,985|меню Пуск тут]"
                    "[SKETCH:circle 360,960 70]")

    text_wo_sketch, sketch_shapes = parse_sketch_tags(model_answer)
    parsed = parse_point_tag(text_wo_sketch)
    _, phys_point = resolve_point_to_screen(parsed, [shot])
    phys_sketches = resolve_sketch_to_physical(sketch_shapes, [shot], parsed.screen_number)
    log_sketches = ClickyApp._sketches_logical(phys_sketches)
    frame_phys = element_frame_at(*phys_point) if phys_point else None
    frame_log = ClickyApp._element_frame_logical(*phys_point) if phys_point else None
    log_point = ClickyOverlay.physical_to_logical_global(*phys_point)
    print('phys_point:', phys_point)
    print('UIA frame (physical):', frame_phys)
    print('frame (logical):', None if frame_log is None else
          (round(frame_log.x()), round(frame_log.y()), round(frame_log.width()), round(frame_log.height())))
    print('sketches (logical):', len(log_sketches))

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_sketches(log_sketches)
    overlay._sketch_started = time.monotonic() - 2.0
    if log_point is not None:
        overlay.show_point_indicator(log_point, parsed.label, frame_log)
    overlay.show()
    force_topmost(overlay)
    for _ in range(16):
        app.processEvents(); time.sleep(0.05); force_topmost(overlay)

    frame_a = grab(app)
    frame_a.save(str(OUT / "live_proof_a.png"))
    for _ in range(12):            # ~0.55 c: другая фаза «дыхания» сцены
        app.processEvents(); time.sleep(0.05)
    frame_b = grab(app)
    png = OUT / "live_proof.png"
    frame_b.save(str(png))

    overlay.clear_sketches(); overlay.close()

    # ① есть ли синяя рамка на полосе панели задач
    def band_blue(img, y0, y1):
        blue = 0
        for y in range(y0, min(y1, img.height()), 2):
            for x in range(0, min(y0 and 0 or 0, 0)):  # noop guard
                pass
            for x in range(0, img.width(), 2):
                c = img.pixelColor(x, y)
                if c.blue() > 150 and c.blue() - c.red() > 40:
                    blue += 1
        return blue
    w = min(frame_a.width(), frame_b.width())
    h = min(frame_a.height(), frame_b.height())
    tb_blue = band_blue(frame_b, 1032, min(1080, h)) if h > 1032 else 0

    # ② разница двух кадров = 3D-движение скетчей
    changed = changed_left = 0
    for y in range(900, h, 2):     # зона скетчей (низ экрана)
        for x in range(0, w, 2):
            ca = frame_a.pixelColor(x, y); cb = frame_b.pixelColor(x, y)
            if abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue()) > 60:
                changed += 1
                if x < w // 2:
                    changed_left += 1

    print(f'① рамка на полосе панели задач: синий={tb_blue} px (на экране)')
    print(f'② изменившихся пикселей между кадрами A/B (зона скетчей): {changed} (левая половина: {changed_left})')
    print('screen grab:', png, frame_b.save(str(png)))

    frame_drawn = frame_phys is not None
    motion = changed_left > 120      # 3D реально шевелит скетчи (все слева от центра)
    ok = frame_drawn and tb_blue > 300 and motion
    print("LIVE PROOF 3D:", "PASS" if ok else "ПРОБЛЕМА")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
