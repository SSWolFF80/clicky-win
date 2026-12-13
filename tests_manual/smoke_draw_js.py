"""Смоук JS-рисовалки: программы как в оригинале исполняются в QJSEngine.

Проверяет:
1. Простая программа: say + line + label → марки с параметрами.
2. Ракета из частей figure(): cyl + cone + label + mat: 'steel'.
3. Ошибка программы не роняет движок, марки до ошибки сохраняются.
4. Пустая программа / мусор — вежливая пустота, не краш.
5. extract_program: JS-блок из ответа + strip_program для озвучки.

  python tests_manual\\smoke_draw_js.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.draw_js import (JsDrawingEngine, extract_program,
                                 run_drawing_program, strip_program)


def main():
    # 1. простая программа
    marks, says, error = run_drawing_program("""
        say('смотри');
        label(100, 100, 'вот это');
        line([[100, 120], [400, 120]], {tone: 'blue'});
        frame(90, 90, 330, 60, 'область');
    """)
    assert error is None, f"ошибка: {error}"
    assert len(marks) == 4, f"марок не 4: {len(marks)}"
    assert says == ["смотри"], f"say не тот: {says}"
    assert marks[0]["do"] == "say"
    assert marks[1]["do"] == "label" and marks[1]["text"] == "вот это"
    assert marks[2]["do"] == "line" and marks[2]["pts"] == [[100, 120], [400, 120]]
    assert marks[3]["do"] == "frame"
    print("1. простая программа: say + label + line + frame → марки — ок")

    # 2. ракета из частей figure() — как модель пишет в оригинале
    marks, says, error = run_drawing_program("""
        const f = figure(420, 140, 480, 560);
        f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });
        f.cone({ r: 34, h: 70, at: [0, 170, 0], mat: 'paint:red' });
        f.label([0, 260, 0], 'сопло');
        say('вот корпус и нос');
    """)
    assert error is None, f"ошибка: {error}"
    stage = [m for m in marks if m["do"] == "stage3d"]
    parts = [m for m in marks if m["do"] == "part3d"]
    labels = [m for m in marks if m["do"] == "label3d"]
    assert len(stage) == 1 and stage[0]["at"] == [420, 140], f"сцена не та: {stage}"
    kinds = [p["kind"] for p in parts]
    assert kinds == ["cyl", "cone"], f"части не те: {kinds}"
    assert parts[0]["params"]["mat"] == "steel"
    assert parts[1]["params"]["at"] == [0, 170, 0]
    assert len(labels) == 1 and labels[0]["text"] == "сопло"
    assert says == ["вот корпус и нос"]
    print("2. ракета figure(): сцена + cyl(steel) + cone(red) + label3d — ок")

    # 3. ошибка программы — марки до ошибки живы
    marks, says, error = run_drawing_program("""
        label(50, 50, 'до ошибки');
        nopeUndefined();
        label(50, 90, 'после ошибки');
    """)
    assert error is not None, "ошибка не поймана"
    dos = [m["do"] for m in marks]
    assert dos == ["label"], f"марки не те: {dos}"
    print(f"3. ошибка программы поймана ({error[:40]}…), марки до неё живы — ок")

    # 4. пустая программа и мусор
    marks, says, error = run_drawing_program("")
    assert marks == [] and error is None
    marks, says, error = run_drawing_program("это не javascript ((")
    assert error is not None and marks == []
    print("4. пустая программа и мусор — без краша — ок")

    # 5. extract/strip
    answer = ("так, вот ракета.\n```js\nconst f = figure(420, 140, 480, 560);\n"
              "f.cyl({ r: 34, h: 180, mat: 'steel' });\n```\nконец.")
    program = extract_program(answer)
    assert program and "figure(420" in program, f"программа не вытащена: {program!r}"
    spoken = strip_program(answer)
    assert "```" not in spoken and "figure" not in spoken, f"текст не почищен: {spoken!r}"
    print("5. extract_program/strip_program: блок вытащен, текст чист — ок")

    # 6. много разных функций — все поддержаны
    marks, says, error = run_drawing_program("""
        paper(100, 100, 400, 300, {title: 'схема', board: 'grid'});
        sticky(150, 150, 'заметка', 'mint');
        receipt(150, 400, 'список', ['один', 'два']);
        clipping(150, 500, 300, 'факт', 'текст', 'источник');
        legend(600, 120, [['blue', 'первый'], ['leaf', 'второй']]);
        bars(600, 150, 300, 150, [[10, 20, 30]], {labels: ['а', 'б', 'в']});
        graph(600, 330, 300, 150, [[1, 5, 3, 7]]);
        timeline(600, 500, 300, [['2020', 'старт'], ['2024', 'финиш']]);
        photo(150, 700, 200, 150, 'Moscow', 'Москва');
        connect([100, 200], [300, 300], {label: 'связь'});
        num(400, 200, 1);
        check(400, 240);
        cheer(400, 300, '(^_^)v');
        trace([[450, 100], [500, 150], [450, 200]], {label: 'контур'});
    """)
    assert error is None, f"ошибка: {error}"
    dos = sorted({m["do"] for m in marks})
    expected = {"paper", "sticky", "receipt", "clipping", "legend", "bars",
                 "graph", "timeline", "photo", "connect", "num", "check",
                 "cheer", "trace"}
    missing = expected - set(dos)
    assert not missing, f"нет марок: {missing}"
    print(f"6. все {len(expected)} функций API дают свои марки — ок")

    print("=== смок JS-рисовалки OK ===")


if __name__ == "__main__":
    main()
