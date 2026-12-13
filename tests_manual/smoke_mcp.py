"""Смок MCP-коннекторов: настоящий локальный JSON-RPC сервер.

Как «bring any MCP server» в оригинале:
1. load_servers читает [[mcp]] из конфига.
2. initialize + tools/list: инструменты сервера видны.
3. tools/call через агента: mcp_<server> {tool, args} → текст.
4. Ошибка сервера не роняет цикл агента.
5. tool_schema: имя/описание/enum инструментов.

Поднимаем настоящий HTTP-сервер (стандартный http.server) с полным
MCP-протоколом на порту 127.0.0.1 — и подключаемся к нему клиентом.

  python tests_manual\\smoke_mcp.py
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class FakeMcpHandler(BaseHTTPRequestHandler):
    """Полный MCP по HTTP: initialize, tools/list, tools/call."""

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        method = payload.get("method", "")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "test-mcp", "version": "0.1"}}
        elif method == "tools/list":
            result = {"tools": [
                {"name": "echo", "description": "повторить текст",
                 "inputSchema": {"type": "object",
                                 "properties": {"text": {"type": "string"}}}},
                {"name": "add", "description": "сложить два числа",
                 "inputSchema": {"type": "object",
                                 "properties": {"a": {"type": "number"},
                                                 "b": {"type": "number"}}}},
            ]}
        elif method == "tools/call":
            params = payload.get("params") or {}
            name = params.get("name")
            args = params.get("arguments") or {}
            if name == "echo":
                result = {"content": [{"type": "text",
                                       "text": f"эхо: {args.get('text', '')}"}]}
            elif name == "add":
                result = {"content": [{"type": "text",
                                       "text": str(args.get("a", 0) + args.get("b", 0))}]}
            elif name == "boom":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"{}")
                return
            else:
                result = {"isError": True,
                          "content": [{"type": "text", "text": f"нет инструмента {name}"}]}
        else:
            result = {}
        body = json.dumps({"jsonrpc": "2.0", "id": payload.get("id"), "result": result},
                          ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    # поднимаем сервер на свободном порту
    server = HTTPServer(("127.0.0.1", 0), FakeMcpHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. load_servers
        from clicky_win.mcp import load_servers

        servers = load_servers([{"name": "test", "url": base + "/"}])
        assert len(servers) == 1 and servers[0].name == "test"
        print("1. load_servers: [[mcp]] читается в серверы — ок")

        # 2. initialize + tools/list
        server_obj = servers[0]
        tools = server_obj.initialize()
        names = {tool["name"] for tool in tools}
        assert names == {"echo", "add"}, f"инструменты не приехали: {names}"
        print(f"2. initialize + tools/list: {len(tools)} инструмента — ок")

        # 3. tools/call
        result = server_obj.call_tool("echo", {"text": "привет"})
        assert result == "эхо: привет", f"эхо не то: {result!r}"
        result = server_obj.call_tool("add", {"a": 2, "b": 3})
        assert result == "5", f"сложение не то: {result!r}"
        print("3. tools/call: echo и add работают через настоящий сервер — ок")

        # 4. ошибка сервера не роняет
        try:
            server_obj.call_tool("boom", {})
            raise AssertionError("500 не поднял McpError")
        except Exception as error:
            assert "McpError" in type(error).__name__ or "500" in str(error), \
                f"не та ошибка: {error!r}"
        # isError-результат тоже читается как отказ
        try:
            server_obj.call_tool("нет-такого", {})
            raise AssertionError("isError не поднял McpError")
        except Exception as error:
            assert "нет инструмента" in str(error) or "McpError" in type(error).__name__
        print("4. ошибки сервера (HTTP 500, isError) → внятный McpError — ок")

        # 5. tool_schema + диспетчеризация в ToolBox
        from clicky_win.agent.tools import ToolBox

        box = ToolBox(Path("."), Path("."), Path("."), mcp_servers=[server_obj])
        assert box._dispatch_mcp("mcp_test"), "mcp_test не диспетчеризовался"
        assert box._dispatch_mcp("run_shell") is False
        schema = server_obj.tool_schema()
        assert schema["function"]["name"] == "mcp_test"
        assert "echo" in schema["function"]["description"]
        assert set(schema["function"]["parameters"]["properties"]["tool"]["enum"]) == {"echo", "add"}
        # полный вызов через execute() — как это делает агент
        answer = box.execute("mcp_test", json.dumps(
            {"tool": "add", "args": {"a": 20, "b": 22}}))
        assert answer == "42", f"через ToolBox не то: {answer!r}"
        print("5. tool_schema + mcp_test через ToolBox.execute(): 42 — ок")

        # 6. схемы через mcp_tool_schemas (живой сервер)
        schemas = box.mcp_tool_schemas()
        assert len(schemas) == 1 and schemas[0]["function"]["name"] == "mcp_test"
        print("6. mcp_tool_schemas: схема живого сервера в наборе агента — ок")
    finally:
        server.shutdown()

    print("=== смок MCP OK ===")


if __name__ == "__main__":
    main()
