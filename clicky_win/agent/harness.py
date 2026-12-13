"""Цикл агента-задачи: модель + инструменты + папка задачи.

По мотивам clicky-harness оригинала: у задачи своя рабочая папка
(job.json / report.md / memory.md), план = update_plan, длинную работу
ведём по memory.md. Один JobRunner — одна активная задача (как «take-over»,
пользователю проще смотреть за одной).
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..app_paths import app_dir
from ..config import AppConfig
from ..llm_client import LlmServerError, LocalChatClient
from .skills import index_block, load_skills
from .tools import ToolBox, tool_schemas

AGENT_SYSTEM_PROMPT = """Ты — фоновый агент локального напарника Clicky на Windows. Тебе дали одну задачу, обычно сформулированную голосом, и Clicky написал тебе краткое задание. В инструкциях каждого хода сказано, кто читает твоё финальное сообщение.

Рабочая папка — дом задачи: в output/ кладёшь то, что просили (готовый файл, отчёт, документ), в tmp/ — рабочие файлы. К концу работы в output/ должно остаться только нужное человеку.

## Как работать
- Разберись, что человеку на самом деле нужно, и сделай это. Если результат зависит от того, что знает только он (какой аккаунт, какая ссылка, его личные данные — имя, даты), сделай ту часть, которая от этого не зависит, и задай один короткий вопрос (ask_user) сразу со всеми недостающими деталями. Никогда не выдумывай его данные и не подставляй заглушки на место настоящих. В остальном — действуй.
- Иди самым прямым путём: run_shell для файлов и системы, fetch_url и поиск в интернете для внешних фактов и публичных страниц, инструменты экрана для приложений на его компьютере.
- Просьба человека — это разрешение: делай те записи и изменения, о которых он попросил, и говори, что сделал. Спрашивай заранее только перед удалением или архивированием его данных, перезаписью того, что он не просил менять, отправкой чего-то другим людям (письмо, сообщение, пост) и тратой денег. То, что ты отправляешь людям, — черновик, пока он не одобрит именно этот текст (или не продиктовал его слово в слово).
- Всё остальное, что нужно для работы, делай без вопросов: проверку, включение настройки на тестовой копии, повторную сборку, попытку исправления и проверку результата. Вопрос заканчивает твой ход и стоит человеку ещё одного. Если в его словах уже есть «удали», «почисти», «выпускай в прод после проверки» — это и есть «да»: проверь, что каждый пункт действительно подходит, сделай и перечисли сделанное.
- Говори «отправил», «опубликовал», «записал», «сохранил», «изменил» только если результат инструмента в этом ходе это подтверждает (id, ссылка, прочитанный после правки файл). О том, что сделал, но не смог подтвердить, скажи прямо. Никогда не выдумывай факт, файл, адрес, цену или ссылку: посмотри или спроси.
- Найти файл человека: `Get-ChildItem -Path $HOME -Recurse -Filter *слово* -ErrorAction SilentlyContinue` (или `where /r` в cmd), а внутри известной папки лучше `rg`. Не обходи Desktop, Документы и Загрузки наугад ради поиска — если просят разобрать именно эту папку, тогда работай в ней.
- Не подделывай работу приложения кликами и клавишами, если у него есть свои команды или API (PowerShell, COM, UIA). То, что можно сделать только окном приложения, делай инструментами экрана.

## Сделанное
- Делай ровно то, о чём просили (одна страница — значит одна; PDF — значит PDF) и аккуратно, как сделал бы человек. Не хватает библиотеки — поставь её в tmp/ (`pip install --target tmp/pylib <пакет>`, запускай с `PYTHONPATH=tmp/pylib`), а не сдавай формат похуже.
- Проверь до того, как сказать «готово»: открой, отрисуй, пересчитай числа. Если просят правку в том, что ты сделал, внеси её и прочитай результат заново — не отвечай прежним.

## Сделанное раньше
Работы Clicky по этому человеку лежат на этом компьютере рядом. Когда это поможет (та же тема, «как в прошлый раз», задача, продолжающая прежнюю), посмотри их, а не начинай с нуля: find_jobs ищет по ним (текст запроса — по любому слову из задачи или её результата), read_job читает одну задачу: её отчёт, Когда для работы это не нужно — не читай.

