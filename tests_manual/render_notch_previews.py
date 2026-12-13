"""Рендер превью нового нотча (offscreen) — картинки для показа пользователю."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clicky_win.config import load_config  # noqa: E402
from clicky_win.notch import ClickyNotch  # noqa: E402
from clicky_win.overlay import VoiceState  # noqa: E402

OUT = ROOT / "tests_manual" / "out"


def pump(app, seconds: float) -> None:
    import time
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.016)


def main() -> int:
    app = QApplication(sys.argv)
    config = load_config(ROOT / "config.toml")
    config.ui.bubble_hide_seconds = 30
    notch = ClickyNotch(config)
    notch.show_buddy_at_cursor()
    pump(app, 0.4)

    fails = []
    OUT.mkdir(parents=True, exist_ok=True)

    def shot(name: str, open_amount: float = 1.0) -> None:
        # в offscreen-платформе grab/render нестабильны (PySide6-квирк),
        # поэтому рисуем _paint прямо в QImage — он умеет в любой paint device
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        image = QImage(notch.window.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        notch._paint(image, open_amount)
        image.save(str(OUT / name))
        print("saved", name, image.width(), "x", image.height())

    shot("notch_1_idle.png", open_amount=0.0)

    # слушаю: голос на середине
    notch.set_state(VoiceState.LISTENING)
    notch.set_voice_level(0.75)
    pump(app, 0.3)
    shot("notch_2_listening.png")

    # задача: графический план + статус
    notch.set_plan(["собрать список файлов", "найти дубли по размеру", "составить отчёт на чистку"])
    notch.set_plan_progress(1, 1)
    notch.set_state(VoiceState.THINKING)
    notch.update_response_text("делаю: иду по плану — сравниваю размеры файлов")
    pump(app, 0.6)
    h_with_plan = notch.window.height()
    notch.set_plan([])
    pump(app, 0.2)
    if h_with_plan <= notch.window.height():
        fails.append("план не увеличил высоту нотча")
    notch.set_plan(["собрать список файлов", "найти дубли по размеру", "составить отчёт на чистку"])
    notch.set_plan_progress(1, 1)
    pump(app, 0.4)
    shot("notch_3_job_plan.png")

    # отвечено: карточка результата
    notch.set_plan([])
    notch.set_state(VoiceState.TALKING)
    notch.update_response_text(
        "готово: в загрузках 12 дублей на 1.4 ГБ — список в jobs\\20261211-0830\\report.md, "
        "могу почистить, скажи «давай»")
    pump(app, 0.5)
    shot("notch_4_result.png")

    # ошибка
    notch.set_state(VoiceState.ERROR)
    notch.update_response_text("задача не вышла: сервер недоступен")
    pump(app, 0.3)
    shot("notch_5_error.png")

    print("PREVIEWS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
