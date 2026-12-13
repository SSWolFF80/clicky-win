"""Диагностика-2: complete() с ПОЛНЫМ набором инструментов агента.

Отличие от diag_agent_tools.py: настоящий системный промпт, все схемы
инструментов, скиллы, контекст стола — как в реальной задаче.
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

from clicky_win.agent.harness import AGENT_SYSTEM_PROMPT, _job_system_prompt, Job
from clicky_win.agent.skills import index_block, load_skills
from clicky_win.agent.tools import tool_schemas
from clicky_win.context import desktop_context

job_dir = Path(__file__).resolve().parent / "out" / "diag_job"
job_dir.mkdir(parents=True, exist_ok=True)
job = Job(id="diag", prompt="нажми в блокноте меню Вид", dir=job_dir)

skills_index = index_block(load_skills(config and Path("skills")))
system_prompt = _job_system_prompt(job, skills_index)
user_content = job.prompt
ctx = desktop_context()
if ctx:
    user_content = f"{job.prompt}\n\nконтекст рабочего стола на старте:\n{ctx}"

tools = tool_schemas()
print(f"инструментов: {len(tools)}", flush=True)
print(f"символов в system: {len(system_prompt)}", flush=True)

messages = [
    {"role": "system", "content": system_prompt},
    {"role": "user", "content": user_content},
]

model = config.agent.model or client.resolve_model()
print(f"модель: {model}", flush=True)
print("шлю complete() с полным набором…", flush=True)
started = time.time()
try:
    message = client.complete(messages, model, tools=tools, max_tokens=1500)
    elapsed = time.time() - started
    print(f"ответ через {elapsed:.1f} c", flush=True)
    print(f"content: {str(message.get('content'))[:200]!r}", flush=True)
    calls = message.get("tool_calls") or []
    print(f"tool_calls: {[c['function']['name'] for c in calls]!r}", flush=True)
except Exception as error:
    elapsed = time.time() - started
    print(f"СБОЙ через {elapsed:.1f} c: {error!r}", flush=True)
