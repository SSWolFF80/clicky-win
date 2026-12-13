"""Смок личностей Clicky (карточки «a new Clicky» из оригинала).

Проверяет:
1. Набор: 36 личностей, у каждой имя/цвет/характер.
2. get(): по ключу, дефолт на пустом/неизвестном.
3. prompt_block(): характер попадает в системный промпт.
4. Смена личности: config.personality.key + сохранение в config.toml
   (через ClickyApp.set_personality без GUI — файловый уровень).

  python tests_manual\\smoke_personalities.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.personalities import (DEFAULT, PERSONALITIES, get, names,
                                       prompt_block)


def main():
    # 1. набор
    assert len(PERSONALITIES) >= 36, f"личностей меньше 36: {len(PERSONALITIES)}"
    for key, data in PERSONALITIES.items():
        assert data["label"], f"у {key} нет имени"
        assert data["color"].startswith("#") and len(data["color"]) == 7, \
            f"у {key} цвет не hex: {data['color']}"
        assert data["mood"], f"у {key} нет характера"
    print(f"1. набор: {len(PERSONALITIES)} личностей, у всех имя+hex-цвет+характер — ок")

    # 2. get
    persona = get("knightArmor")
    assert persona.label == "Доспех рыцаря"
    assert persona.color == "#C0C4CC"
    default = get(None)
    assert default.key == DEFAULT
    unknown = get("нет-такой")
    assert unknown.key == DEFAULT, "неизвестный ключ не упал в дефолт"
    print(f"2. get: по ключу + дефолт «{get(None).label}» на пустом/неизвестном — ок")

    # 3. prompt_block
    block = prompt_block(get("bouncy"))
    assert "Резвый" in block and "резвый" in block.lower(), f"характер не в блоке: {block}"
    block2 = prompt_block(get("cleanEdges"))
    assert "Чёткий" in block2
    print("3. prompt_block: имя и характер попадают в системный промпт — ок")

    # 4. смена личности (файловый уровень, без GUI)
    from clicky_win.app import ClickyApp

    app = ClickyApp.__new__(ClickyApp)
    from clicky_win.config import load_config
    import clicky_win.app as app_module

    # подменяем app_dir на временную папку (в том модуле, где он используется)
    tmp = Path(tempfile.mkdtemp(prefix="clicky_persona_"))
    (tmp / "config.toml").write_text(
        '[personality]\nkey = "butter"\n\n[llm]\nmodel = "x"\n', encoding="utf-8")
    original_app_dir = app_module.app_dir
    app_module.app_dir = lambda: tmp
    try:
        config = load_config(tmp / "config.toml")
        app.config = config
        app.set_personality("jade")
        text = (tmp / "config.toml").read_text(encoding="utf-8")
        assert 'key = "jade"' in text, f"личность не сохранилась: {text}"
        assert '[llm]' in text, "секция llm пропала при сохранении"
        assert config.personality.key == "jade"
        # блок промпта берёт новую личность
        assert "Нефрит" in app.personality_block()
    finally:
        app_module.app_dir = original_app_dir
    print("4. смена личности: config.toml переписан точечно, промпт взял новую — ок")

    # 5. имена для меню — отсортированы, без пустых
    all_names = names()
    assert len(all_names) == len(PERSONALITIES)
    assert all_names == sorted(all_names)
    print(f"5. names(): {len(all_names)} отсортированных ключей для меню трея — ок")

    print("=== смок личностей OK ===")


if __name__ == "__main__":
    main()
