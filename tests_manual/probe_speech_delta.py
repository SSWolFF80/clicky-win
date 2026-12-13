"""Тест инкрементальной озвучки: что именно уходит в TTS по дельтам стрима.

Повторяет _speech_delta из ClickyApp один в один (без GUI).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_scene import strip_ops
from clicky_win.pointing import parse_response, strip_incomplete_point_tag


def speech_delta(visible_text: str, state: dict) -> str:
    safe = visible_text
    if "```" in visible_text:
        import re as _re

        opens = len(_re.findall(r"```", visible_text))
        if opens % 2 == 1:
            safe = visible_text[:visible_text.find("```")]
    safe = strip_incomplete_point_tag(safe)
    if len(safe) <= state["offset"]:
        return ""
    delta = safe[state["offset"]:]
    state["offset"] = len(safe)
    return strip_ops(delta)


state = {"offset": 0}
sent = []
chunks = [
    "вот ракета — корпус, нос и сопло.\n\n```js\n",
    "const f = figure(420, 120, 440, 560);\n",
    "f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });\n",
    "f.cone({ r: 34, h: 70, at: [0, 170, 0] });\n",
    "say('готово');\n```\n",
    "если хочешь — нарисую и вторую. [POINT:100,200:кнопка]",
    " и вот тут.",
]
accumulated = ""
for chunk in chunks:
    accumulated += chunk
    visible = parse_response(accumulated).spoken_text
    delta = speech_delta(visible, state)
    if delta:
        sent.append(delta)

print("отправлено в TTS кусками:")
for s in sent:
    print(f"  {s!r}")
joined = "".join(sent)
print()
print("склеено:", repr(joined))
assert "figure" not in joined, "JS-код попал в озвучку!"
assert "const" not in joined, "JS-код попал в озвучку!"
assert "POINT" not in joined, "тег попал в озвучку!"
assert joined.count("вот ракета") == 1, "фраза продублирована!"
assert "вторую" in joined
assert "и вот тут" in joined, "хвост после тега потерян!"
print("OK: без JS-кода, без дублей, тег вырезан, хвост доставлен")
