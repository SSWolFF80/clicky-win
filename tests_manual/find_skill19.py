"""Ищем 'DrawingCode' в UTF-16 Core.dll (в прошлый раз нашли в байтах
7557865 — это был byte-offset find). Правильно: byte find -> char = byte//2."""

from pathlib import Path

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")
data = (BASE / "HeyClicky.Core.dll").read_bytes()

marker = "DrawingCode".encode("utf-16-le")
i = data.find(marker)
print("byte:", i)
while i >= 0:
    text = data[max(0, i - 4000):i + 6000].decode("utf-16-le", errors="ignore")
    out = "".join(c if 32 <= ord(c) < 127 or c == "\n" else "" for c in text)
    # скилл: ищем 'you' + 'draw' в одном окне
    if "draw" in out.lower() and "you" in out:
        print(out[:6000])
        break
    i = data.find(marker, i + 1)
