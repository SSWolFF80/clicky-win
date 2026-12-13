"""Смоук M3: логика расписания и парсер утренних предложений (без Qt)."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clicky_win.agent.routines import (  # noqa: E402
    Routine, is_due, mark_fired, matches_days, parse_routines, parse_suggestions)

MONDAY_830 = datetime(2026, 12, 14, 8, 30)     # понедельник
SATURDAY_830 = datetime(2026, 12, 19, 8, 30)   # суббота

fails: list[str] = []


def check(label: str, condition: bool) -> None:
    print(("ok   " if condition else "FAIL ") + label)
    if not condition:
        fails.append(label)


routines = parse_routines([
    {"name": "gymska", "time": "09:00", "days": "weekdays", "prompt": "собери сумку"},
    {"name": "плохая", "time": "25:99", "days": "daily", "prompt": ""},
    "не-словарь",
])
check("parse_routines: валидная прошла, мусор отсеян",
      len(routines) == 1 and routines[0].name == "gymska")

morning = Routine("утро", "08:30", "weekdays", "придумай задачи")
check("is_due: пн 08:30 — да", is_due(morning, MONDAY_830, {}))
check("is_due: сб 08:30 weekdays — нет", not is_due(morning, SATURDAY_830, {}))
check("is_due: сб 08:30 weekend — да",
      is_due(Routine("у", "08:30", "weekend", "…"), SATURDAY_830, {}))
check("is_due: не то время", not is_due(morning, datetime(2026, 12, 14, 8, 31), {}))

last: dict = {}
check("второй тик в ту же минуту — уже сработало",
      (mark_fired(last, "утро", MONDAY_830),
       not is_due(morning, MONDAY_830, last))[1])
check("mark_fired чистит старые дни",
      (mark_fired(last, "вчерашняя", datetime(2026, 12, 13, 9, 0)),
       mark_fired(last, "утро", MONDAY_830),
       "вчерашняя" not in last)[2])

check("matches_days daily всегда", matches_days("daily", SATURDAY_830))

suggestions = parse_suggestions("""1) навести порядок в Загрузках
2) собрать сводку по проектам в Documents
- убрать дубли скриншотов
3)
лишний текст
4) четвёртая
5) пятая за лимитом""", limit=4)
check("parse_suggestions: нумерация, тире, лимит и мусор",
      suggestions == ["навести порядок в Загрузках", "собрать сводку по проектам в Documents",
                      "убрать дубли скриншотов", "четвёртая"])
check("parse_suggestions: пустой ввод", parse_suggestions("") == [])

print("SMOKE ROUTINES:", "PASS" if not fails else f"FAIL {fails}")
raise SystemExit(0 if not fails else 1)
