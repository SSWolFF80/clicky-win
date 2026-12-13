"""Рутины (M3): регулярные задачи по времени + «утренние предложения».

Механика списана с разобранного оригинала (RoutineRunStarted, morning notch),
но расписание намеренно простое: HH:MM + дни (daily/weekdays/weekend),
проверка раз в полминуты, «уже срабатывало сегодня» — в state.json.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

DAILY, WEEKDAYS, WEEKEND = "daily", "weekdays", "weekend"
TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass
class Routine:
    name: str
    time: str            # "HH:MM" локального времени
    days: str            # daily | weekdays | weekend
    prompt: str


def parse_routines(raw_items: list) -> list[Routine]:
    """[[routines]] из TOML -> список валидных Routine; мусор молча пропускаем."""
    routines: list[Routine] = []
    for item in raw_items or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        when = str(item.get("time", "")).strip()
        prompt = str(item.get("prompt", "")).strip()
        days = str(item.get("days", DAILY)).strip().lower()
        if not (name and prompt and TIME_PATTERN.match(when)):
            continue
        if days not in (DAILY, WEEKDAYS, WEEKEND):
            days = DAILY
        routines.append(Routine(name=name, time=when, days=days, prompt=prompt))
    return routines


def matches_days(days: str, when: datetime) -> bool:
    weekday = when.weekday()  # 0=пн .. 6=вс
    if days == WEEKDAYS:
        return weekday < 5
    if days == WEEKEND:
        return weekday >= 5
    return True


def is_due(routine: Routine, now: datetime, last_fired: dict) -> bool:
    """Сработала ли рутина сейчас (уже срабатывавшую сегодня пропускаем)."""
    hours, minutes = (int(part) for part in routine.time.split(":"))
    if now.hour != hours or now.minute != minutes:
        return False
    if not matches_days(routine.days, now):
        return False
    return last_fired.get(routine.name) != now.date().isoformat()


SUGGESTION_LINE = re.compile(r"^\s*(?:\d+[).:-]|[-*•])\s+(.{8,240})$")


def parse_suggestions(text: str, limit: int = 4) -> list[str]:
    """Строки «1) ...»/- ... из ответа модели — в карточки предложений."""
    suggestions: list[str] = []
    for line in (text or "").splitlines():
        match = SUGGESTION_LINE.match(line)
        if match:
            suggestions.append(match.group(1).strip())
        if len(suggestions) >= limit:
            break
    return suggestions


def state_key(routine_name: str, when: datetime) -> str:
    return f"{routine_name}@{when.date().isoformat()}"


def fired_today(last_fired: dict, routine_name: str, when: datetime) -> bool:
    return last_fired.get(routine_name) == when.date().isoformat()


def mark_fired(last_fired: dict, routine_name: str, when: datetime) -> None:
    """Помечаем срабатывание; чужие старые записи чистим, файл не раздувается."""
    today: date = when.date()
    for key in [k for k, v in last_fired.items() if v != today.isoformat()]:
        del last_fired[key]
    last_fired[routine_name] = today.isoformat()
