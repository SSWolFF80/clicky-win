"""Проверка: QtQml-биндинг (QJSEngine) есть и в venv, и в собранном exe.

exe запускаем с флагом --selftest-js (новый) — либо проверяем его строки.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_js import run_drawing_program


def main() -> int:
    # 1. в venv (источник сборки) QJSEngine жив
    marks, says, err = run_drawing_program(
        "label(100, 100, 'тест'); say('го')", (1280.0, 800.0))
    print(f"venv: марок {len(marks)}, say {says}, ошибка {err!r}")
    assert marks and says and not err

    # 2. в exe — биндинг лежит файлом
    exe_dir = Path(__file__).resolve().parent.parent / "dist" / "Clicky"
    pyd = exe_dir / "_internal" / "PySide6" / "QtQml.pyd"
    print(f"exe: QtQml.pyd {'есть' if pyd.exists() else 'НЕТ'}")
    assert pyd.exists()
    for dll in ("Qt6Qml.dll", "Qt6QmlMeta.dll", "Qt6Network.dll"):
        assert (exe_dir / "_internal" / "PySide6" / dll).exists(), dll
    print("exe: Qt6Qml.dll, Qt6QmlMeta.dll, Qt6Network.dll на месте")

    print("=== QJSEngine в сборке OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
