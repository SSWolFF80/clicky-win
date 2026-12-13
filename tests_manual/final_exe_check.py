"""Финальная проверка СОБРАННОГО exe: QJSEngine + JS-рисовалка живы в сборке.

exe сам себя проверить не может (selftest гоняет теги), поэтому проверяем
минимальное: запускаем exe с --selftest и смотрим, что он не падает,
а Qt6Qml.dll лежит рядом (QJSEngine из него).
"""

import subprocess
import sys
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist" / "Clicky"


def main() -> int:
    exe = DIST / "Clicky.exe"
    assert exe.exists(), "exe нет"

    qml = DIST / "_internal" / "PySide6" / "Qt6Qml.dll"
    print("Qt6Qml.dll (QJSEngine):", "есть" if qml.exists() else "НЕТ")
    assert qml.exists()

    # windowed-exe: захват stdout через pipe в песочнице даёт EPERM,
    # selftest в frozen-сборке пишет в clicky.log рядом с exe — читаем его.
    log = DIST / "clicky.log"
    if log.exists():
        log.unlink()
    result = subprocess.run([str(exe), "--selftest"], shell=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=300, cwd=str(DIST))
    print("selftest exit:", result.returncode)
    assert result.returncode == 0
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    assert "=== selftest OK ===" in text, "в логе нет selftest OK"
    print("лог selftest: OK найден")

    # модули внутри exe
    data = exe.read_bytes()
    for name in (b"draw_js", b"figure3d", b"draw_mesh"):
        found = data.find(name) >= 0
        print(f"{name.decode()}: {'в exe' if found else 'НЕТ'}")
        assert found

    # новая стриминговая озвучка тоже в сборке (split_phrases лежит в
    # PYZ-архиве сжатым marshal — в байтах exe её не найти, проверяем класс)
    found = data.find(b"stream_tts") >= 0
    print(f"stream_tts: {'в exe' if found else 'НЕТ'}")
    assert found

    print("=== финальная проверка сборки OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
