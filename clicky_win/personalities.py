"""Личности Clicky — аналог «Home / a new Clicky» из оригинала.

В оригинале у каждого Clicky есть имя, характер и наряд: «персоналии»
(home.*: apricot, auburn, knightArmor, monkRobe…). Выбор идёт карточками
на домашнем экране («Ein neues Clicky»), у личности — цвет тела, который
виден в персонаже-сфере и в акцентах рисунка.

Здесь тот же набор личностей, локально: имя + цвет тела + характер
(добавляется в системный промпт, чтобы тон ответов менялся). Цвет влияет
на отрисовку сферы персонажа и на акцент нотча.
"""

from __future__ import annotations

from dataclasses import dataclass

# --- набор оригинала (Assets/Localization, зона home) ------------------------
# Имена-цвета из «a new Clicky», наряды — из карточек персонажа.
# Тон — «характер», он же стиль речи в системном промпте.

PERSONALITIES: dict[str, dict] = {
    # -- цвета из карточек оригинала (home.*) --
    "apricot":      {"label": "Абрикос",      "color": "#FFB59A", "mood": "тёплый и мягкий"},
    "auburn":       {"label": "Каштан",       "color": "#A0522D", "mood": "спокойный и основательный"},
    "blush":        {"label": "Румянец",      "color": "#F59AB5", "mood": "застенчивый и милый"},
    "butter":       {"label": "Масляный",     "color": "#FFD84D", "mood": "солнечный и бодрый"},
    "chestnut":     {"label": "Шоколад",      "color": "#7B4A2D", "mood": "уютный и неторопливый"},
    "coral":        {"label": "Коралл",       "color": "#F2706B", "mood": "живой и энергичный"},
    "golden":       {"label": "Золотой",      "color": "#E0B84D", "mood": "торжественный"},
    "jade":         {"label": "Нефрит",        "color": "#3E9E5C", "mood": "мудрый и вдумчивый"},
    "lavender":     {"label": "Лаванда",      "color": "#A897F5", "mood": "мечтательный"},
    "lilac":        {"label": "Сирень",       "color": "#9E92C0", "mood": "нежный"},
    "ocean":        {"label": "Океан",        "color": "#1F5FCC", "mood": "безмятежный"},
    "peach":        {"label": "Персик",       "color": "#FFB59A", "mood": "дружелюбный"},
    "periwinkle":   {"label": "Барвинок",     "color": "#5AA8F5", "mood": "любознательный"},
    "rose":         {"label": "Роза",         "color": "#E87EA1", "mood": "нежный и заботливый"},
    "sage":         {"label": "Шалфей",       "color": "#7ED6A0", "mood": "мягкий и рассудительный"},
    "seafoam":      {"label": "Морская пена", "color": "#94BCA2", "mood": "лёгкий"},
    "silver":       {"label": "Серебро",      "color": "#B8BCC4", "mood": "ясный и точный"},
    "sky":          {"label": "Небо",         "color": "#5AA8F5", "mood": "весёлый"},
    "violet":       {"label": "Фиалка",       "color": "#6E5BD8", "mood": "тихий и глубокий"},
    "warmTan":      {"label": "Тёплый песок", "color": "#D9A877", "mood": "домашний"},
    # -- наряды из карточек персонажа (home.*) --
    "battleArmor":  {"label": "Боевая броня",  "color": "#8B8E93", "mood": "решительный боец"},
    "knightArmor":  {"label": "Доспех рыцаря", "color": "#C0C4CC", "mood": "отважный рыцарь"},
    "monkRobe":     {"label": "Мантия монаха", "color": "#A0673D", "mood": "безмятежный монах"},
    "travelCoat":   {"label": "Плащ путника", "color": "#C9692E", "mood": "любопытный путешественник"},
    "flightSuit":   {"label": "Лётный костюм", "color": "#2F5689", "mood": "собранный пилот"},
    "spaceSuit":    {"label": "Скафандр",     "color": "#E8E6E1", "mood": "отважный космонавт"},
    "courierDress": {"label": "Костюм курьера", "color": "#D6A83C", "mood": "проворный курьер"},
    "gardenApron":  {"label": "Фартук садовника", "color": "#53794A", "mood": "терпеливый садовник"},
    "lanternRobe":  {"label": "Халат с фонарём", "color": "#E0C477", "mood": "светлый проводник"},
    "forestPoncho": {"label": "Пончо лесника", "color": "#53794A", "mood": "тихий следопыт"},
    "trainingSuit": {"label": "Тренировочный костюм", "color": "#94BCA2", "mood": "бодрый ученик"},
    "web":          {"label": "Паутинка",     "color": "#C7848F", "mood": "изобретательный ткач"},
    # -- характеры из описаний оригинала (app.*) --
    "bouncy":       {"label": "Резвый",       "color": "#FF9A3C", "mood": "резвый и быстрый — хорошо, когда надо, чтобы дело шло"},
    "evenKeeled":   {"label": "Невозмутимый", "color": "#7ED6A0", "mood": "невозмутимый и собранный — ничто не выбьет из колеи"},
    "cleanEdges":   {"label": "Чёткий",       "color": "#B8BCC4", "mood": "ясный, быстрый, без лишнего"},
    "fullOfFeeling": {"label": "Чувствующий", "color": "#F59AB5", "mood": "полный чувства — живёт каждой историей"},
    "cheerful":     {"label": "Радостный",    "color": "#FFD84D", "mood": "радостный и добрый"},
}

DEFAULT = "periwinkle"


@dataclass
class Personality:
    key: str
    label: str
    color: str
    mood: str


def get(key: str | None) -> Personality:
    """Личность по ключу; неизвестный/пустой → дефолт (барвинок)."""
    raw = (key or "").strip()
    data = PERSONALITIES.get(raw)
    if data is None:
        raw = DEFAULT
        data = PERSONALITIES[DEFAULT]
    return Personality(key=raw, label=data["label"],
                       color=data["color"], mood=data["mood"])


def prompt_block(personality: Personality) -> str:
    """Добавка в системный промпт: имя и характер меняют тон ответов."""
    return (f"\n\nТвоя личность: «{personality.label}». "
            f"Характер: {personality.mood}. "
            "Отвечай в этом тоне — но по делу, без театра.")


def names() -> list[str]:
    """Все ключи личностей (для меню трея)."""
    return sorted(PERSONALITIES)
