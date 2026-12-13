"""Клиент OpenAI-совместимого локального сервера (LM Studio / llama.cpp / vLLM / Ollama).

Заменяет связку ClaudeAPI.swift + Cloudflare Worker: ключи не нужны,
всё остаётся локально. Стриминг — SSE, как в оригинале.
"""

from __future__ import annotations

import json
from typing import Iterator

import httpx

from .config import AppConfig


class LlmServerError(RuntimeError):
    """Любая ошибка связи с локальным сервером — с человекочитаемым текстом."""


class LocalChatClient:
    def __init__(self, config: AppConfig):
        self.config = config

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.config.llm.api_key:
            headers["Authorization"] = f"Bearer {self.config.llm.api_key}"
        return headers

    def list_models(self, timeout_seconds: float = 4.0) -> list[str]:
        """Модели, которые отдаёт сервер; LlmServerError с подсказкой, если сервер недоступен."""
        try:
            response = httpx.get(self.config.models_url, headers=self._headers(),
                                 timeout=timeout_seconds)
            response.raise_for_status()
            return [model["id"] for model in response.json().get("data", [])]
        except httpx.HTTPStatusError as error:
            raise LlmServerError(
                f"сервер ответил {error.response.status_code} на {self.config.models_url}") from error
        except Exception as error:
            raise LlmServerError(
                f"не могу достучаться до {self.config.models_url} ({error.__class__.__name__}). "
                "проверь, что локальный сервер запущен и адрес в config.toml верный") from error

    def resolve_model(self) -> str:
        """Модель из конфига; если пусто — первая доступная на сервере."""
        if self.config.llm.model:
            return self.config.llm.model
        available = self.list_models()
        if not available:
            raise LlmServerError("на сервере нет ни одной загруженной модели")
        return available[0]

    def stream_chat(self, messages: list[dict], model: str) -> Iterator[str]:
        """Отдаёт куски текста ответа по мере генерации (SSE-стриминг)."""
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "temperature": self.config.llm.temperature,
            "max_tokens": self.config.llm.max_tokens,
        }
        try:
            with httpx.Client(timeout=httpx.Timeout(10.0, read=300.0)) as client:
                with client.stream("POST", self.config.chat_completions_url,
                                   json=payload, headers=self._headers()) as response:
                    if response.status_code != 200:
                        detail = response.read().decode("utf-8", errors="replace")[:300]
                        raise LlmServerError(
                            f"сервер ответил {response.status_code}: {detail}")
                    for line in response.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[len("data:"):].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = (choices[0].get("delta") or {}).get("content")
                        if delta:
                            yield delta
        except LlmServerError:
            raise
        except httpx.HTTPError as error:
            raise LlmServerError(
                f"сбой сети при обращении к {self.config.chat_completions_url}: {error}") from error


    def complete(self, messages: list[dict], model: str,
                 tools: list[dict] | None = None,
                 temperature: float | None = None,
                 max_tokens: int | None = None) -> dict:
        """Один НЕСтриминговый вызов chat/completions; возвращает message целиком.

        Нужен агентному циклу: tool_calls надёжнее брать из нестримингового
        ответа, копить deltas по кускам здесь не нужно.
        """
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "temperature": (self.config.llm.temperature
                            if temperature is None else temperature),
            "max_tokens": max_tokens or max(self.config.llm.max_tokens, 1200),
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            with httpx.Client(timeout=httpx.Timeout(10.0, read=300.0)) as client:
                response = client.post(self.config.chat_completions_url, json=payload,
                                       headers=self._headers())
                if response.status_code != 200:
                    raise LlmServerError(
                        f"сервер ответил {response.status_code}: {response.text[:300]}")
                choices = response.json().get("choices") or []
                if not choices:
                    raise LlmServerError("сервер вернул пустой choices")
                return choices[0].get("message") or {}
        except LlmServerError:
            raise
        except httpx.HTTPError as error:
            raise LlmServerError(
                f"сбой сети при обращении к {self.config.chat_completions_url}: {error}") from error


def build_messages(system_prompt: str, history: list[dict],
                   user_content: str | list[dict]) -> list[dict]:
    """system + предыдущие реплики + текущий вопрос (текст или текст+скриншоты)."""
    return [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": user_content},
    ]
