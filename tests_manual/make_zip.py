"""Собрать архив дистрибутива Clicky-win-x64.zip из dist\\Clicky.

Исключаем рабочее состояние: лог, state.json, папку задач и кэши Python.

  python tests_manual\make_zip.py
"""

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "Clicky"
OUT = ROOT / "Clicky-win-x64.zip"

EXCLUDE_NAMES = {"clicky.log", "state.json"}
EXCLUDE_PARTS = {"jobs", "__pycache__"}


def main() -> int:
    if not DIST.is_dir():
        print(f"нет папки {DIST}")
        return 1
    if OUT.exists():
        OUT.unlink()

    files = []
    for path in DIST.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(DIST)
        if path.name in EXCLUDE_NAMES:
            continue
        if any(part in EXCLUDE_PARTS for part in rel.parts):
            continue
        files.append((path, rel.as_posix()))

    print(f"файлов к упаковке: {len(files)}")
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for index, (path, name) in enumerate(files, 1):
            archive.write(path, name)
            if index % 200 == 0:
                print(f"   ... {index}")

    size = OUT.stat().st_size
    with zipfile.ZipFile(OUT) as archive:
        packed = len(archive.namelist())
    print(f"готово: {OUT.name} — {size / (1024 * 1024):.1f} МБ, {packed} записей")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
