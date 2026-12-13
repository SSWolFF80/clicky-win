"""Стриминг (SSE) через НАСТОЯЩИЙ клиент Clicky для Qwen3.8 на 101:8000.

Clicky показывает ответ по мере генерации — значит stream=True должен работать
через vLLM так же, как через Ollama.

  python tests_manual\probe_stream_101.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.config import AppConfig, LlmConfig
from clicky_win.llm_client import LocalChatClient, build_messages


def main():
    config = AppConfig(llm=LlmConfig(base_url="http://10.10.90.101:8000/v1",
                                     model="Qwen3.8", max_tokens=300))
    client = LocalChatClient(config)
    print("модели:", client.list_models())
    print("resolve_model:", client.resolve_model())

    messages = build_messages("ты кратко отвечаешь по-русски.",
                              [], "перечисли три цвета через запятую")
    chunks, first = [], None
    t0 = time.monotonic()
    for delta in client.stream_chat(messages, client.resolve_model()):
        if first is None:
            first = time.monotonic() - t0
        chunks.append(delta)
    total = time.monotonic() - t0
    text = "".join(chunks)
    print(f"кусков: {len(chunks)}, первый через {first:.2f} c, всего {total:.1f} c")
    print(f"текст: {text[:200]!r}")
    print("СТРИМИНГ:", "OK" if chunks and text.strip() else "ПУСТО")


if __name__ == "__main__":
    main()
