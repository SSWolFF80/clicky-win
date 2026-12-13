"""Поддерживает ли Qwen3.8 (vLLM, 101:8000) вызов инструментов (tool_calls).

Агенту Clicky («Задать задачу…») нужны tools — иначе фоновые задачи сломаются
при переезде на новый сервер.

  python tests_manual\probe_tools_101.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.config import AppConfig, LlmConfig
from clicky_win.llm_client import LocalChatClient, build_messages

TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_shell",
        "description": "выполнить команду в cmd и вернуть вывод",
        "parameters": {"type": "object",
                       "properties": {"command": {"type": "string"}},
                       "required": ["command"]},
    },
}]


def main():
    config = AppConfig(llm=LlmConfig(base_url="http://10.10.90.101:8000/v1",
                                     model="Qwen3.8", max_tokens=400))
    client = LocalChatClient(config)
    model = client.resolve_model()
    print("модель:", model)

    messages = build_messages(
        "ты агент. для действий вызывай инструменты.",
        [], "посчитай файлы в текущей папке — используй run_shell")
    reply = client.complete(messages, model, tools=TOOLS)
    calls = reply.get("tool_calls") or []
    print(f"tool_calls: {len(calls)}")
    for call in calls:
        fn = call.get("function", {})
        print(f"   {fn.get('name')} ({fn.get('arguments')})")
    print("контент:", (reply.get("content") or "")[:160])
    print("ВЫВОД:", "OK — инструменты работают" if calls else "НЕТ tool_calls")


if __name__ == "__main__":
    main()
