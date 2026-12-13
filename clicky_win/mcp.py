"""MCP-коннекторы — аналог «bring any MCP server» из оригинального HeyClicky.

В оригинале (integrations.*: «Verbinde jeden MCP-Server») агент может
подключить любой Model Context Protocol сервер: его инструменты становятся
доступны агенту, как родные. Настройка — таблица [[mcp]] в config.toml.

Здесь компактный MCP-клиент поверх JSON-RPC 2.0 по HTTP (SSE/streamable)
и stdio (spawn процесса). Протокол:
- initialize (protocolVersion, capabilities, clientInfo)
- tools/list -> [{name, description, inputSchema}]
- tools/call {name, arguments} -> {content: [{type: 'text', text}]}
"""

from __future__ import annotations

import json
import subprocess
import threading

import httpx

PROTOCOL_VERSION = "2024-11-05"
CALL_TIMEOUT = httpx.Timeout(8.0, read=120.0)


class McpError(RuntimeError):
    pass


class McpServer:
    """Один подключённый MCP-сервер: HTTP или stdio.

    Для HTTP используем streamable-http: POST JSON-RPC на base_url
    (без /mcp — точный адрес задаёт config), ответ ждём в том же ответе
    (когда сервер отвечает JSON, а не SSE-потоком; SSE-обёртку
    разворачиваем сами).
    """

    def __init__(self, name: str, url: str = "", command: str = "",
                 args: list | None = None, headers: dict | None = None):
        self.name = name
        self.url = (url or "").rstrip("/")
        self.command = command
        self.args = list(args or [])
        self.headers = dict(headers or {})
        self._process = None
        self._next_id = 0
        self._lock = threading.Lock()
        self._initialized = False
        self.tools: list[dict] = []

    # ----------------------------------------------------------- HTTP-транспорт

    def _post(self, payload: dict) -> dict:
        if not self.url:
            raise McpError(f"[{self.name}] не задан url")
        request_headers = {"Content-Type": "application/json",
                           "Accept": "application/json, text/event-stream",
                           **self.headers}
        response = httpx.post(self.url, json=payload, headers=request_headers,
                              timeout=CALL_TIMEOUT)
        if response.status_code != 200:
            raise McpError(f"[{self.name}] HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            # SSE: берём первое событие с data-строкой JSON-RPC-ответа
            for line in response.text.splitlines():
                if line.startswith("data:"):
                    data = line[5:].strip()
                    if data:
                        return json.loads(data)
            raise McpError(f"[{self.name}] SSE без data-строки")
        return response.json()

    # ---------------------------------------------------------- stdio-транспорт

    def _stdio_request(self, payload: dict) -> dict:
        if not self.command:
            raise McpError(f"[{self.name}] не задан command")
        if self._process is None or self._process.poll() is not None:
            try:
                self._process = subprocess.Popen(
                    [self.command, *self.args],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
            except OSError as error:
                raise McpError(f"[{self.name}] не запустился: {error}") from error
        try:
            self._process.stdin.write(json.dumps(payload) + "\n")
            self._process.stdin.flush()
            line = self._process.stdout.readline()
            if not line:
                raise McpError(f"[{self.name}] процесс замолчал")
            return json.loads(line)
        except OSError as error:
            raise McpError(f"[{self.name}] stdio: {error.__class__.__name__}") from error

    def _request(self, payload: dict) -> dict:
        with self._lock:
            if self.command:
                return self._stdio_request(payload)
            return self._post(payload)

    # ---------------------------------------------------------------- протокол

    def initialize(self) -> list[dict]:
        """Рукопожатие + tools/list. Возвращает список инструментов."""
        self._next_id += 1
        response = self._request({
            "jsonrpc": "2.0", "id": self._next_id, "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "clicky-win", "version": "1.0"},
            }})
        if "error" in response:
            raise McpError(f"[{self.name}] initialize: {response['error']}")
        self._request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._next_id += 1
        listing = self._request({
            "jsonrpc": "2.0", "id": self._next_id, "method": "tools/list"})
        if "error" in listing:
            raise McpError(f"[{self.name}] tools/list: {listing['error']}")
        self.tools = (listing.get("result") or {}).get("tools") or []
        self._initialized = True
        return self.tools

    def call_tool(self, name: str, arguments: dict) -> str:
        """tools/call: текстовый результат (для агента)."""
        if not self._initialized:
            self.initialize()
        self._next_id += 1
        response = self._request({
            "jsonrpc": "2.0", "id": self._next_id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}}})
        if "error" in response:
            raise McpError(f"[{self.name}] {name}: {response['error']}")
        result = response.get("result") or {}
        if result.get("isError"):
            texts = [item.get("text", "") for item in result.get("content") or []
                     if item.get("type") == "text"]
            raise McpError(f"[{self.name}] {name}: {' '.join(texts) or 'ошибка'}")
        texts = [item.get("text", "") for item in result.get("content") or []
                 if item.get("type") == "text"]
        if texts:
            return "\n".join(texts)
        return json.dumps(result, ensure_ascii=False)[:4000]

    def close(self) -> None:
        if self._process is not None:
            try:
                self._process.terminate()
            except Exception:
                pass
            self._process = None

    # ----------------------------------------------------------------- схема

    def tool_schema(self) -> dict:
        """Инструмент сервера в формате OpenAI function-calling."""
        names = [tool.get("name", "?") for tool in self.tools]
        return {
            "type": "function",
            "function": {
                "name": f"mcp_{self.name}",
                "description": (f"MCP-инструменты сервера «{self.name}»: "
                               + ", ".join(names[:20])
                               + ". Аргументы: {\"tool\": имя, \"args\": {...}}"),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tool": {"type": "string", "enum": names},
                        "args": {"type": "object"},
                    },
                    "required": ["tool"],
                },
            },
        }


def load_servers(raw_mcp: list) -> list[McpServer]:
    """[[mcp]] из TOML -> список серверов (не подключённых)."""
    servers: list[McpServer] = []
    for entry in raw_mcp or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        servers.append(McpServer(
            name=name,
            url=str(entry.get("url") or ""),
            command=str(entry.get("command") or ""),
            args=entry.get("args") or [],
            headers=entry.get("headers") or {},
        ))
    return servers
