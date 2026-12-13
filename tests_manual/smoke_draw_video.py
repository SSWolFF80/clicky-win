"""Проверка «Сохранить рисунок как видео» — фича оригинала, которой у нас не было.

Рисуем сцену, записываем её в MP4 и проверяем не «файл создан», а что видео
настоящее: несколько кадров, разные картинки (рисунок растёт), размер осмысленный.

  QT_QPA_PLATFORM=offscreen python tests_manual\smoke_draw_video.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.draw_video import (find_ffmpeg, record_drawing, scene_duration,
                                   scene_frame)
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"

PROGRAM = """[PAPER:200,160,520,300:как это работает|три шага,grid]
[BEAT]
[BARS:240,260,440,160:данные|6,12,9|а,б,в]
[BEAT]
[STICKY:760,200:sky:важное]
[BEAT]
[ARROW:240,500,700,500:к выводу]
"""


def ink(image) -> int:
    count = 0
    for y in range(0, image.height(), 3):
        for x in range(0, image.width(), 3):
            if image.pixelColor(x, y).alpha() > 30:
                count += 1
    return count


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    scene = build_scene(PROGRAM, (1920.0, 1080.0))
    overlay.set_drawing(scene.all_prims(), beats=scene.beats, step_seconds=0.35,
                        piece_roles={p.pid: p.role for p in scene.pieces})
    for _ in range(6):
        app.processEvents()

    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    print(f"ffmpeg: {find_ffmpeg()}")
    duration = scene_duration(overlay)
    print(f"длительность показа: {duration:.2f} c")

    # кадры на разном времени должны отличаться — иначе анимации в видео нет
    # фон прозрачный, поэтому считаем именно нарисованные пиксели
    first = scene_frame(overlay, age=0.05, width=900, height=620)
    middle = scene_frame(overlay, age=duration * 0.5, width=900, height=620)
    last = scene_frame(overlay, age=duration, width=900, height=620)
    counts = (ink(first), ink(middle), ink(last))
    print(f"   «чернил» по кадрам: {counts}")
    check("в начале рисунка почти нет", counts[0] < counts[2])
    check("к концу рисунок дорисован", counts[2] > counts[0] * 1.5)
    OUT.mkdir(exist_ok=True)
    last.save(str(OUT / "video_last_frame.png"))

    target = OUT / "drawing.mp4"
    if target.exists():
        target.unlink()
    result = record_drawing(overlay, target, fps=24, hold_seconds=1.0)
    print(f"   результат: {result}")
    check("запись выполнена", bool(result.get("ok")), str(result.get("reason", "")))
    check("кадров много", int(result.get("frames", 0)) >= 20,
          f"{result.get('frames')} кадров")
    if result.get("encoder", "").startswith("ffmpeg"):
        size = target.stat().st_size if target.exists() else 0
        print(f"   файл: {target} — {size / 1024:.0f} КБ")
        check("видеофайл не пустой", size > 20_000, f"{size} байт")
        check("это MP4 (сигнатура ftyp)",
              target.read_bytes()[:12].find(b"ftyp") >= 0)
    else:
        folder = Path(result.get("path", ""))
        frames = list(folder.glob("*.png")) if folder.is_dir() else []
        print(f"   кадры: {folder} — {len(frames)} PNG")
        check("кадры сохранены", len(frames) >= 10)

    overlay.clear_drawing()
    overlay.close()
    print("SMOKE DRAW VIDEO:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
