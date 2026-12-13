"""Выгрузка нужных групп русских строк из локализации оригинала.

  python tests_manual\dump_ru_strings.py drawing notch common
"""

import json
import sys
from pathlib import Path

SRC = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app\Assets\Localization\translations\ru.json")


def main() -> int:
    groups = sys.argv[1:] or ["drawing"]
    data = json.loads(SRC.read_text(encoding="utf-8"))
    for group in groups:
        print(f"\n===== {group} =====")
        keys = [k for k in data if k.startswith(group + ".")]
        print(f"({len(keys)} ключей)")
        for key in keys:
            value = str(data[key]).replace("\n", " ")
            print(f"{key[len(group) + 1:]:52} {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
