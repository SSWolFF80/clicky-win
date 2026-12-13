"""Что ещё умеет рисовалка оригинала — инвентарь API из clicky-draw-pieces.js."""

import re
from pathlib import Path

SRC = Path(r"C:\claude\rus_sing\heyclicky-win\unpacked\lib\app\Assets\Engine\clicky-draw-pieces.js")

NAMES = (
    "lessonTitle", "plan", "label", "point", "frame", "ring", "write", "num",
    "underline", "connect", "trace", "check", "strike", "scroll", "cheer",
    "photo", "tie", "source", "sources", "typeText", "copyText", "openPage",
    "button", "handOff", "tourJob", "tuckJobs", "showNotch", "fadeAway",
    "nextQuestions", "askNext", "pillsOff", "sfx", "task", "waitForUser",
    "onScreen", "tag", "spotlight", "jobTicket", "dreamMedal", "receipt",
    "clipping", "legend", "paper", "sticky", "move", "moveTo", "scale",
    "erase", "recolor", "restyle", "highlight", "startOver", "figure",
    "graph", "timeline", "bars", "line", "pie", "chart",
)


def main() -> int:
    text = SRC.read_text(encoding="utf-8", errors="replace")
    print(f"строк: {text.count(chr(10))}, символов: {len(text)}")
    missing = []
    for name in NAMES:
        count = len(re.findall(re.escape(name), text))
        mark = "есть" if count else "НЕТ "
        print(f"{mark} {name:14} {count:4}")
        if not count:
            missing.append(name)
    print("\nне найдено в pieces.js:", " ".join(missing) or "—")

    # контекст вокруг «интерактивных» вызовов
    for name in ("button", "nextQuestions", "onScreen", "sfx", "waitForUser", "handOff"):
        match = re.search(rf"\b{name}\s*[:(=]", text)
        if match:
            start = max(0, match.start() - 120)
            print(f"\n--- {name} ---")
            print(text[start:match.start() + 320].replace("\r", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
