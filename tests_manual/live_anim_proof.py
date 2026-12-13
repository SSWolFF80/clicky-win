"""Доказательство анимации: рисунок РАСТЁТ во времени (пиксели, не слова).

Берём один набор фигур, «прокручиваем» время кадра и считаем чернила оверлея.
Если это настоящая анимация объяснения, количество чернил должно расти от кадра
к кадру, а в самом начале быть почти нулевым. При старой реализации (фигура
появляется целиком) второй кадр уже совпадал бы с последним.

  QT_QPA_PLATFORM=offscreen python tests_manual\live_anim_proof.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

SHAPES = [
    {"kind": "box", "x": 120, "y": 120, "w": 200, "h": 110},
    {"kind": "text", "x": 135, "y": 250, "text": "папка"},
    {"kind": "box", "x": 460, "y": 120, "w": 200, "h": 110},
    {"kind": "arrow", "x": 330, "y": 175, "x2": 460, "y2": 175},
]


def ink(img) -> int:
    """Сколько пикселей реально закрашено (яркая синева + подпись)."""
    count = 0
    step = 1 if img.width() * img.height() <= 500_000 else 2
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            if c.alpha() < 20:
                continue
            if c.blue() > 110 and c.blue() > c.red() + 20:
                count += 1
            elif c.red() > 200 and c.green() > 170 and c.blue() < 140:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    overlay.set_sketches(SHAPES, step_seconds=0.5)

    frames = []
    for age in (0.0, 0.15, 0.4, 0.8, 1.3, 2.2, 4.0):
        # Сначала даём Qt перерисоваться, и только потом фиксируем момент старта —
        # иначе за время processEvents анимация успевает уехать на десятки мс.
        for _ in range(4):
            app.processEvents()
        overlay._sketch_started = time.monotonic() - age
        img = overlay.grab().toImage()
        count = ink(img)
        frames.append((age, count))
        print(f"   t={age:4.2f} c -> чернил: {count}")
        if abs(age - 0.8) < 0.01:
            img.save(str(OUT / "anim_mid.png"))
        if age >= 4.0:
            img.save(str(OUT / "anim_final.png"))

    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    first, second, mid, last = frames[0][1], frames[1][1], frames[3][1], frames[-1][1]
    check("в кадре 0.00 c рисунка ещё нет", first < 30)
    check("к 0.15 c появился первый штрих", second > first)
    check("к 0.80 c нарисовано заметно больше", mid > second)
    check("к 4 c рисунок полный", last > mid)
    check("чернила растут монотонно", [c for _, c in frames] == sorted(c for _, c in frames))

    growth = last - first
    print(f"итог: чернил {first} -> {last} (прирост {growth}, рост x{last / max(1, first):.1f})")
    check("суммарный прирост существенный", growth > 400)

    overlay.close()
    print("LIVE ANIM PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
