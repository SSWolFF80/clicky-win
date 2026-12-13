"""Смок действий с рисунком: Esc убирает, «ещё раз» повторяет, меню включается.

В оригинале рисунок можно убрать (esc), проиграть заново и сохранить видео.
Проверяем именно поведение: рисунок исчезает с экрана, повтор возвращает его,
пункты меню трея серые, пока рисовать нечего.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_drawing_actions.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.app import ClickyApp
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene

PROGRAM = """[PAPER:120,120,420,260:схема|два шага,grid]
[BEAT]
[ARROW:140,420,620,420:дальше]
[BEAT]
[STICKY:680,160:mint:заметка]
"""


def ink(image) -> int:
    count = 0
    for y in range(0, image.height(), 3):
        for x in range(0, image.width(), 3):
            if image.pixelColor(x, y).alpha() > 25:
                count += 1
    return count


class FakeActions:
    """Пункт меню: помнит, включён ли (как QAction.setEnabled)."""

    def __init__(self):
        self._enabled = False

    def setEnabled(self, value):
        self._enabled = bool(value)

    @property
    def enabled(self):
        return self._enabled


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False

    from clicky_win.overlay import ClickyOverlay
    from clicky_win.tray import ClickyTray

    # Настоящий трей в offscreen-режиме не нужен, но ClickyApp ждёт объект:
    # подсовываем лёгкую заглушку с теми же полями.
    class FakeTray:
        def __init__(self):
            self.dismiss_action = FakeActions()
            self.replay_action = FakeActions()
            self.save_video_action = FakeActions()
            self.notes = []
            self.messages = []

        set_drawing_available = None

        def notify(self, title, message):
            self.notes.append(message)

        def showMessage(self, *args, **kwargs):
            pass

    fake = FakeTray()
    fake.set_drawing_available = ClickyTray.set_drawing_available.__get__(fake)

    overlay = ClickyOverlay(config, pointer_only=True)
    clicky = ClickyApp(config, overlay, fake)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    # --- рисунок и запоминание для повтора
    scene = build_scene(PROGRAM, (1920.0, 1080.0))
    prims = scene.all_prims()
    overlay.set_drawing(prims, beats=scene.beats, step_seconds=0.2,
                        piece_roles={p.pid: p.role for p in scene.pieces})
    clicky._last_drawing = (prims, scene.beats,
                            {p.pid: p.role for p in scene.pieces}, "схема из двух шагов")
    overlay._sketch_started = time.monotonic() - 10.0
    for _ in range(8):
        app.processEvents()
        time.sleep(0.01)
    drawn = ink(overlay.grab().toImage())
    print(f"   рисунок на экране: {drawn} пикселей")
    check("рисунок нарисован", drawn > 300)

    # --- Esc убирает рисунок
    overlay.setFocus()
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(event)
    for _ in range(4):
        app.processEvents()
    after_esc = ink(overlay.grab().toImage())
    print(f"   после Esc: {after_esc} пикселей")
    check("Esc убирает рисунок с экрана", after_esc < drawn / 4)
    check("примитивы очищены", not overlay._drawing)

    # --- «Показать ещё раз» возвращает рисунок
    clicky.replay_drawing()
    overlay._sketch_started = time.monotonic() - 10.0
    for _ in range(8):
        app.processEvents()
        time.sleep(0.01)
    after_replay = ink(overlay.grab().toImage())
    print(f"   после повтора: {after_replay} пикселей")
    check("повтор показывает рисунок снова", after_replay > drawn * 0.6)

    # --- меню трея: пункты включаются вместе с рисунком
    fake2 = None
    clicky._sync_drawing_menu()
    check("меню рисунка активно, когда рисунок есть",
          fake.dismiss_action.enabled and fake.save_video_action.enabled)

    clicky.dismiss_drawing()
    for _ in range(4):
        app.processEvents()
    check("меню рисунка гаснет после уборки",
          not fake.dismiss_action.enabled and not fake.save_video_action.enabled)
    check("последний рисунок сохранён для повтора", clicky._last_drawing is not None)

    # --- сохранение видео без рисунка: честная жалоба, не падение
    clicky.save_drawing_video(fake)
    print(f"   сообщения трея: {fake.notes}")
    check("без рисунка сохранять нечего — сказано честно",
          any("нет" in note for note in fake.notes))

    overlay.close()
    print("SMOKE DRAWING ACTIONS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
