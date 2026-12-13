"""Смок парсера тегов на РЕАЛЬНЫХ ответах модели qwen2.5vl:7b с 10.10.90.102.

Строки ниже — дословные ответы модели, снятые диагностикой
(tests_manual/diag_model_tags.py). Именно на них раньше получалось 0 фигур и
терялась точка, если теги стояли не в самом конце.

  python tests_manual/smoke_tag_parsing.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.pointing import (parse_point_tag, parse_response,
                                 parse_sketch_tags, _label_keywords)

# 1) Реальный ответ: метка с пробелами и кавычками.
REAL_POINT = (
    'Чтобы сохранить файл в блокноте, нужно нажать кнопку "Сохранить" или '
    '"Сохранить как" в верхней части окна. [POINT:1020,231:кнопка "Сохранить"]'
)

# 2) Реальный ответ: схемы, ОБРЕЗАННЫЙ по лимиту токенов (последний тег без "]").
REAL_SKETCHES_TRUNCATED = (
    "На схеме видно, что папка `clicky-win` лежит в `rus_sing`. "
    "[SKETCH:box 900,200 100,50] [SKETCH:box 1000,200 100,50] "
    "[SKETCH:arrow 930,240 1000,240] [SKETCH:text 950,250|папка с инструкциями] "
    "[SKETCH:line 900,300 1000,300] [SKETCH:line"
)

# 3) POINT стоит ПЕРЕД схемами (так требует промпт: POINT, потом схемы).
POINT_THEN_SKETCHES = (
    "вот как это связано. [POINT:640,360:проводник] "
    "[SKETCH:box 100,100 200,80] [SKETCH:arrow 300,140 500,140]"
)

# 4) POINT с номером экрана и меткой в несколько слов.
POINT_SCREEN2 = "это на втором мониторе. [POINT:400,300:окно терминала:screen2]"

# 5) Явный отказ от указания.
POINT_NONE = "html это язык разметки. [POINT:none]"


def main() -> int:
    fails: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # 1) точка с меткой в кавычках и пробелами
    parsed = parse_response(REAL_POINT)
    check("1) точка найдена", parsed.point.pixel_x == 1020 and parsed.point.pixel_y == 231)
    check("1) метка с пробелами и кавычками сохранена",
          parsed.point.label == 'кнопка "Сохранить"')
    check("1) тег вырезан из текста", "[POINT" not in parsed.spoken_text)

    # 2) обрезанный блок схем: должны выжить все ЗАКРЫТЫЕ теги
    parsed2 = parse_response(REAL_SKETCHES_TRUNCATED)
    kinds = [s["kind"] for s in parsed2.shapes]
    check("2) обрезанный блок схем дал фигуры", len(parsed2.shapes) >= 4)
    check("2) среди фигур есть box/arrow/text",
          {"box", "arrow", "text"} <= set(kinds))
    check("2) недописанный хвост [SKETCH:line убран из текста",
          "[SKETCH" not in parsed2.spoken_text)
    check("2) подпись фигуры разобрана",
          any(s.get("text") == "папка с инструкциями" for s in parsed2.shapes))

    # 3) POINT перед схемами — раньше терялся
    parsed3 = parse_response(POINT_THEN_SKETCHES)
    check("3) точка найдена, хотя схемы идут после неё",
          parsed3.point.pixel_x == 640 and parsed3.point.pixel_y == 360)
    check("3) метка точки верна", parsed3.point.label == "проводник")
    check("3) схемы тоже собраны", len(parsed3.shapes) == 2)
    check("3) текст чистый", "[" not in parsed3.spoken_text)

    # 4) номер экрана
    parsed4 = parse_response(POINT_SCREEN2)
    check("4) экран=2 разобран", parsed4.point.screen_number == 2)
    check("4) метка из нескольких слов", parsed4.point.label == "окно терминала")

    # 5) [POINT:none] — точки нет, текст без тега
    parsed5 = parse_response(POINT_NONE)
    check("5) [POINT:none] не даёт координат", parsed5.point.pixel_x is None)
    check("5) [POINT:none] вырезан из текста", "POINT" not in parsed5.spoken_text)
    check("5) had_point_tag = True (модель осознанно отказалась)", parsed5.had_point_tag)

    # 6) обратная совместимость со старыми функциями
    legacy_point = parse_point_tag(REAL_POINT)
    check("6) parse_point_tag совместим", legacy_point.pixel_x == 1020)
    legacy_text, legacy_shapes = parse_sketch_tags(POINT_THEN_SKETCHES)
    check("6) parse_sketch_tags совместим", len(legacy_shapes) == 2)

    # 7) ключевые слова метки: служебные слова отбрасываются
    words = _label_keywords("последняя кнопка слева в верхнем ряду")
    check("7) служебные слова отброшены", "кнопка" not in words and "слева" not in words)
    check("7) смысловые слова остались", "последняя" in words or "ряду" in words)

    print("SMOKE TAG PARSING:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
