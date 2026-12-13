"""Инструменты агента: схемы OpenAI function-calling + реализация.

Набор — сознательно маленький аналог инструментов оригинального харнеса:
update_plan / run_shell / read_file / fetch_url / store / load / ask_user.
execute() НИКОГДА не бросает исключение: ошибка приходит текстом результата,
чтобы цикл агента мог её переварить.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
from pathlib import Path

import httpx

MAX_TOOL_OUTPUT = 4000
MAX_FETCH_TEXT = 6000
MAX_STORE_VALUE = 3000


def tool_schemas() -> list[dict]:
    def fn(name: str, description: str, parameters: dict) -> dict:
        return {"type": "function", "function": {
            "name": name, "description": description, "parameters": parameters}}

    string_array = {"type": "array", "items": {"type": "string"}}
    return [
        fn("update_plan", "Обновить план задачи: чек-лист шагов 1-6 строк. "
                          "Звать в начале и при каждом изменении плана.",
           {"type": "object", "properties": {"steps": string_array}, "required": ["steps"]}),
        fn("run_shell", "Выполнить команду в PowerShell/cmd рабочей папки задачи. "
                        "Вывод возвращается текстом (обрезается).",
           {"type": "object", "properties": {"command": {"type": "string"}},
            "required": ["command"]}),
        fn("read_file", "Прочитать текстовый файл (путь абсолютный или относительно "
                        "рабочей папки). Для SKILL.md — читать перед использованием скилла.",
           {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}),
        fn("fetch_url", "Скачать страницу по http(s) и вернуть текст (теги вырезаются).",
           {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}),
        fn("store", f"Запомнить короткую заметку задачи (до {MAX_STORE_VALUE} символов) по ключу.",
           {"type": "object", "properties": {"key": {"type": "string"},
                                             "value": {"type": "string"}},
            "required": ["key", "value"]}),
        fn("load", "Достать заметку, сохранённую store(), по ключу.",
           {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}),
        fn("ask_user", "Спросить пользователя один конкретный вопрос (блокирует задачу "
                       "до ответа; использовать только когда без ответа не обойтись).",
           {"type": "object", "properties": {"question": {"type": "string"}},
            "required": ["question"]}),
        fn("list_windows", "Показать, что сейчас открыто на компьютере пользователя: "
                           "приложение на переднем плане и заголовки окон. Вызывать, "
                           "когда нужно понять контекст (браузер/редактор/терминал).",
           {"type": "object", "properties": {}}),
        fn("find_element", "Найти в ПЕРЕДНЕМ окне элемент по (части) имени — вернёт его "
                           "тип и ЦЕНТР в физических пикселях экрана. Дальше нажми его "
                           "через invoke_element по этому центру. Имена элементов — "
                           "на языке интерфейса приложения (чаще английском: View, File, "
                           "Edit): если русский запрос не нашёлся, повтори по-английски.",
           {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),
        fn("invoke_element", "Нажать UIA-элемент по его координатам (центр из find_element) — "
                             "программный клик по кнопке/пункту меню; если Invoke не "
                             "поддерживается, делает обычный клик мышью.",
           {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}},
            "required": ["x", "y"]}),
        fn("invoke_by_name", "Быстро нажать элемент переднего окна по (части) имени — "
                             "кнопку, пункт меню, чекбокс — без координат и без мыши. "
                             "Самый надёжный способ «нажать Х». Имена — на языке "
                             "интерфейса (View/File/Edit): не нашлось по-русски — "
                             "повтори по-английски.",
           {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),
        fn("click", "Обычный клик мышью в точке (x,y) — физические пиксели экрана. "
                    "button: left|right|middle; double: true для двойного клика.",
           {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"},
                                             "button": {"type": "string"}, "double": {"type": "boolean"}},
            "required": ["x", "y"]}),
        fn("type_text", "Напечатать текст в поле, которое сейчас в фокусе (кириллица тоже). "
                        "press_enter=true — нажать Enter после ввода.",
           {"type": "object", "properties": {"text": {"type": "string"},
                                             "press_enter": {"type": "boolean"}}, "required": ["text"]}),
        fn("set_text", "Записать текст прямо в текстовое поле по его координатам через UIA "
                       "(без фокуса и раскладки); если поле не поддерживает — клик + ввод.",
           {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"},
                                             "text": {"type": "string"}}, "required": ["x", "y", "text"]}),
        fn("press_key", "Нажать клавишу или комбинацию: 'enter', 'tab', 'esc', 'ctrl+s', "
                        "'alt+tab', 'ctrl+shift+t'.",
           {"type": "object", "properties": {"keys": {"type": "string"}}, "required": ["keys"]}),
        fn("find_jobs", "Найти прошлые задачи Clicky по этому компьютеру: ищет по тексту "
                        "задачи и отчёта в папках задач. Вернёт id, дату, статус, текст задачи "
                        "и начало отчёта. Зови, когда просят «как в прошлый раз», продолжить "
                        "прежнюю работу или вспомнить, что уже делали.",
           {"type": "object", "properties": {"query": {"type": "string"},
                                             "limit": {"type": "integer"}},
            "required": ["query"]}),
        fn("read_job", "Прочитать прошлую задачу целиком: полный отчёт и (опционально) "
                       "план и память .clicky/memory.md. Идентификатор — из find_jobs "
                       "(например '20260115-083012').",
           {"type": "object", "properties": {"job_id": {"type": "string"},
                                             "with_memory": {"type": "boolean"}},
            "required": ["job_id"]}),
    ]


class ToolBox:
    def __init__(self, job_dir: Path, workdir_root: Path, skills_root: Path,
                 shell_timeout: int = 120, on_plan=None, on_ask=None,
                 drive_mode=None, mcp_servers=None):
        self.job_dir = job_dir
        self.workdir_root = workdir_root
        self.skills_root = skills_root
        self.shell_timeout = shell_timeout
        self.on_plan = on_plan
        self.on_ask = on_ask
        # режим drive (перехват esc): включается при первом computer-use действии
        self.drive_mode = drive_mode
        # MCP-коннекторы (как «bring any MCP server» в оригинале)
        self.mcp_servers = list(mcp_servers or [])
        self.store_file = job_dir / ".clicky" / "store.json"

    # ------------------------------------------------------------- публичное

    DRIVE_TOOLS = {
        "invoke_element", "invoke_by_name", "click", "type_text",
        "set_text", "press_key", "find_element",
    }

    def execute(self, name: str, arguments_json: str) -> str:
        try:
            arguments = json.loads(arguments_json or "{}")
        except json.JSONDecodeError:
            return "аргументы tools — невалидный JSON"
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None and self._dispatch_mcp(name):
            handler = self._tool_mcp  # mcp_<server> → общий MCP-вызов
        if handler is None:
            return f"нет такого инструмента: {name}"
        # первое computer-use действие — Clicky «ведёт мышью» (как drive
        # в оригинале): включаем режим с esc-перехватом
        self._maybe_enter_drive(name)
        try:
            return handler(arguments)[:MAX_TOOL_OUTPUT]
        except Exception as error:  # цикл агента не должен падать
            return f"ошибка {name}: {error.__class__.__name__}: {error}"

    def _maybe_enter_drive(self, tool_name: str) -> None:
        drive = getattr(self, "drive_mode", None)
        if drive is None or tool_name not in self.DRIVE_TOOLS:
            return
        try:
            if not drive.active:
                drive.enter()
        except Exception:
            pass

    # ------------------------------------------------------ MCP-коннекторы

    def _tool_mcp(self, args: dict) -> str:
        """mcp_<server> {tool, args}: вызвать инструмент MCP-сервера."""
        # имя инструмента приходит как mcp_<server> через execute(),
        # поэтому диспетчеризуем по self._current_mcp_name
        server = getattr(self, "_current_mcp_server", None)
        if server is None:
            return "MCP-сервер не подключён"
        tool = str(args.get("tool") or "").strip()
        if not tool:
            return "укажи имя инструмента (tool) из списка"
        tool_args = args.get("args") or {}
        if isinstance(tool_args, str):
            try:
                tool_args = json.loads(tool_args)
            except json.JSONDecodeError:
                tool_args = {}
        try:
            return server.call_tool(tool, tool_args)
        except Exception as error:
            return f"MCP {server.name}.{tool}: {error.__class__.__name__}: {error}"

    def mcp_tool_schemas(self) -> list[dict]:
        """Схемы mcp_<name> для серверов, которые реально подключились."""
        schemas = []
        for server in self.mcp_servers:
            try:
                if not server.tools:
                    server.initialize()
                if server.tools:
                    schemas.append(server.tool_schema())
            except Exception as error:
                print(f"[clicky] MCP {server.name} не подключился: {error}")
        return schemas

    def _dispatch_mcp(self, name: str) -> bool:
        """True, если name — это mcp_<server>: поднимаем флаг для _tool_mcp."""
        if not name.startswith("mcp_"):
            return False
        server_name = name[4:]
        for server in self.mcp_servers:
            if server.name == server_name:
                self._current_mcp_server = server
                return True
        return False

    def restored_keys(self) -> list[str]:
        return sorted(self._read_store().keys())

    # -------------------------------------------------------------- инструменты

    def _tool_update_plan(self, args: dict) -> str:
        steps = args.get("steps") or args.get("plan") or []
        steps = [str(step).strip() for step in steps if str(step).strip()][:8]
        if self.on_plan is not None:
            self.on_plan(steps)
        return f"план обновлён: {len(steps)} шагов"

    def _tool_run_shell(self, args: dict) -> str:
        command = str(args.get("command", "")).strip()
        if not command:
            return "пустая команда"
        try:
            completed = subprocess.run(
                command, shell=True, cwd=str(self.job_dir), capture_output=True,
                text=True, timeout=self.shell_timeout, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return f"команда превысила {self.shell_timeout} c и снята"
        parts = [f"exit={completed.returncode}"]
        if completed.stdout.strip():
            parts.append(completed.stdout.strip())
        if completed.stderr.strip():
            parts.append("stderr:\n" + completed.stderr.strip())
        return "\n".join(parts) or "готово, вывод пустой"

    def _tool_read_file(self, args: dict) -> str:
        raw_path = str(args.get("path", "")).strip()
        if not raw_path:
            return "не указан путь"
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = (self.job_dir / candidate).resolve()
        if not candidate.is_file():
            return f"файл не найден: {candidate}"
        if candidate.stat().st_size > 400_000:
            return f"файл слишком большой для чтения целиком: {candidate}"
        text = candidate.read_text(encoding="utf-8", errors="replace")
        if len(text) > MAX_FETCH_TEXT:
            text = text[:MAX_FETCH_TEXT] + "\n…(обрезано)"
        return text

    def _tool_fetch_url(self, args: dict) -> str:
        url = str(args.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            return "нужен http(s) адрес"
        with httpx.Client(timeout=httpx.Timeout(8.0, read=20.0),
                          follow_redirects=True) as client:
            response = client.get(url, headers={"User-Agent": "ClickyLocalAgent/1.0"})
        content_type = response.headers.get("content-type", "")
        text = response.text
        if "html" in content_type or text.lstrip().startswith("<"):
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"[ \t]+", " ", text)
            text = re.sub(r"\n\s*\n+", "\n", text)
        text = text.strip()
        if len(text) > MAX_FETCH_TEXT:
            text = text[:MAX_FETCH_TEXT] + "\n…(обрезано)"
        return f"HTTP {response.status_code}\n{text}"

    def _tool_store(self, args: dict) -> str:
        key = re.sub(r"[^0-9A-Za-zа-яА-Я_.-]", "_", str(args.get("key", "")))[:60]
        if not key:
            return "нужен ключ"
        value = str(args.get("value", ""))[:MAX_STORE_VALUE]
        store = self._read_store()
        store[key] = value
        self.store_file.parent.mkdir(parents=True, exist_ok=True)
        self.store_file.write_text(json.dumps(store, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
        return f"сохранено: {key}"

    def _tool_load(self, args: dict) -> str:
        key = str(args.get("key", ""))
        return self._read_store().get(key, "(пусто — ключ не найден)")

    def _tool_list_windows(self, args: dict) -> str:
        from ..context import frontmost, visible_windows

        front = frontmost()
        if not front:
            return "не удалось прочитать окна"
        rows = [f"ПЕРЕДНИЙ ПЛАН: {front['exe'] or '?'} — «{front['title']}» (hwnd={front['hwnd']})"]
        for win in visible_windows(20):
            rows.append(f"{win['exe'] or '?'} — «{win['title']}»")
        return "\n".join(rows)

    def _tool_find_element(self, args: dict) -> str:
        from .. import desktop_actions as da

        name = str(args.get("name", "")).strip()
        if not name:
            return "укажи имя элемента (хотя бы часть слова)"
        try:
            limit = max(1, min(15, int(args.get("limit", 8))))
        except (TypeError, ValueError):
            limit = 8
        found = da.find_element(name, limit=limit)
        if not found:
            return (f"в переднем окне нет элементов с именем, содержащим «{name}». "
                    "Попробуй короче/иначе или спереди list_windows.")
        rows = [f"ПЕРЕДНЕЕ ОКНО — найдено {len(found)} (координаты — физические пиксели):"]
        for i, item in enumerate(found, 1):
            rows.append(f"{i}. «{item['name']}» тип={item['type']} "
                        f"центр=({item['x']},{item['y']}) нажимаемо={item['invokable']}")
        rows.append("дальше invoke_element(x,y) по нужному центру")
        return "\n".join(rows)

    def _tool_invoke_element(self, args: dict) -> str:
        from .. import desktop_actions as da

        x, y = args.get("x"), args.get("y")
        if x is None or y is None:
            return "нужны координаты x,y элемента (из find_element)"
        ok, message = da.invoke(float(x), float(y))
        if ok:
            return message
        return message + "\n(резерв — обычный клик)\n" + da.click(float(x), float(y))

    def _tool_invoke_by_name(self, args: dict) -> str:
        from .. import desktop_actions as da

        name = str(args.get("name", "")).strip()
        if not name:
            return "укажи имя элемента (хотя бы часть)"
        ok, message = da.invoke_by_name(name)
        return message

    def _tool_click(self, args: dict) -> str:
        from .. import desktop_actions as da

        x, y = args.get("x"), args.get("y")
        if x is None or y is None:
            return "нужны координаты x,y (физические пиксели экрана)"
        return da.click(float(x), float(y), str(args.get("button", "left")),
                        bool(args.get("double", False)))

    def _tool_type_text(self, args: dict) -> str:
        from .. import desktop_actions as da

        text = str(args.get("text", ""))
        if not text:
            return "пустой текст"
        result = da.type_text(text)
        if args.get("press_enter"):
            result += "\n" + da.press_key("enter")
        return result

    def _tool_set_text(self, args: dict) -> str:
        from .. import desktop_actions as da

        x, y = args.get("x"), args.get("y")
        text = str(args.get("text", ""))
        if x is None or y is None:
            return "нужны координаты x,y поля"
        ok, message = da.set_text(float(x), float(y), text)
        if ok:
            return message
        return (message + "\n(резерв: клик по полю + обычный ввод)\n"
                + da.click(float(x), float(y)) + "\n" + da.type_text(text))

    def _tool_press_key(self, args: dict) -> str:
        from .. import desktop_actions as da

        return da.press_key(str(args.get("keys", "")))

    def _tool_ask_user(self, args: dict) -> str:
        question = str(args.get("question", "")).strip()
        if not question:
            return "пустой вопрос"
        if self.on_ask is None:
            return "спросить не у кого (нет интерфейса) — решай сам"
        answer = self.on_ask(question)
        return answer.strip() if answer else "(пользователь не ответил)"

    # -------------------------------------------------- история задач (find_jobs/read_job)

    def _tool_find_jobs(self, args: dict) -> str:
        query = str(args.get("query", "")).strip().lower()
        if not query:
            # без запроса — просто последние задачи
            query = ""
        try:
            limit = max(1, min(15, int(args.get("limit", 6))))
        except (TypeError, ValueError):
            limit = 6
        matches = []
        # папки задач: workdir_root/YYYYMMDD-HHMMSS/job.json
        for job_file in sorted(self.workdir_root.glob("*/job.json"),
                               key=lambda p: p.parent.name, reverse=True):
            if len(matches) >= limit:
                break
            try:
                data = json.loads(job_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            # текущая задача не нужна в выдаче
            if self.job_dir is not None and job_file.parent == self.job_dir:
                continue
            prompt = str(data.get("prompt") or "")
            report = str(data.get("report") or "")
            if query and not (query in prompt.lower() or query in report.lower()):
                continue
            matches.append({
                "id": data.get("id") or job_file.parent.name,
                "status": data.get("status") or "?",
                "prompt": prompt,
                "report_head": report[:200],
            })
        if not matches:
            return (f"по запросу «{args.get('query', '')}» прошлых задач не нашлось"
                    if query else "прошлых задач пока нет")
        rows = [f"найдено задач: {len(matches)} (читай подробно через read_job):"]
        for item in matches:
            rows.append(f"- {item['id']} [{item['status']}] {item['prompt'][:100]}"
                        + (f" → {item['report_head'][:80]}" if item["report_head"] else ""))
        return "\n".join(rows)

    def _tool_read_job(self, args: dict) -> str:
        job_id = str(args.get("job_id", "")).strip()
        if not job_id:
            return "укажи id задачи из find_jobs"
        with_memory = bool(args.get("with_memory", False))
        # защита от пути вне папки задач: только имя каталога
        safe_id = re.sub(r"[^0-9A-Za-z_-]", "", job_id)
        job_dir = self.workdir_root / safe_id
        job_file = job_dir / "job.json"
        if not job_file.is_file():
            return f"задача {safe_id} не найдена"
        try:
            data = json.loads(job_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return f"задача {safe_id} не читается"
        parts = [
            f"задача {safe_id} [{data.get('status')}]",
            f"задание: {data.get('prompt') or ''}",
        ]
        report_file = job_dir / "report.md"
        if report_file.is_file():
            report = report_file.read_text(encoding="utf-8", errors="replace")
            if len(report) > 4000:
                report = report[:4000] + "\n…(обрезано)"
            parts.append(f"отчёт (report.md):\n{report}")
        elif data.get("report"):
            parts.append(f"отчёт: {data['report']}")
        plan = data.get("plan") or []
        if plan:
            parts.append("план:\n" + "\n".join(f"· {step}" for step in plan))
        if with_memory:
            memory_file = job_dir / ".clicky" / "memory.md"
            if memory_file.is_file():
                memory = memory_file.read_text(encoding="utf-8", errors="replace")[:2000]
                parts.append(f"память задачи (memory.md):\n{memory}")
        return "\n\n".join(parts)

    # ----------------------------------------------------------------- хранение

    def _read_store(self) -> dict:
        try:
            return json.loads(self.store_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
