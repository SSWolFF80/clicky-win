"""Скиллы в формате SKILL.md (как в разобранном оригинале).

Папка skills_dir/<имя>/SKILL.md с YAML-шапкой name/description. Агенту
показываем только индекс (name + description + путь), полное содержимое он
читает инструментом read_file — ровно та схема прогрессивной подгрузки,
что у официального HeyClicky и Claude Skills.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

FRONT_MATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    starter: str = ""


def load_skills(skills_root: Path) -> list[Skill]:
    skills: list[Skill] = []
    if not skills_root.is_dir():
        return skills
    for markdown in sorted(skills_root.glob("*/SKILL.md")):
        try:
            text = markdown.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name, description, starter = markdown.parent.name, "", ""
        header = FRONT_MATTER.match(text)
        if header:
            for line in header.group(1).splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip().lower()
                value = value.strip().strip("\"'")
                if key == "name" and value:
                    name = value
                elif key == "description":
                    description = value
                elif key == "starter":
                    starter = value
        skills.append(Skill(name, description, markdown, starter))
    return skills


def index_block(skills: list[Skill]) -> str:
    """Блок для системного промпта: чем агент может воспользоваться."""
    if not skills:
        return ""
    lines = ["\n## Скиллы (прочитай SKILL.md инструментом read_file перед первым использованием)"]
    for skill in skills:
        lines.append(f"- {skill.name}: {skill.description}\n  (файл: {skill.path})")
    return "\n".join(lines)
