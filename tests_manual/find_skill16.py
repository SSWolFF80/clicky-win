"""Скилл рисовалки ищем иначе: у DLL есть UTF-16 строки; но .NET также
хранит управляемые ресурсы сжатыми. Сканируем ВСЕ байты DLL на предмет
'b"draw"' в utf-8 И utf-16, печатаем каждое N-е вхождение с контекстом."""

from pathlib import Path

BASE = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app")

for name in ("HeyClicky.Core.dll", "HeyClicky.Brain.dll"):
    p = BASE / name
    if not p.exists():
        continue
    data = p.read_bytes()
    for enc, marker in (("utf-16-le", "say()".encode("utf-16-le")),
                         ("utf-8", b"say()")):
        idx = 0
        count = 0
        while count < 6:
            i = data.find(marker, idx)
            if i < 0:
                break
            chunk = data[max(0, i - 600):i + 200]
            try:
                text = chunk.decode(enc, errors="ignore")
            except UnicodeDecodeError:
                idx = i + 1
                continue
            out = "".join(c if 32 <= ord(c) < 127 or c == "\n" else ""
                          for c in text)
            print(f"=== {name} {enc} @ {i}")
            print(out[-500:])
            print()
            idx = i + 1
            count += 1
