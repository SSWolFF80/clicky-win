"""Звуки рисования и «ушастые» сигналы Clicky — из оригинального набора HeyClicky.

В оригинале каждый рисунок звучит: лист бумаги ложится на стол, стикер
прижимается, ручка прочерчивает линию, ластик стирает, страница очищается
(`Assets/Sounds`, 69 файлов). Плюс отдельные «earcons» — короткие голоса самого
персонажа (спросил, удивился, агент запустился/готов/зовёт).

Здесь этот набор воспроизводится через `QSoundEffect` (микширует сам, поэтому
звук не обрывает предыдущий), с откатом на `winsound`, если Qt-мультимедиа нет.
Всё локально: никакой сети, файлы лежат в `assets/`.
"""

from __future__ import annotations

import random
from pathlib import Path

# --- какой звук соответствует какому действию ---------------------------------
# Ключ — роль фигуры или событие, значение — имя файла без номера варианта.
ACTION_SOUNDS: dict[str, str] = {
    "paper": "paper-place",
    "receipt": "paper-place",
    "clipping": "paper-place",
    "sticky": "sticky-press",
    "write": "handwriting-bed",
    "arrow": "pen-flick",
    "connect": "pen-flick",
    "trace": "pen-flick",
    "line": "pen-flick",
    "underline": "highlighter",
    "strike": "highlighter",
    "frame": "highlighter",
    "ring": "gel-pop",
    "point": "target-ping",
    "num": "badge-pop",
    "check": "stamp",
    "cross": "nope",
    "tag": "sticky-press",
    "chart": "build-3d",
    "legend": "tape",
    "timeline": "slide",
    "sources": "copy-tick",
    "stage": "whoosh",
    "heading": "ding",
}

CLEAR_SOUND = "page-clear"
ERASE_SOUND = "eraser-bed"
DONE_SOUND = "tada"
SPARKLE_SOUND = "sparkle"

EARCONS: dict[str, str] = {
    "question": "clicky-question",
    "surprised": "clicky-surprised",
    "agent_launch": "agent-launch",
    "agent_done": "agent-done",
    "agent_needs_you": "agent-needs-you",
    "text_open": "clicky-text-open",
    "text_close": "clicky-text-close",
    "skill_up": "skill-up",
    "skill_down": "skill-down",
    "hatching": "hatching",
}


class SoundBoard:
    """Проигрывает короткие WAV из `assets/`. Тихо живёт, если звука нет."""

    def __init__(self, assets_dir: Path, *, enabled: bool = True,
                 volume: float = 0.5) -> None:
        self.assets_dir = Path(assets_dir)
        self.enabled = bool(enabled)
        self.volume = max(0.0, min(1.0, float(volume)))
        self._sounds: dict[str, list] = {}
        self._effects: list = []
        self._backend = "none"
        self._reason = ""
        self._pool_index = 0
        self._last_played: dict[str, float] = {}
        self.played: list[str] = []          # журнал (для тестов и лога)
        self._init_backend()

    # ------------------------------------------------------------- внутреннее

    def _init_backend(self) -> None:
        if not self.enabled:
            return
        # QSoundEffect и QMediaDevices требуют созданного QApplication: без него
        # Qt падает. В selftest приложения ещё нет — просто не поднимаем звук.
        try:
            from PySide6.QtCore import QCoreApplication

            if QCoreApplication.instance() is None:
                self._backend = "none"
                self._reason = "нет QApplication (звук поднимется в окне Clicky)"
                return
        except Exception:
            pass
        # Если в системе нет устройства вывода (сервер, RDP без звука, «нет
        # аудиоустройств»), QSoundEffect будет ругаться на каждый звук. Проверяем
        # сразу и тихо выключаемся: рисунок просто пойдёт без звука.
        has_output = True
        try:
            from PySide6.QtMultimedia import QMediaDevices

            has_output = bool(QMediaDevices.audioOutputs())
        except Exception:
            has_output = True
        if not has_output:
            self.enabled = False
            self._backend = "none"
            self._reason = "нет устройства вывода звука"
            print("[clicky] звук: в системе нет устройства вывода — рисование без звука")
            return
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            for folder in ("sounds", "earcons"):
                for path in sorted((self.assets_dir / folder).glob("*.wav")):
                    effect = QSoundEffect()
                    effect.setSource(QUrl.fromLocalFile(str(path)))
                    effect.setVolume(self.volume)
                    self._sounds[path.stem] = [effect]
            if self._sounds:
                self._backend = "qtsound"
        except Exception as error:      # нет QtMultimedia — попробуем winsound
            print(f"[clicky] звук через Qt недоступен: {error}")

        if self._backend == "none":
            try:
                import winsound  # noqa: F401
                for folder in ("sounds", "earcons"):
                    for path in sorted((self.assets_dir / folder).glob("*.wav")):
                        self._sounds.setdefault(path.stem, []).append(path)
                if self._sounds:
                    self._backend = "winsound"
            except Exception as error:
                print(f"[clicky] звук недоступен: {error}")

    def _variants(self, base: str) -> list:
        """Все варианты звука: paper-place -> paper-place-1, -2, -3."""
        exact = self._sounds.get(base)
        if exact:
            return exact
        found: list = []
        for index in range(1, 6):
            item = self._sounds.get(f"{base}-{index}")
            if item:
                found.extend(item)
        return found

    # ------------------------------------------------------------- проигрывание

    def play(self, base: str, *, gain: float = 1.0) -> bool:
        """Проиграть звук по имени (вариант выбирается случайно, как в оригинале)."""
        if not self.enabled or not base:
            return False
        variants = self._variants(base)
        if not variants:
            return False
        item = random.choice(variants)
        try:
            if self._backend == "qtsound":
                target = item
                if isinstance(item, list):
                    # занят — берём следующий свободный, чтобы не обрывать звук
                    free = [e for e in item if not e.isPlaying()]
                    target = (free or item)[0]
                target.setVolume(self.volume * max(0.05, min(1.0, gain)))
                target.play()
            else:
                import winsound
                winsound.PlaySound(str(item), winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.played.append(base)
            if len(self.played) > 200:
                self.played = self.played[-100:]
            return True
        except Exception as error:
            print(f"[clicky] не смог проиграть {base}: {error}")
            return False

    def play_for_role(self, role: str) -> bool:
        """Звук для появления фигуры с такой ролью."""
        base = ACTION_SOUNDS.get(role or "")
        return self.play(base) if base else False

    def earcon(self, kind: str) -> bool:
        base = EARCONS.get(kind)
        return self.play(base) if base else False

    def clear_page(self) -> bool:
        return self.play(CLEAR_SOUND)

    def erase(self) -> bool:
        return self.play(ERASE_SOUND)

    def done(self) -> bool:
        return self.play(DONE_SOUND)

    # ---------------------------------------------------------------- свойства

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def sound_count(self) -> int:
        return len(self._sounds)

    @property
    def available(self) -> bool:
        """True, если звук действительно может играть (есть бэкенд и устройство)."""
        return self._backend != "none" and self.enabled

    @property
    def reason(self) -> str:
        """Почему звук недоступен (пусто, если доступен)."""
        return self._reason

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def set_volume(self, volume: float) -> None:
        self.volume = max(0.0, min(1.0, float(volume)))
        for group in self._sounds.values():
            for item in group:
                if hasattr(item, "setVolume"):
                    item.setVolume(self.volume)
