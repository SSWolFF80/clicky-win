"""Ищем 'say()' в UTF-16 Core.dll — скилл где-то рядом с DrawingCode.
Дампим 20000 символов вокруг 7557865 (это Brain-контекст)."""

from pathlib import Path

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")
data = (BASE / "HeyClicky.Core.dll").read_bytes()
text = data.decode("utf-16-le", errors="ignore")

i = 7557865 // 2  # byte offset -> char offset
print("byte 7557865 -> char", i)
chunk = text[max(0, i - 10000):i + 5000]
out = "".join(c if 32 <= ord(c) < 127 or c == "\n" else "" for c in chunk)
print(out[-8000:])
