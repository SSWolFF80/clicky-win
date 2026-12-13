"""Живая проверка: модель рисует презентацию новыми командами (окно + график).

Реальный сервер, реальный скриншот, настоящий промпт Clicky. Смотрим, что модель
прислала и что из этого собралось для экрана.

  python tests_manual\live_model_drawing.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.app_paths import app_dir
from clicky_win.capture import build_user_content, capture_all_screens
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene, strip_ops
from clicky_win.llm_client import LocalChatClient, build_messages
from clicky_win.prompts import SYSTEM_PROMPT

QUESTIONS = [
    ("презентация-схема",
     "сделай графическую презентацию: покажи на листе-окне из чего состоит мой "
     "рабочий стол — папки, файлы, приложения — и добавь столбики, сколько чего"),
    ("сравнение",
     "сравни схемой два подхода к работе с файлами — порядок и хаос. покажи "
     "графиком, что лучше, с легендой"),
]


def main() -> int:
    config = load_config(app_dir() / "config.toml")
    client = LocalChatClient(config)
    model = client.resolve_model()
    print(f"модель: {model} на {config.llm.base_url}")

    fails: list[str] = []
    shots = []
    for attempt in range(4):
        try:
            shots = capture_all_screens(config.vision.max_image_width,
                                        config.vision.jpeg_quality)
            break
        except Exception as error:
            print(f"скриншот не удался (попытка {attempt + 1}): {error}")
            time.sleep(1.0)
    if shots:
        print(f"скриншот: {shots[0].capture_width}x{shots[0].capture_height}")
    else:
        print("экран недоступен — проверяю рисование по тексту вопроса")
    for label, question in QUESTIONS:
        print("\n" + "=" * 70)
        print(f"ВОПРОС ({label}): {question}")
        content = build_user_content(question, shots)
        messages = build_messages(SYSTEM_PROMPT, [], content)
        chunks = []
        started = time.monotonic()
        try:
            for delta in client.stream_chat(messages, model):
                chunks.append(delta)
        except Exception as error:
            print(f"! ошибка модели: {type(error).__name__}: {error}")
            fails.append(f"{label}: модель не ответила")
            continue
        answer = "".join(chunks)
        print(f"ответ: {len(answer)} символов за {time.monotonic() - started:.1f} c")

        scene = build_scene(answer, (shots[0].capture_width if shots else 1920,
                                     shots[0].capture_height if shots else 1080))
        roles = sorted({p.role for p in scene.pieces})
        print(f"фигур: {len(scene.pieces)}, шагов: {scene.beats}")
        print(f"роли: {roles}")
        print(f"речь: {strip_ops(answer)[:180]!r}")
        print("--- хвост ответа (команды) ---")
        print(answer[-500:])

        ok = len(scene.pieces) >= 3
        print(("ok   " if ok else "FAIL ") + f"{label}: модель дала рисунок из нескольких фигур")
        if not ok:
            fails.append(f"{label}: мало фигур ({len(scene.pieces)})")
        cool = any(r in roles for r in ("paper", "chart", "sticky", "receipt", "clipping"))
        print(("ok   " if cool else "FAIL ") +
              f"{label}: есть «богатая» фигура (лист/график/стикер)")
        if not cool:
            fails.append(f"{label}: нет листа/графика")

    print("\nLIVE MODEL DRAWING:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
