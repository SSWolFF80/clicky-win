"""СКВОЗНОЕ доказательство визуала: реальная модель -> теги -> фигуры на экране.

Это не синтетика: берём настоящую модель 10.10.90.102, настоящий скриншот стола,
спрашиваем так, чтобы ответ требовал схемы, прогоняем ЧЕРЕЗ ВЕСЬ пайплайн
ClickyApp (_on_stream_done → парсер → resolve → set_sketches) и снимаем то, что
реально нарисовано на оверлее — в PNG. Плюс считаем «чернила» (акцентные пиксели).

  QT_QPA_PLATFORM=offscreen python tests_manual/live_pipeline_proof.py
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app import ClickyApp
from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

QUESTION = ("объясни схемой, как связаны папка и файлы внутри неё. "
            "нарисуй рамку папки, рамку файла и стрелку между ними")


def ink(img) -> tuple[int, int]:
    """(акцентные пиксели, яркие пиксели) — грубая мера «что-то нарисовано»."""
    accent = bright = 0
    step = 2
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if r + g + b > 150:
                bright += 1
                if b > 120 and b > r + 25:
                    accent += 1
    return accent, bright


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False     # чтобы картинка была детерминированной

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    overlay.set_state(overlay.state.__class__.IDLE)

    clicky = ClickyApp(config, overlay)
    # без звука: проверяем именно визуал, а не SAPI
    clicky.tts = types.SimpleNamespace(enabled=False,
                                       speak=lambda *a, **k: None,
                                       stop=lambda: None)

    fails: list[str] = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    base = overlay.grab().toImage()
    base_ink = ink(base)
    print("фон оверлея (акцент, яркие):", base_ink)

    started = time.monotonic()
    clicky.trigger_ask(QUESTION)
    deadline = started + 180
    while time.monotonic() < deadline:
        app.processEvents()
        if not clicky.busy and clicky._last_screenshots is not None \
                and time.monotonic() - started > 2.0:
            break
        time.sleep(0.05)

    # дать фигурам «проявиться» (у каждой задержка появления)
    for _ in range(30):
        app.processEvents()
        time.sleep(0.05)

    shots = clicky._last_screenshots or []
    print(f"скриншотов для пайплайна: {len(shots)}")
    print(f"фигур в оверлее: {len(overlay._sketches)}")
    if overlay._sketches:
        kinds = [s["kind"] for s in overlay._sketches]
        print(f"виды фигур: {kinds}")
        print(f"габарит: {overlay._sketch_bbox_global}")
        check("сквозь пайплайн дошли фигуры (стрелки/рамки)", True)
        check("среди фигур есть стрелка (как в оригинале)",
              "arrow" in kinds or "line" in kinds)
        check("среди фигур есть рамка/маркер",
              any(k in ("box", "highlight") for k in kinds))
    else:
        check("сквозь пайплайн дошли фигуры (стрелки/рамки)", False)

    drawn = overlay.grab().toImage()
    accent_after, bright_after = ink(drawn)
    print(f"после ответа (акцент, яркие): {(accent_after, bright_after)}")
    check("на оверлее реально появились чернила",
          accent_after > base_ink[0] + 200)
    check("нарисовано не пусто (ярких пикселей прибавилось)",
          bright_after > base_ink[1] + 400)

    path = OUT / "live_pipeline_sketches.png"
    drawn.save(str(path))
    print("PNG:", path, path.exists())

    print("LIVE PIPELINE PROOF:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
