"""Что умеет шлюз 10.10.90.101:8000 — есть ли OpenAI-совместимый /v1 для LLM.

Пользователь просил «qwen 3.8 27b на 10.10.90.101». На .101 открыт только :8000
(шлюз personal-ai-assistant), Ollama там нет. Проверяем, проксирует ли шлюз LLM.

  python tests_manual\probe_gateway101.py
"""

import httpx

BASE = "http://10.10.90.101:8000"

PATHS = ["/", "/v1/models", "/models", "/v1/health/ready", "/health", "/v1/chat/completions"]


def main():
    for path in PATHS:
        url = BASE + path
        try:
            if path == "/v1/chat/completions":
                r = httpx.post(url, json={"model": "x", "messages": [
                    {"role": "user", "content": "привет"}], "max_tokens": 5},
                    timeout=15)
            else:
                r = httpx.get(url, timeout=8)
            print(f"{path:26} -> {r.status_code}  {r.text[:200]!r}")
        except Exception as e:
            print(f"{path:26} -> ОШИБКА {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
