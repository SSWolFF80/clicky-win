"""Смоук v2-нотча (offscreen): раскрытие, текст, голос, указатель, схлопывание.

Запуск: QT_QPA_PLATFORM=offscreen python tests_manual/smoke_notch.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from clicky_win.config import load_config  # noqa: E402
from clicky_win.overlay import VoiceState  # noqa: E402


def pump(app: QApplication, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


def main() -> int:
    app = QApplication(sys.argv)
    config = load_config(ROOT / "config.toml")
    config.ui.mode = "notch"
    config.ui.bubble_hide_seconds = 1  # чтобы не ждать 25 c в тесте

    from clicky_win.notch import COLLAPSED_W, EXPANDED_W, ClickyNotch

    notch = ClickyNotch(config)
    fails: list[str] = []

    def check(label: str, condition: bool) -> None:
        print(("ok   " if condition else "FAIL ") + label)
        if not condition:
            fails.append(label)

    # 1) показ: окно видно, в свёрнутом виде
    notch.show_buddy_at_cursor()
    notch.set_state(VoiceState.IDLE)
    pump(app, 0.3)
    check("нотч показан", notch.window.isVisible())
    collapsed_w = notch.window.width()
    check("свёрнутая ширина ~300", abs(collapsed_w - COLLAPSED_W) < 12)
    top = notch.window.geometry().top()
    screen_top = app.primaryScreen().availableGeometry().top()
    check("прижат к верхнему краю (с наездом за кромку)",
          screen_top - 20 <= top <= screen_top + 2)

    # 1a) wiring: paintEvent должен реально дёргать _paint с устройством-виджетом.
    #     В v2.2 override потерялся — окно показывалось полностью прозрачным,
    #     и ни один api-тест этого не ловил (PrintWindow давал 0 пикселей).
    from PySide6.QtTest import QTest
    from clicky_win import notch as notch_mod

    seen_devices: list[str] = []
    orig_paint = notch_mod.ClickyNotch._paint

    def spy(self, device, open_amount):
        seen_devices.append(type(device).__name__)
        return orig_paint(self, device, open_amount)

    notch_mod.ClickyNotch._paint = spy
    QTest.qWaitForWindowExposed(notch.window)
    notch.window.update()
    pump(app, 0.4)
    notch_mod.ClickyNotch._paint = orig_paint
    check("paintEvent реально вызывает _paint (wiring живая)",
          any(name != "QImage" for name in seen_devices))

    # 2) текст ответа пружинно раскрывает нотч
    #    (show_text=false — режим «только голос»: текст не показывается и
    #    нотч не раскрывается; здесь проверяем именно показ текста)
    config.ui.show_text = True
    long_text = ("на экране редактор кода и терминал — могу собрать проект, "
                 "объяснить ошибку или найти файл, скажи что нужно")
    notch.update_response_text(long_text)
    pump(app, 0.9)
    check("раскрыт до максимальной ширины", abs(notch.window.width() - EXPANDED_W) < 12)
    check("высота выросла", notch.window.height() > 110)
    check("строк набрано", 1 < len(notch._lines) <= 9)

    # 2b) show_text=false (только голос): текст не показывается, нотч не
    #     раскрывается текстом ответа
    config.ui.show_text = False
    notch.update_response_text(long_text)
    pump(app, 0.5)
    check("только голос: строк нет", notch._lines == [])
    config.ui.show_text = True
    pixmap = notch.window.grab()
    check("кадр не пустой", not pixmap.isNull() and pixmap.width() > 100 and pixmap.height() > 1)
    Path(ROOT / "tests_manual/out").mkdir(parents=True, exist_ok=True)
    pixmap.save(str(ROOT / "tests_manual/out/smoke_notch_open.png"))

    # 3) голос: LISTENING + уровень не роняют отрисовку, лицо слушает
    notch.set_state(VoiceState.LISTENING)
    notch.set_voice_level(0.8)
    pump(app, 0.2)
    notch.window.grab()
    check("listening-кадр снят", True)

    # 4) указатель: полёт стартует от нотча, потом кольцо, потом прятки слоя
    notch.pointer_layer.fly_cursor_to  # noqa: B018 (существует)
    from PySide6.QtCore import QPointF

    notch.fly_cursor_to(QPointF(400, 400), "терминал")
    check("полёт стартовал", notch.pointer_layer._flight is not None)
    check("слой указателя виден", notch.pointer_layer.isVisible())
    pump(app, 1.0)
    check("полёт завершён кольцом", notch.pointer_layer._flight is None
          and notch.pointer_layer._point_center is not None)
    notch.clear_point_indicator()
    check("слой указателя спрятан", not notch.pointer_layer.isVisible())

    # 5) простей: текст истёк — нотч схлопывается, но остаётся виден (пилюля)
    notch.set_state(VoiceState.IDLE)
    notch.clear_response_text()
    notch._maybe_collapse()
    pump(app, 0.7)
    check("схлопнулся обратно", abs(notch.window.width() - COLLAPSED_W) < 12)
    check("пилюля всё ещё видна", notch.window.isVisible())

    # 6) fade_out (трей «Показывать Clicky» выкл) — полностью прячется
    notch.fade_out()
    pump(app, 0.7)
    check("скрыт по fade_out", not notch.window.isVisible())

    print("SMOKE NOTCH:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
