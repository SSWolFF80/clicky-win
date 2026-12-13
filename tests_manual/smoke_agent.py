"""Смоук агент-цикла (M2): mock OpenAI-сервер со сценарием tool_calls.

Проверяет: JobRunner -> tools (update_plan/run_shell/store/read_file) ->
job.json/report.md/.clicky/store.json, индекс скиллов в системном промпте.
Qt не нужен.
"""

from __future__ import annotations

import json
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clicky_win.agent.harness import JobRunner  # noqa: E402
from clicky_win.config import AppConfig  # noqa: E402
from clicky_win.llm_client import LocalChatClient  # noqa: E402

PORT = 9098
captured: dict = {}


def _call(call_id: int, name: str, arguments: dict) -> dict:
    return {"id": f"call_{call_id}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}}


SCENARIO = [
    {"role": "assistant", "content": "составлю план", "tool_calls": [
        _call(1, "update_plan", {"steps": ["собрать файлы", "посчитать", "отчёт"]})]},
    {"role": "assistant", "content": None, "tool_calls": [
        _call(2, "run_shell", {"command": "echo привет > out.txt"})]},
    {"role": "assistant", "content": None, "tool_calls": [
        _call(3, "store", {"key": "itog", "value": "1 файл"})]},
    {"role": "assistant", "content": None, "tool_calls": [
        _call(4, "read_file", {"path": "out.txt"})]},
    {"role": "assistant", "content": "готово: 1 файл, всё чисто"},
]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        pass

    def _json(self, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.endswith("/models"):
            self._json({"data": [{"id": "mock-1"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length))
        messages = payload.get("messages", [])
        if "system" not in captured:
            captured["system"] = messages[0]["content"]
        captured["tools"] = bool(payload.get("tools"))
        if payload.get("stream") is not False:
            self._json({"error": "ожидался stream=false"})
            return
        step = sum(1 for m in messages if m.get("role") == "tool")
        self._json({"choices": [{"message": SCENARIO[min(step, len(SCENARIO) - 1)]}]})


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    config = AppConfig()
    config.llm.base_url = f"http://127.0.0.1:{PORT}/v1"
    config.llm.model = "mock-1"
    out = ROOT / "tests_manual/out"
    out.mkdir(parents=True, exist_ok=True)
    config.agent.workdir = str(out / f"jobs-smoke-{int(time.time())}")
    config.agent.skills_dir = str(ROOT / "skills")

    events: queue.Queue = queue.Queue()
    runner = JobRunner(config, LocalChatClient(config),
                       on_event=lambda kind, payload: events.put((kind, payload)))
    job = runner.start("посчитай файлы в папке и сделай отчёт")
    assert job is not None

    deadline = time.monotonic() + 30
    finished = None
    while time.monotonic() < deadline and finished is None:
        try:
            kind, payload = events.get(timeout=0.5)
        except queue.Empty:
            continue
        print(f"event {kind}: {str(payload)[:100]}")
        if kind in ("finished", "failed"):
            finished = (kind, payload)

    server.shutdown()

    fails: list[str] = []

    def check(label: str, condition: bool) -> None:
        print(("ok   " if condition else "FAIL ") + label)
        if not condition:
            fails.append(label)

    check("задача завершилась", finished is not None and finished[0] == "finished")
    check("отчёт = финальный текст", finished and "готово: 1 файл" in finished[1])
    check("tools в запросе были", captured.get("tools") is True)
    check("скилл-индекс в системном промпте",
          "folder-report" in captured.get("system", "") and "Скиллы" in captured.get("system", ""))
    job_json = json.loads((job.dir / "job.json").read_text(encoding="utf-8"))
    check("job.json status=done", job_json["status"] == "done")
    check("план сохранён (3 шага)", len(job_json.get("plan", [])) == 3)
    report = (job.dir / "report.md").read_text(encoding="utf-8")
    check("report.md записан", "готово: 1 файл" in report)
    check("run_shell реально создал файл", (job.dir / "out.txt").is_file())
    store = json.loads((job.dir / ".clicky/store.json").read_text(encoding="utf-8"))
    check("store/load working", store.get("itog") == "1 файл")
    check("статус раннера актуален", runner.current is not None
          and runner.current.status == "done")

    print("SMOKE AGENT:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
