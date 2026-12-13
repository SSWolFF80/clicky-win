"""Скилл рисовалки не лежит файлом — он собирается в коде (BrainPromptContext).
Найдём его в HeyClicky.Core.dll: ищем строки 'a real javascript program'
вариациями и 'drawing' рядом с 'say('."""

from pathlib import Path
import re

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")
data = (BASE / "HeyClicky.Core.dll").read_bytes()
text = data.decode("utf-16-le", errors="ignore")

# все вхождения 'drawing' с контекстом, где есть 'you'
seen = set()
for m in re.finditer(r"[Dd]rawing", text):
    i = m.start()
    key = i // 500
    if key in seen:
        continue
    chunk = text[max(0, i - 150):i + 400]
    out = "".join(c if 32 <= ord(c) < 127 or c == "\n" else "" for c in chunk)
    if "you" in out and "say" in out:
        print(f"=== @ {i}")
        print(out)
        print()
        seen.add(key)
    if len(seen) > 12:
        break
