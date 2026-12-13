"""Смок интерактива: клик по пилюле-вопросу запускает ответ.

В оригинале после объяснения на экране появляются готовые вопросы: нажал —
Clicky отвечает (nextQuestions/askNext). Проверяем, что это работает не «на
словах»: находим пилюлю на канве, щёлкаем мышью и смотрим, что приложение
получило именно этот вопрос.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_ask_pills.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay

PROGRAM = """вот как это работает.
[PAPER:200,160,520,260:конвейер|три шага,grid]
[BEAT]
[BARS:240,260,440,140:время|30,20,10|разбор,сборка,проверка]
[BEAT]
[QUESTIONS:200,520:900:как ускорить проверку?|что делать с ошибками?]
"""


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = True
    config.ui.draw_volume = 0.1

    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()

    asked: list[str] = []
    overlay._on_ask_pill = asked.append
    for _ in range(4):
        app.processEvents()

    scene = build_scene(PROGRAM, (1920.0, 1080.0))
    overlay.set_drawing(scene.all_prims(), beats=scene.beats, step_seconds=0.2,
                        piece_roles={p.pid: p.role for p in scene.pieces})
    overlay._sketch_started = time.monotonic() - 20.0
    for _ in range(8):
        app.processEvents()

    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    boxes = overlay._ask_pill_boxes()
    print(f"пилюль-вопросов на канве: {len(boxes)}")
    for box in boxes:
        print(f"   пилюля: x={box[0]:.0f} y={box[1]:.0f} w={box[2]:.0f} h={box[3]:.0f}")
    check("пилюли вопросов нарисованы", len(boxes) == 2)

    if boxes:
        left, top, width, height = boxes[0]
        # координаты пилюли — в логических пикселях экрана; окно оверлея тоже
        point = QPointF(left + width / 2.0, top + height / 2.0)
        hit = overlay._ask_pill_at(point)
        print(f"   под курсором в центре 1-й пилюли: {hit!r}")
        check("попадание по пилюле находит её вопрос",
              "ускорить" in hit.lower())

        # настоящий клик мышью через событие окна
        event = QMouseEvent(QEvent.Type.MouseButtonPress, point,
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
        overlay.mousePressEvent(event)
        print(f"   полученные вопросы: {asked}")
        check("клик по пилюле отправил вопрос", len(asked) == 1)
        check("отправлен именно этот вопрос",
              asked and "ускорить" in asked[0].lower())

        # клик мимо пилюли не должен ничего отправлять
        miss = QPointF(left + width / 2.0, top - 200)
        overlay.mousePressEvent(QMouseEvent(
            QEvent.Type.MouseButtonPress, miss, Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        check("клик мимо не отправляет вопрос", len(asked) == 1)

    # перекрытие мыши включается только над пилюлями — стол не блокируем
    check("оверлей не глушит мышь вне пилюль",
          not overlay._point_in_ask_pill(20.0, 20.0))
    if boxes:
        left, top, width, height = boxes[0]
        check("над пилюлей мышь ловится",
              overlay._point_in_ask_pill(left + width / 2.0, top + height / 2.0))

    # ------------------------------- окно смещено: клик пересчитывается в глобальные
    # На втором мониторе слева окно начинается в отрицательной координате, и
    # событие мыши приходит в координатах ОКНА. Если не перевести — клик «мимо».
    asked.clear()
    shift_x, shift_y = -420, -150
    overlay.setGeometry(overlay.geometry().translated(shift_x, shift_y))
    for _ in range(4):
        app.processEvents()
    if boxes:
        left, top, width, height = boxes[1]
        global_point = QPointF(left + width / 2.0, top + height / 2.0)
        local_point = QPointF(global_point.x() - shift_x, global_point.y() - shift_y)
        print(f"   окно сдвинуто на {shift_x},{shift_y}; клик в окне "
              f"{local_point.x():.0f},{local_point.y():.0f}, "
              f"пилюля в глобальных {global_point.x():.0f},{global_point.y():.0f}")
        overlay.mousePressEvent(QMouseEvent(
            QEvent.Type.MouseButtonPress, local_point, Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        print(f"   полученные вопросы: {asked}")
        check("в сдвинутом окне клик всё равно попадает в пилюлю",
              len(asked) == 1 and "ошибками" in asked[0].lower())

    overlay.close()
    print("SMOKE ASK PILLS:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
