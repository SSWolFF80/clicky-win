"""Чтение config.toml со значениями по умолчанию."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # Python 3.10 и старше
    import tomli as tomllib


@dataclass
class LlmConfig:
    # vLLM на 10.10.90.101:8000 отдаёт Qwen3.8 (27B, vision) — быстрее и точнее
    # локального qwen2.5vl:7b, особенно в схемах [SKETCH:...].
    base_url: str = "http://10.10.90.101:8000/v1"
    model: str = "Qwen3.8"
    api_key: str = ""
    temperature: float = 0.6
    max_tokens: int = 1400


@dataclass
class VisionConfig:
    enabled: bool = True
    max_image_width: int = 1568
    jpeg_quality: int = 75


@dataclass
class SpeechConfig:
    stt_provider: str = "whisper"      # whisper | gateway (шлюз «Зиночки»)
    whisper_model: str = "small"
    whisper_device: str = "auto"
    language: str = "ru"
    hf_home: str = ".cache/huggingface"
    cuda_dll_dirs: list = field(default_factory=list)
    tts_provider: str = "sapi"         # sapi | gateway
    tts_voice: str = ""
    tts_rate: int = 195
    gateway_url: str = ""              # http://10.10.90.102:8000 (/v1 добавим сами)
    gateway_token: str = ""            # MODEL_API_KEY шлюза personal-ai-assistant
    # Перебивание голоса (barge-in): Clicky замолкает, когда вы начинаете говорить.
    barge_in: bool = True              # вкл/выкл; так же есть чекбокс в трее
    barge_in_lead_in_ms: int = 350     # первые мс своей речи микрофоном не слушаем (эхо/хвост)
    barge_in_level: float = 0.035      # RMS-порог «кто-то говорит» (выше фонового шума)
    barge_in_on_ms: int = 220          # как долго держится выше порога = это человек
    barge_in_quiet_level: float = 0.02 # тиже — считаем тишиной (нужна пауза перед речью)
    barge_in_quiet_ms: int = 180       # пауза тишины перед всплеском (защита от голоса из колонок)
    barge_in_strong_level: float = 0.09 # громкий голос прямо поверх речи — перебивает сразу


@dataclass
class UiConfig:
    mode: str = "bubble"  # bubble (v1) | notch (v2: «чёлка» сверху экрана)
    hotkey_mode: str = "push_to_talk"
    hotkey: str = "ctrl+alt"
    oneshot_hotkey: str = "ctrl+alt+space"
    show_clicky: bool = True
    # Показывать текст ответа в нотче/бабле. False — только голос (текст
    # мелькает лишь при ошибках, когда голос недоступен).
    show_text: bool = False
    bubble_font_px: int = 15
    bubble_hide_seconds: int = 25
    animate_pointing: bool = True
    # B9: рисовать схемы постепенно (штрих растёт в такт рассказу). False —
    # фигуры появляются сразу целиком, как раньше.
    draw_animations: bool = True
    # Звуки рисования из набора оригинала: лист ложится, стикер прижимается,
    # ручка чертит. Всё локально (assets/sounds, assets/earcons).
    draw_sounds: bool = True
    draw_volume: float = 0.45
    # «Ушастые» сигналы персонажа: спросил, удивился, агент готов/зовёт.
    earcons: bool = True
    # Рисунок можно сохранить как видео (MP4 через ffmpeg, если он есть).
    save_drawings: bool = True


@dataclass
class AgentConfig:
    """M2: локальный агент-задачи («пойди и сделай»), как jobs в оригинале."""
    enabled: bool = True
    model: str = ""                # модель агента; пусто = общая [llm].model
    workdir: str = "jobs"          # папка задач относительно программы
    skills_dir: str = "skills"     # SKILL.md-скиллы относительно программы
    max_steps: int = 40            # максимум шагов модели за одну задачу
    shell_timeout_seconds: int = 120
    max_chars_in_context: int = 24000  # примерно сколько текста держим в истории


@dataclass
class HistoryConfig:
    max_messages: int = 24


@dataclass
class MorningConfig:
    """M3: «утренние предложения» — 3 задачи с утра карточками (Do/Adjust/Nah)."""
    enabled: bool = True
    time: str = "08:30"
    days: str = "weekdays"       # daily | weekdays | weekend
    prompt: str = ("Утро. Придумай 3 конкретные небольшие задачи, которые напарник Clicky "
                   "может выполнить сам на этом компьютере прямо сейчас: порядок в файлах, "
                   "сводка по папкам, поиск залежей в загрузках. Только то, что реально "
                   "сделается shell-командами и чтением файлов. Формат: нумерованные строки "
                   " вида '1) ...', без пояснений и заголовков.")


@dataclass
class DictationConfig:
    """Диктовка в любое поле (как в оригинале): двойной тап Ctrl → речь →
    текст печатается в сфокусированное поле. Форматирование — локальной LLM."""
    enabled: bool = True
    # Клавиша двойного тапа: ctrl | shift | alt
    key: str = "ctrl"
    # Приводить транскрипт в порядок (пунктуация, регистр) локальной LLM.
    # False — печатать сырой транскрипт.
    tidy: bool = True
    # Диктовку печатает в поле; поле не нашли — кладёт в буфер обмена.
    paste_via_clipboard: bool = True


@dataclass
class AlwaysOnConfig:
    """Always-on слушание (как в оригинале): тройной тап Ctrl → Clicky
    слышит постоянно, каждая фраза = вопрос. Требует наушники."""
    enabled: bool = True
    key: str = "ctrl"             # ctrl | shift | alt


@dataclass
class PersonalityConfig:
    """Личность Clicky (как карточки «a new Clicky» в оригинале): имя,
    цвет тела и характер. Меняется в меню трея."""
    key: str = "periwinkle"


@dataclass
class AppConfig:
    llm: LlmConfig = field(default_factory=LlmConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    speech: SpeechConfig = field(default_factory=SpeechConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    history: HistoryConfig = field(default_factory=HistoryConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    morning: MorningConfig = field(default_factory=MorningConfig)
    dictation: DictationConfig = field(default_factory=DictationConfig)
    always_on: AlwaysOnConfig = field(default_factory=AlwaysOnConfig)
    personality: PersonalityConfig = field(default_factory=PersonalityConfig)
    mcp: list = field(default_factory=list)  # [[mcp]] из TOML
    routines: list = field(default_factory=list)  # [[routines]] из TOML

    @property
    def chat_completions_url(self) -> str:
        return self.llm.base_url.rstrip("/") + "/chat/completions"

    @property
    def models_url(self) -> str:
        return self.llm.base_url.rstrip("/") + "/models"


def _apply_section(target, values: dict) -> None:
    """Скопировать известные поля из TOML-секции в dataclass, игнорируя мусор."""
    for key, value in values.items():
        if hasattr(target, key):
            setattr(target, key, value)


def load_config(config_path: Path) -> AppConfig:
    """Загрузить config.toml; отсутствующие поля берут дефолты."""
    config = AppConfig()
    if not config_path.exists():
        return config
    with open(config_path, "rb") as toml_file:
        raw_config = tomllib.load(toml_file)
    _apply_section(config.llm, raw_config.get("llm", {}))
    _apply_section(config.vision, raw_config.get("vision", {}))
    _apply_section(config.speech, raw_config.get("speech", {}))
    _apply_section(config.ui, raw_config.get("ui", {}))
    _apply_section(config.history, raw_config.get("history", {}))
    _apply_section(config.agent, raw_config.get("agent", {}))
    _apply_section(config.morning, raw_config.get("morning", {}))
    _apply_section(config.dictation, raw_config.get("dictation", {}))
    _apply_section(config.always_on, raw_config.get("always_on", {}))
    _apply_section(config.personality, raw_config.get("personality", {}))
    routines_raw = raw_config.get("routines", [])
    config.routines = routines_raw if isinstance(routines_raw, list) else []
    mcp_raw = raw_config.get("mcp", [])
    config.mcp = mcp_raw if isinstance(mcp_raw, list) else []
    return config