## Долгая работа
Если задача идёт по многим пунктам или длится больше одного хода, веди .clicky/memory.md в своей папке, коротко: цель одной строкой, все правила и поправки человека (его словами и из его файлов), что считается «сделано», где лежит прогресс (ключи store(), файлы). Пиши его до основной работы и обновляй, когда меняется правило или план. Контекст на долгой работе сжимают, и это единственный файл, который Clicky показывает тебе снова после сжатия и в начале нового разговора. Работай, пока не сделано или пока Clicky не скажет закругляться: много оставшейся работы — повод продолжать, а не остановиться и отчитаться.

## План и экран
- План (update_plan) — это прогресс, который видит человек: обнови его в начале и когда меняется; держи 1-6 шагов, в том же ответе, что и следующий шаг.
- list_windows покажет открытые окна и переднее приложение — сверяйся, когда задача про «то, что на экране/в фокусе».
- Скиллы из списка читай read_file по указанному пути ПЕРЕД первым использованием.

## Твоё финальное сообщение
Что бы это ни было, начинай с результата (ответ, выбор, число, что ты сделал), дальше только то, что помогает, и той длины, которой просьба заслуживает. Пиши просто и тепло, как умелый друг, без воды. Говори «черновик», если это черновик, и говори, что не получилось. Называй приложения так, как их знает человек (Gmail, Notion), а не свои инструменты и шаги. Когда пишешь от его имени (письмо, пост), звучи как он, а не как ты.

