"""Скилл рисовалки ищем в BrainPromptContext: дампим 40000 символов
вокруг DrawingCode (char 3778932 — там где-то рядом)."""

from pathlib import Path

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")
data = (BASE / "HeyClicky.Core.dll").read_bytes()
text = data.decode("utf-16-le", errors="ignore")

# DrawingCode = как строка
i = text.find("DrawingCode =")
print("DrawingCode = @", i)
chunk = text[max(0, i - 6000):i + 6000]
out = "".join(c if 32 <= ord(c) < 127 or c == "\n" else "" for c in chunk)
print(out)
