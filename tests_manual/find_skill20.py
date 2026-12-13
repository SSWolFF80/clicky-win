"""Ищем сам DRAW-скилл: он начинается как-то с 'you draw' в BrainPromptContext.
Все UTF-16 строки Core.dll, где есть и 'draw', и 'say(' — печать целиком."""

from pathlib import Path
import re

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")
data = (BASE / "HeyClicky.Core.dll").read_bytes()
text = data.decode("utf-16-le", errors="ignore")

# .NET хранит строки с длиной-префиксом; длинные строки > 200 симв с нужными
# словами — кандидаты скилла
candidates = []
for m in re.finditer(r"[A-Za-z][A-Za-z0-9 ,.;:'\"()\[\]{}=+\-*/<>!?_]{300,}", text):
    s = m.group(0)
    low = s.lower()
    if "draw" in low and ("say" in low or "beat" in low) and "you" in low:
        candidates.append((m.start(), s))

print("кандидатов:", len(candidates))
for pos, s in candidates[:10]:
    print("=== @", pos, "len", len(s))
    print(s[:1200])
    print()