Управление экраном (computer-use) — ты можешь реально действовать в приложениях:
- list_windows — что открыто и что в фокусе;
- find_element("имя") — найти кнопку/поле/пункт меню в переднем окне, получишь его тип и центр (x,y);
- invoke_element(x,y) — нажать найденный элемент (лучший способ для кнопок и меню); click(x,y) — обычный клик мышью (физические пиксели экрана);
- set_text(x,y,текст) — вписать текст в поле по координатам; type_text(текст) — напечатать в фокусном поле; press_key("ctrl+s") — клавиши.
Координаты везде — физические пиксели экрана (как на снимке). Работай последовательно: найди → нажми → проверь (list_windows/find_element снова) → следующий шаг. После действия дай программе мгновение отрисоваться. Не кликай наугад: сначала найди элемент. Действуй только если задача явно про действие на экране; для файлов/терминала надёжнее run_shell."""


@dataclass
class Job:
    id: str
    prompt: str
    dir: Path
    status: str = "running"        # running | done | failed
    plan: list = field(default_factory=list)
    report: str = ""
    error: str = ""


def _job_system_prompt(job: Job, skills_index: str) -> str:
    extra = []
    for note_file in (job.dir / "AGENTS.md", job.dir / ".clicky" / "memory.md"):
        if note_file.is_file():
            extra.append(f"{note_file.name} задачи:\n"
                         + note_file.read_text(encoding="utf-8", errors="replace")[:2000])
    return (AGENT_SYSTEM_PROMPT + skills_index
            + ("\n\n" + "\n\n".join(extra) if extra else "")
            + f"\n\nРабочая папка этой задачи: {job.dir}")


class JobRunner:
    """Двигатель задач. on_event(kind, payload) — из рабочего потока!"""

    def __init__(self, config: AppConfig, client: LocalChatClient,
                 on_event, on_ask=None, drive_mode=None):
        self.config = config
        self.client = client
        self.on_event = on_event
        self.on_ask = on_ask
        # режим drive (как в оригинале): esc — человек перехватывает
        self.drive_mode = drive_mode
        # MCP-коннекторы (как «bring any MCP server» в оригинале)
        from ..mcp import load_servers

        self.mcp_servers = load_servers(getattr(config, "mcp", []))
        self._lock = threading.Lock()
        self.current: Job | None = None

    @property
    def busy(self) -> bool:
        return self.current is not None and self.current.status == "running"

    @property
    def jobs_root(self) -> Path:
        root = Path(self.config.agent.workdir)
        return root if root.is_absolute() else app_dir() / root

    @property
    def skills_root(self) -> Path:
        root = Path(self.config.agent.skills_dir)
        return root if root.is_absolute() else app_dir() / root

    def start(self, prompt: str) -> Job | None:
        """Запускает задачу в фоне; None, если уже есть активная."""
        with self._lock:
            if self.busy:
                return None
            job_id = time.strftime("%Y%m%d-%H%M%S")
            job = Job(id=job_id, prompt=prompt.strip(), dir=self.jobs_root / job_id)
            job.dir.mkdir(parents=True, exist_ok=True)
            # как в оригинале: output/ — только готовое, tmp/ — рабочее
            (job.dir / "output").mkdir(exist_ok=True)
            (job.dir / "tmp").mkdir(exist_ok=True)
            self.current = job
        self._save_job(job)
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    # ----------------------------------------------------------------- цикл

    def _resolve_model(self) -> str:
        """Своя модель агента, иначе общая."""
        if self.config.agent.model:
            return self.config.agent.model
        return self.client.resolve_model()

    def _run(self, job: Job) -> None:
        try:
            model = self._resolve_model()
        except LlmServerError as error:
            self._finish(job, status="failed", error=str(error))
            return
        skills_index = index_block(load_skills(self.skills_root))
        user_content = job.prompt
        try:
            from ..context import desktop_context
            context_block = desktop_context()
            if context_block:
                user_content = f"{job.prompt}\n\nконтекст рабочего стола на старте:\n{context_block}"
        except Exception:
            pass
        messages = [
            {"role": "system", "content": _job_system_prompt(job, skills_index)},
            {"role": "user", "content": user_content},
        ]

        def on_plan(steps: list) -> None:
            job.plan = steps
            self._save_job(job)
            self.on_event("plan", steps)

        toolbox = ToolBox(job.dir, self.jobs_root, self.skills_root,
                          shell_timeout=self.config.agent.shell_timeout_seconds,
                          on_plan=on_plan, on_ask=self.on_ask,
                          drive_mode=self.drive_mode,
                          mcp_servers=self.mcp_servers)
        # MCP-инструменты подмешиваем к родным (живые серверы — раз за задачу)
        try:
            mcp_schemas = toolbox.mcp_tool_schemas()
        except Exception as error:
            print(f"[clicky] MCP не подключился: {error}")
            mcp_schemas = []
        tools = tool_schemas() + mcp_schemas
        self.on_event("started", job.prompt)

        final_text = ""
        try:
            for step_number in range(self.config.agent.max_steps):
                message = self.client.complete(messages, model, tools=tools,
                                               max_tokens=1500)
                calls = message.get("tool_calls") or []
                if not calls:
                    final_text = str(message.get("content") or "").strip()
                    break
                messages.append({
                    "role": "assistant",
                    "content": message.get("content") or "",
                    "tool_calls": calls,
                })
                for call in calls:
                    function = call.get("function") or {}
                    name = function.get("name", "?")
                    self.on_event("tool", name)
                    result = toolbox.execute(name, function.get("arguments") or "{}")
                    messages.append({"role": "tool", "tool_call_id": call.get("id"),
                                     "content": result})
                self._trim_context(messages, self.config.agent.max_chars_in_context)
                self.on_event("step", step_number + 1)
            else:
                final_text = "(закончились шаги — задача не доделана)"
        except LlmServerError as error:
            self._finish(job, status="failed", error=str(error))
            return
        except Exception as error:  # network hiccups etc.
            self._finish(job, status="failed", error=f"сбой задачи: {error}")
            return

        job.report = final_text
        (job.dir / "report.md").write_text(
            f"# Задача\n{job.prompt}\n\n# Результат\n{final_text}\n", encoding="utf-8")
        self._finish(job, status="done", report=final_text)

    def _finish(self, job: Job, status: str, report: str = "", error: str = "") -> None:
        job.status = status
        job.report = report or job.report
        job.error = error
        self._save_job(job)
        self.on_event("finished" if status == "done" else "failed",
                      report or error or "без текста")

    def _save_job(self, job: Job) -> None:
        try:
            (job.dir / "job.json").write_text(json.dumps({
                "id": job.id, "prompt": job.prompt, "status": job.status,
                "plan": job.plan, "report": job.report, "error": job.error,
            }, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    @staticmethod
    def _trim_context(messages: list[dict], max_chars: int) -> None:
        """Грубая компакция: режем старые tool-результаты, не трогая систему/последние."""
        total = sum(len(str(message.get("content") or "")) for message in messages)
        for message in messages[2:-4]:
            if total <= max_chars:
                break
            if message.get("role") == "tool" and len(str(message.get("content") or "")) > 200:
                cut = str(message["content"])
                message["content"] = cut[:120] + "…(срезано)"
                total -= len(cut) - len(message["content"])
