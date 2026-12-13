"""Сравнение качества схем: Qwen3.8 (101:8000, vLLM) против qwen2.5vl:7b (102).

Берём ОДИН реальный скриншот стола, ОДИН системный промпт Clicky и спрашиваем
так, чтобы ответ требовал тегов. Смотрим сырой ответ и что из него извлекается
настоящим парсером — то есть что реально попадёт на экран.

  python tests_manual\compare_models_sketches.py
"""

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.app_paths import app_dir
from clicky_win.capture import build_user_content, capture_all_screens
from clicky_win.config import load_config
from clicky_win.pointing import parse_response
from clicky_win.prompts import SYSTEM_PROMPT

TARGETS = [
    ("Qwen3.8 (101:8000, vLLM)", "http://10.10.90.101:8000/v1", "Qwen3.8"),
    ("qwen2.5vl:7b (102, ollama)", "http://10.10.90.102:11434/v1", "qwen2.5vl:7b"),
]

QUESTION = ("нарисуй схемой, как связаны папка и файлы внутри неё: рамка папки, "
            "рамка файла и стрелка от папки к файлу. коротко, и укажи где на экране "
            "проводник")


def ask(base, model, content, max_tokens=1400):
    payload = {"model": model, "stream": False, "max_tokens": max_tokens,
               "temperature": 0.4,
               "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": content}]}
    t0 = time.monotonic()
    r = httpx.post(f"{base}/chat/completions", json=payload, timeout=300)
    dt = time.monotonic() - t0
    if r.status_code != 200:
        return None, dt, f"HTTP {r.status_code}: {r.text[:200]}"
    return r.json()["choices"][0]["message"].get("content") or "", dt, None


def main():
    config = load_config(app_dir() / "config.toml")
    shots = capture_all_screens(config.vision.max_image_width, config.vision.jpeg_quality)
    print(f"реальный скриншот: {len(shots)} экран(ов), "
          f"{shots[0].capture_width}x{shots[0].capture_height}"
          if shots else "скриншот не удался")
    content = build_user_content(QUESTION, shots)

    for label, base, model in TARGETS:
        print("\n" + "=" * 72)
        print(f"МОДЕЛЬ: {label}")
        try:
            answer, seconds, error = ask(base, model, content)
        except Exception as e:
            print(f"! ошибка: {type(e).__name__}: {e}")
            continue
        if error:
            print(f"! {error}")
            continue
        parsed = parse_response(answer)
        print(f"время: {seconds:.1f} c, символов: {len(answer)}")
        print(f"РАЗОБРАНО ДЛЯ ЭКРАНА: точка={parsed.point.pixel_x},{parsed.point.pixel_y} "
              f"метка={parsed.point.label!r}")
        print(f"фигур: {len(parsed.shapes)} -> {[s['kind'] for s in parsed.shapes]}")
        if parsed.shapes:
            print(f"первая фигура: {parsed.shapes[0]}")
        print("--- сырой хвост ответа ---")
        print(answer[-420:])


if __name__ == "__main__":
    main()
