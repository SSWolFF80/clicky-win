"""Смок истории задач: find_jobs / read_job (как в оригинальном харнесе).

Проверяет:
1. find_jobs находит прошлую задачу по слову из задания И из отчёта.
2. find_jobs не показывает текущую задачу.
3. read_job отдаёт задание + отчёт + план (+ memory по флагу).
4. read_job с левым id — внятный отказ, путь наружу не проходит.

  python tests_manual\\smoke_job_history.py
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.agent.tools import ToolBox, tool_schemas


def make_env():
    """Папка задач с двумя прошлыми задачами + текущая."""
    root = Path(tempfile.mkdtemp(prefix="clicky_jobs_"))
    # прошлая задача 1: про загрузки
    job1 = root / "20260110-090000"
    job1.mkdir(parents=True)
    (job1 / "job.json").write_text(json.dumps({
        "id": "20260110-090000", "prompt": "разбери папку загрузок",
        "status": "done", "report": "найдено 14 старых установщиков",
        "plan": ["посмотреть", "составить список"]}, ensure_ascii=False), encoding="utf-8")
    (job1 / "report.md").write_text(
        "# Задача\nразбери папку загрузок\n\n# Результат\nнайдено 14 старых установщиков\n",
        encoding="utf-8")
    # прошлая задача 2: про календарь
    job2 = root / "20260111-100000"
    job2.mkdir(parents=True)
    (job2 / "job.json").write_text(json.dumps({
        "id": "20260111-100000", "prompt": "проверь календарь на неделю",
        "status": "done", "report": "три встречи: вторник, четверг, пятница"},
        ensure_ascii=False), encoding="utf-8")
    # текущая задача (не должна попадать в выдачу)
    current = root / "20260112-120000"
    current.mkdir(parents=True)
    (current / "job.json").write_text(json.dumps({
        "id": "20260112-120000", "prompt": "разбери папку загрузок ещё раз",
        "status": "running", "report": ""}, ensure_ascii=False), encoding="utf-8")
    return root, current


def main():
    names = {tool["function"]["name"] for tool in tool_schemas()}
    assert "find_jobs" in names and "read_job" in names, f"инструменты не зарегистрированы: {names}"
    print(f"0. схемы: find_jobs и read_job в наборе (всего {len(names)} инструментов) — ок")

    root, current = make_env()
    box = ToolBox(current, root, root)  # текущая задача = current

    # 1. поиск по слову из задания
    result = box.execute("find_jobs", json.dumps({"query": "загруз"}))
    assert "20260110-090000" in result, f"не нашёл по слову задания: {result}"
    assert "20260112" not in result, "текущая задача попала в выдачу"
    assert "[done]" in result
    print("1. find_jobs по слову из задания находит прошлую, текущую не показывает — ок")

    # 2. поиск по слову из отчёта
    result = box.execute("find_jobs", json.dumps({"query": "встреч"}))
    assert "20260111-100000" in result, f"не нашёл по слову отчёта: {result}"
    print("2. find_jobs по слову из отчёта находит — ок")

    # 3. пустой запрос — просто последние
    result = box.execute("find_jobs", json.dumps({"query": ""}))
    assert "20260111-100000" in result and "20260110-090000" in result
    print("3. find_jobs без запроса отдаёт последние — ок")

    # 4. read_job с планом
    result = box.execute("read_job", json.dumps({"job_id": "20260110-090000"}))
    assert "разбери папку загрузок" in result
    assert "найдено 14 старых установщиков" in result
    assert "план" in result and "посмотреть" in result
    print("4. read_job: задание + отчёт + план — ок")

    # 5. read_job с memory
    memory_dir = root / "20260110-090000" / ".clicky"
    memory_dir.mkdir()
    (memory_dir / "memory.md").write_text("правило: не удалять ничего", encoding="utf-8")
    result = box.execute("read_job", json.dumps(
        {"job_id": "20260110-090000", "with_memory": True}))
    assert "не удалять ничего" in result, f"memory.md не прочитан: {result}"
    print("5. read_job с with_memory=true читает память задачи — ок")

    # 6. левый id + попытка выйти за папку
    result = box.execute("read_job", json.dumps({"job_id": "../../etc/passwd"}))
    assert "не найдена" in result, f"левый id не отклонён: {result}"
    result = box.execute("read_job", json.dumps({"job_id": "нет-такой"}))
    assert "не найдена" in result
    print("6. read_job с неверным id и с путём наружу — безопасный отказ — ок")

    print("=== смок истории задач OK ===")


if __name__ == "__main__":
    main()
