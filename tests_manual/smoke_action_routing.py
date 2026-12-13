"""Смоук трёх новых поведений (после жалобы «кликни — не делает»):

1. «кликни/нажми» из голоса уходит АГЕНТУ с инструментами (drive оригинала),
   а не в чат без инструментов. Проверяем на мок-сервере: чат отвечает
   текстом без tool_calls; агент — дергает JobRunner.start.
2. show_text=false — бабл/нотч не показывают текст ответа (только голос);
   ошибки показываются.
3. прищёлкивание точки: берём БЛИЖАЙШИЙ одноимённый элемент и только в
   радиусе 160 px (раньше улетало через всё окно).

Запуск:  .venv\\Scripts\\python.exe tests_manual\\smoke_action_routing.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import time

from PySide6.QtWidgets import QApplication

qt_app = QApplication(sys.argv)


def main() -> int:
    failures: list[str] = []

    from clicky_win.app import ClickyApp
    from clicky_win.config import AppConfig
    from clicky_win.overlay import ClickyOverlay, VoiceState

    # ---- 1. маршрутизация «кликни» -> агент ----
    config = AppConfig()
    config.speech.tts_provider = "none"
    config.ui.show_text = True
    overlay = ClickyOverlay(config)
    clicky = ClickyApp(config, overlay, tray=None)

    # перехватываем старт задачи агенту
    started_prompts: list[str] = []
    original_start_job = clicky.start_job

    def fake_start_job(prompt: str) -> bool:
        started_prompts.append(prompt)
        return True

    clicky.start_job = fake_start_job  # type: ignore[method-assign]

    clicky.trigger_ask("кликни на кнопку создать в блокноте")
    if started_prompts != ["кликни на кнопку создать в блокноте"]:
        failures.append(f"«кликни…» не ушёл агенту: {started_prompts!r}")

    started_prompts.clear()
    clicky.trigger_ask("что на моём экране?")
    if started_prompts:
        failures.append(f"обычный вопрос улетел агенту: {started_prompts!r}")

    # вопрос-действие при выключенном агенте падает обратно в чат
    clicky.start_job = original_start_job
    clicky.jobs = None
    clicky.trigger_ask("нажми файл")
    # jobs=None -> start_job вернул False -> пошёл чат: busy обязан взлететь
    if not clicky.busy:
        failures.append("при выключенном агенте чат не стартовал")
    # убираем фоновый поток вопроса, чтобы не мешал остальным проверкам
    clicky._busy = False

    # ---- 2. show_text=false -> бабл пуст, ошибки остаются ----
    config2 = AppConfig()
    config2.speech.tts_provider = "none"
    config2.ui.show_text = False
    overlay2 = ClickyOverlay(config2)
    overlay2.set_state(VoiceState.TALKING)
    overlay2.update_response_text("длинный ответ про меню пуск")
    if overlay2.response_text != "":
        failures.append(f"show_text=false, а бабл хранит текст: {overlay2.response_text!r}")
    overlay2.set_state(VoiceState.ERROR)
    overlay2.update_response_text("не получилось: сервер молчит")
    if "сервер" not in overlay2.response_text:
        failures.append(f"текст ошибки спрятан: {overlay2.response_text!r}")

    # ---- 3. прищёлкивание: ближайший в радиусе ----
    class FakeDa:
        @staticmethod
        def find_element(name, limit=8, hwnd=None):
            # два «сохранить»: рядом (дистанция 30) и далеко (дистанция 900)
            return [
                {"name": "Кнопка Сохранить", "type": "кнопка",
                 "x": 500 + 0, "y": 400, "frame": (480, 380, 520, 420),
                 "invokable": True},
                {"name": "Сохранить как", "type": "пункт",
                 "x": 1400, "y": 400, "frame": (1380, 380, 1420, 420),
                 "invokable": True},
            ][:limit]

    import clicky_win.app as app_module
    real_da = sys.modules.get("clicky_win.desktop_actions")
    fake_module = type(sys)("clicky_win.desktop_actions")
    fake_module.find_element = FakeDa.find_element
    sys.modules["clicky_win.desktop_actions"] = fake_module
    try:
        snapped = clicky._snap_point_to_element((530.0, 400.0), "кнопка сохранить")
        if snapped != (500.0, 400.0):
            failures.append(f"снап не выбрал ближайший: {snapped!r}")
        # точка далеко от обоих — остаётся на месте (нет телепорта)
        far = clicky._snap_point_to_element((100.0, 100.0), "кнопка сохранить")
        if far != (100.0, 100.0):
            failures.append(f"снап утащил точку на {far!r}, хотя рядом никого")
    finally:
        sys.modules["clicky_win.desktop_actions"] = real_da

    # ---- итог ----
    print()
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"\nИТОГ: {len(failures)} провал(а)")
        return 1
    print("маршрут «кликни» -> агент: ок (и обычный вопрос остался чатом)")
    print("show_text=false: бабл пуст, ошибки видны: ок")
    print("снап: ближайший в радиусе 160 px, дальний не тянет: ок")
    print("\nИТОГ: все проверки PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
