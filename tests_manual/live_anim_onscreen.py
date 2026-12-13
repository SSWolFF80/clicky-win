"""Анимация объяснения НА РЕАЛЬНОМ РАБОЧЕМ СТОЛЕ: серия кадров mss во времени.

Показывает, что пользователь видит не мгновенную картинку, а постепенную
прорисовку: снимаем настоящий экран несколько раз подряд и считаем чернила.
Рост от кадра к кадру = рисунок действительно рисуется на глазах.

  python tests_manual\live_anim_onscreen.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mss
import mss.tools
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

# Координаты в логических пикселях оверлея; попадём в левую верхнюю часть экрана.
SHAPES = [
    {"kind": "box", "x": 140, "y": 160, "w": 240, "h": 130},
    {"kind": "text", "x": 150, "y": 305, "text": "папка"},
    {"kind": "box", "x": 520, "y": 160, "w": 240, "h": 130},
    {"kind": "text", "x": 530, "y": 305, "text": "файл"},
    {"kind": "arrow", "x": 380, "y": 225, "x2": 520, "y2": 225},
]

REGION = {"left": 100, "top": 120, "width": 720, "height": 340}


def ink_from_shot(img) -> int:
    """Сколько «чернильных» пикселей в кадре реального экрана."""
    count = 0
    step = 1 if img.width * img.height <= 400_000 else 2
    pixels = img.rgb
    width, height = img.size
    for y in range(0, height, step):
        row = y * width * 3
        for x in range(0, width, step):
            idx = row + x * 3
            r, g, b = pixels[idx], pixels[idx + 1], pixels[idx + 2]
            if b > 130 and b > r + 25:
                count += 1
            elif r > 210 and g > 180 and b < 150:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(8):
        app.processEvents()

    # фон: та же область БЕЗ рисунков
    with mss.mss() as sct:
        base_shot = sct.grab(REGION)
    base_ink = ink_from_shot(base_shot)
    print(f"фон области: чернил={base_ink}")

    overlay.set_sketches(SHAPES, step_seconds=0.55)

    frames = []
    samples = [(0.12, "a"), (0.5, "b"), (1.1, "c"), (1.9, "d"), (3.2, "e")]
    for target_age, tag in samples:
        # ждём, пока анимация дойдёт до нужного момента
        while True:
            age = time.monotonic() - overlay._sketch_started
            if age >= target_age:
                break
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        with mss.mss() as sct:
            shot = sct.grab(REGION)
        count = ink_from_shot(shot)
        age_now = time.monotonic() - overlay._sketch_started
        frames.append((age_now, count))
        mss.tools.to_png(shot.rgb, shot.size, output=str(OUT / f"anim_onscreen_{tag}.png"))
        print(f"   t={age_now:4.2f} c -> чернил на экране: {count}")

    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    counts = [c for _, c in frames]
    deltas = [c - base_ink for c in counts]      # вклад именно рисунка, без фона
    first, last = deltas[0], deltas[-1]
    print(f"вклад рисунка поверх фона: {deltas}")
    check("на фоне появился рисунок", first > 200)
    check("рисунок на экране растёт постепенно", last > first)
    check("вклад рисунка растёт монотонно", deltas == sorted(deltas))
    check("к концу рисунок заметно богаче старта", last > first + 1500)

    growth = last - first
    print(f"итог на реальном столе: вклад {first} -> {last} (прирост {growth}), "
          f"фон={base_ink}")
    print("кадры:", OUT / "anim_onscreen_a.png", "…", OUT / "anim_onscreen_e.png")

    overlay.clear_sketches()
    overlay.close()
    print("LIVE ANIM ONSCREEN:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
