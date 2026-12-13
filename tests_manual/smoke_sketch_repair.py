"""Смок дорисовки схем: если модель забыла [SKETCH:...], второй вызов их добавит.

Детерминированно (заглушка клиента, без сети): проверяем, что
  * при просьбе «нарисуй/схемой» и ответе БЕЗ тегов — идёт ровно один доп. вызов,
    теги добавляются, текст и точка сохраняются;
  * если теги уже есть — доп. вызова НЕТ;
  * если рисунок не просили — доп. вызова НЕТ (не тратим время зря);
  * если доп. вызов упал — исходный ответ не портится.

  QT_QPA_PLATFORM=offscreen python tests_manual\smoke_sketch_repair.py
"""

import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app import ClickyApp
from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay
from clicky_win.pointing import parse_response

NO_TAGS = "папка держит внутри себя файлы. [POINT:470,418:папка clicky-win]"
WITH_TAGS = ("вот схема. [POINT:470,418:папка][SKETCH:box 600,300 200,100]"
             "[SKETCH:arrow 800,350 900,350]")
REPAIR_REPLY = ("[SKETCH:box 600,300 200,100]\n[SKETCH:text 610,310|папка]\n"
                "[SKETCH:box 900,300 160,100]\n[SKETCH:arrow 800,350 900,350]")


class FakeClient:
    def __init__(self, reply=None, boom=False):
        self.reply = reply
        self.boom = boom
        self.calls = 0

    def complete(self, messages, model, tools=None, temperature=None, max_tokens=None):
        self.calls += 1
        if self.boom:
            raise RuntimeError("сеть легла")
        return {"content": self.reply or ""}


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")
    overlay = ClickyOverlay(config, pointer_only=True)
    clicky = ClickyApp(config, overlay)
    messages = [{"role": "user", "content": "вопрос"}]

    fails = []

    def check(label, cond):
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # 1) просили рисунок, тегов нет -> дорисовка
    fake = FakeClient(REPAIR_REPLY)
    clicky.client = fake
    out = clicky._repair_sketches(NO_TAGS, "нарисуй схемой связи папки и файла",
                                  messages, "Qwen3.8")
    parsed = parse_response(out)
    check("1) дорисовка вызвана ровно один раз", fake.calls == 1)
    check("1) схемы появились", len(parsed.shapes) == 4)
    check("1) текст ответа сохранён", "папка держит внутри себя файлы" in parsed.spoken_text)
    check("1) точка сохранена", parsed.point.pixel_x == 470)
    check("1) стрелка на месте", any(s["kind"] == "arrow" for s in parsed.shapes))

    # 2) теги уже есть -> доп. вызова нет
    fake2 = FakeClient(REPAIR_REPLY)
    clicky.client = fake2
    out2 = clicky._repair_sketches(WITH_TAGS, "нарисуй схемой", messages, "Qwen3.8")
    check("2) при наличии тегов доп. вызова нет", fake2.calls == 0)
    check("2) ответ не изменился", out2 == WITH_TAGS)

    # 3) рисунок не просили -> не тратим вызов
    fake3 = FakeClient(REPAIR_REPLY)
    clicky.client = fake3
    out3 = clicky._repair_sketches(NO_TAGS, "сколько файлов в папке?", messages, "Qwen3.8")
    check("3) без просьбы рисовать доп. вызова нет", fake3.calls == 0)
    check("3) ответ не изменился", out3 == NO_TAGS)

    # 4) доп. вызов упал -> исходный ответ цел
    fake4 = FakeClient(boom=True)
    clicky.client = fake4
    out4 = clicky._repair_sketches(NO_TAGS, "нарисуй схемой", messages, "Qwen3.8")
    check("4) при сбое дорисовки ответ не испорчен", out4 == NO_TAGS)

    # 5) модель вернула пустоту -> тоже не портим
    fake5 = FakeClient("")
    clicky.client = fake5
    out5 = clicky._repair_sketches(NO_TAGS, "нарисуй схемой", messages, "Qwen3.8")
    check("5) пустой ответ дорисовки не портит текст", out5 == NO_TAGS)

    overlay.close()
    print("SMOKE SKETCH REPAIR:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
