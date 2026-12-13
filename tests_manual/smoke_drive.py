"""Смок режима drive: агент ведёт мышью, esc — человек перехватывает.

Как в оригинале («heyclickyIsDriving» + «Mit esc übernimmst du wieder»):
1. DriveMode.enter() включает режим и поднимает esc-хук;
2. ToolBox включает drive автоматически на первом computer-use тулзе
   (click), но не на run_shell;
3. DriveMode.exit() по причине «esc: …» — on_exit получает причину;
4. задача кончилась → drive выключается (интеграция с _on_job_event —
   здесь проверяем сам факт выхода по reason);
5. повторный enter/exit не падает и не дублирует.

  python tests_manual\\smoke_drive.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.agent.tools import ToolBox
from clicky_win.drive import DriveMode


def main():
    entered = []
    exited = []

    drive = DriveMode(on_enter=lambda: entered.append(True),
                      on_exit=lambda reason: exited.append(reason))

    # 1. enter
    assert drive.enter()
    assert drive.active
    assert len(entered) == 1
    assert drive._listener is not None, "esc-хук не поднялся"
    print("1. enter: режим включён, esc-хук слушает — ок")

    # 2. повторный enter — идемпотентен
    assert drive.enter()
    assert len(entered) == 1, "повторный enter не должен дублировать"
    print("2. повторный enter — без дубля — ок")

    # 3. ToolBox: computer-use тулза включает drive автоматически
    import tempfile

    root = Path(tempfile.mkdtemp(prefix="clicky_drive_"))
    drive2 = DriveMode(on_enter=lambda: entered.append("box"),
                       on_exit=lambda reason: exited.append(reason))
    box = ToolBox(root, root, root, drive_mode=drive2)
    assert not drive2.active
    # run_shell НЕ включает drive
    box._maybe_enter_drive("run_shell")
    assert not drive2.active, "run_shell не должен включать drive"
    # click — включает
    box._maybe_enter_drive("click")
    assert drive2.active, "click не включил drive"
    # повторный click — не дублирует enter
    count = entered.count("box")
    box._maybe_enter_drive("click")
    assert entered.count("box") == count
    print("3. ToolBox: click/invoke/type включают drive, run_shell — нет — ок")

    # 4. exit с причиной esc
    drive2.exit(reason="esc: человек перехватил управление")
    assert not drive2.active
    assert exited[-1].startswith("esc"), f"причина esc не дошла: {exited[-1]!r}"
    print("4. exit(reason='esc…'): причина дошла в on_exit — ок")

    # 5. note_user_mouse_move без активного режима — тихо
    moves = []
    drive3 = DriveMode(on_user_mouse=lambda: moves.append(True))
    drive3.note_user_mouse_move()
    assert not moves, "mousemove-событие без активного режима"
    drive3.enter()
    drive3.note_user_mouse_move()
    assert moves, "mousemove-событие не дошло в активном режиме"
    print("5. note_user_mouse_move: работает только в активном режиме — ок")

    # прибираем
    drive.exit()
    drive2.exit()
    drive3.exit()
    assert not drive.active and not drive2.active and not drive3.active

    print("=== смок drive OK ===")


if __name__ == "__main__":
    main()
