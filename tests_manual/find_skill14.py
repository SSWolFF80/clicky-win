"""Поиск draw-скилла: перебор всех .md/.txt/.json BundledResources + Assets."""

from pathlib import Path

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")

for path in list(BASE.rglob("*.md")) + list(BASE.rglob("*.txt")):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        continue
    if ("say(" in text and "beat" in text) or "figure(" in text:
        print("HIT:", path.relative_to(BASE), path.stat().st_size)
