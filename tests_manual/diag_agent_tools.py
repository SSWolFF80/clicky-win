"""Диагностика: почему задача агента висит без шагов.

complete() с tools= должен вернуть tool_calls. Замеряем время ответа.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.config import load_config
from clicky_win.llm_client import LocalChatClient

config = load_config(Path(__file__).resolve().parent.parent / "config.toml")
client = LocalChatClient(config)

tools = [
    {"type": "function", "function": {
        "name": "find_element",
        "description": "Найти элемент в переднем окне",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}},
                       "required": ["name"]}}}
]

messages = [
    {"role": "system", "content": "Ты агент. Действуй инструментами."},
    {"role": "user", "content": "нажми в блокноте меню Вид"},
]

print("шлю complete() с tools…")
started = time.time()
try:
    message = client.complete(messages, "Qwen3.8", tools=tools,
                               max_tokens=800)
    elapsed = time.time() - started
    print(f"ответ через {elapsed:.1f} c")
    print(f"content: {str(message.get('content'))[:200]!r}")
    print(f"tool_calls: {message.get('tool_calls')!r}")
except Exception as error:
    elapsed = time.time() - started
    print(f"СБОЙ через {elapsed:.1f} c: {error!r}")
