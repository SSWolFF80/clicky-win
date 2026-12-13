"""Иконка в системном трее (аналог MenuBarPanelManager.swift для Windows)."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QRadialGradient
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .app_paths import app_dir
from .agent.skills import Skill, load_skills


def build_buddy_icon(size: int = 64) -> QIcon:
    """Синий «напарник» с глазками — рисуем программно, без ассетов."""
    pixmap = _make_pixmap(size)
    return QIcon(pixmap)


def _make_pixmap(size: int):
    from PySide6.QtGui import QPixmap
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    center = size / 2
    radius = size * 0.42

    gradient = QRadialGradient(center - size * 0.12, center - size * 0.15, size * 0.7)
    gradient.setColorAt(0.0, QColor(120, 175, 255))
    gradient.setColorAt(1.0, QColor(38, 94, 210))
    body = QPainterPath()
    body.addEllipse(QRectF(center - radius, center - radius, radius * 2, radius * 2))
    painter.fillPath(body, gradient)

    painter.setBrush(QColor(255, 255, 255, 235))
    painter.setPen(QColor(0, 0, 0, 0))
    eye_radius = size * 0.045
    for eye_x in (center - size * 0.11, center + size * 0.11):
        painter.drawEllipse(QRectF(eye_x - eye_radius, center - eye_radius * 2.2,
                                   eye_radius * 2, eye_radius * 2))
    painter.end()
    return pixmap


class ClickyTray(QSystemTrayIcon):
    """Меню трея: спросить про экран, показывать/скрыть, конфиг, выход."""

    def __init__(self, config, config_path):
        super().__init__(build_buddy_icon())
        self.app_config = config
        self.config_path = str(config_path)

        menu = QMenu()

        hotkey_hint = (f"держи {config.ui.hotkey}, говори" if config.ui.hotkey_mode == "push_to_talk"
                       else config.ui.oneshot_hotkey)
        ask_action = QAction(f"Спросить Clicky про экран  ({hotkey_hint})", menu)
        ask_action.triggered.connect(self.ask_requested_emit)
        menu.addAction(ask_action)

        if getattr(config.agent, "enabled", False):
            job_action = QAction("Задать задачу…  (фоновый агент)", menu)
            job_action.triggered.connect(self.job_requested_emit)
            menu.addAction(job_action)

        self.show_action = QAction("Показывать Clicky", menu)
        self.show_action.setCheckable(True)
        self.show_action.setChecked(config.ui.show_clicky)

        self.barge_action = QAction("Перебивать голосом", menu)
        self.barge_action.setCheckable(True)
        self.barge_action.setChecked(getattr(config.speech, "barge_in", True))
        self.barge_action.setToolTip("Clicky замолкает, как только вы начинаете говорить")

        # Личность (как «a new Clicky» в оригинале): имя + характер + цвет
        self.personality_menu = QMenu("🎭 Личность", menu)
        self._personality_group = None
        self._on_personality = None

        menu.addSeparator()
        menu.addAction(self.show_action)
        menu.addAction(self.barge_action)
        menu.addMenu(self.personality_menu)

        settings_action = QAction("Открыть config.toml", menu)
        settings_action.triggered.connect(self.open_config)

        # Рисунок: те же действия, что в оригинале (убрать, повторить, сохранить)
        self.drawing_menu = QMenu("✏️ Рисунок", menu)
        self.dismiss_action = QAction("Убрать рисунок с экрана  (esc)", self.drawing_menu)
        self.dismiss_action.triggered.connect(self.dismiss_drawing_emit)
        self.replay_action = QAction("Показать ещё раз", self.drawing_menu)
        self.replay_action.triggered.connect(self.replay_drawing_emit)
        self.save_video_action = QAction("Сохранить рисунок как видео…", self.drawing_menu)
        self.save_video_action.triggered.connect(self.save_drawing_video_emit)
        self.drawing_menu.addAction(self.dismiss_action)
        self.drawing_menu.addAction(self.replay_action)
        self.drawing_menu.addAction(self.save_video_action)
        for action in (self.dismiss_action, self.replay_action,
                       self.save_video_action):
            action.setEnabled(False)     # включатся, когда появится рисунок

        menu.addSeparator()  # разделитель перед скиллами
        menu.addMenu(self.drawing_menu)
        self.skills_menu = QMenu("🧩 Скиллы", menu)
        self._skills_action = menu.insertMenu(settings_action, self.skills_menu)
        self._skills: list[Skill] = []
        self._rebuild_skills_menu()

        menu.addAction(settings_action)

        quit_action = QAction("Выход", menu)
        quit_action.triggered.connect(self.quit_requested_emit)
        menu.addAction(quit_action)

        self.setContextMenu(menu)
        self._menu = menu  # не дать Python собрать меню раньше времени
        self._suggestions_menu = None
        self._suggestion_actions: list = []
        self._skills_menu = None
        self._on_skill = None
        self._on_open_skills = None

        self.activated.connect(self._on_activated)

    # Сигналы объявлены как методы-обёртки, чтобы не тянуть Signal в QSystemTrayIcon
    # с его собственными сигналами — проще подключить снаружи.
    def set_callbacks(self, on_ask, on_toggle_visibility, on_quit, on_job=None,
                      on_toggle_barge=None, on_dismiss_drawing=None,
                      on_replay_drawing=None, on_save_drawing=None):
        self._on_ask = on_ask
        self._on_toggle_visibility = on_toggle_visibility
        self._on_quit = on_quit
        self._on_job = on_job
        self._on_dismiss_drawing = on_dismiss_drawing
        self._on_replay_drawing = on_replay_drawing
        self._on_save_drawing = on_save_drawing
        self.show_action.toggled.connect(on_toggle_visibility)
        if on_toggle_barge is not None:
            self.barge_action.toggled.connect(on_toggle_barge)

    def dismiss_drawing_emit(self):
        if getattr(self, "_on_dismiss_drawing", None):
            self._on_dismiss_drawing()

    def replay_drawing_emit(self):
        if getattr(self, "_on_replay_drawing", None):
            self._on_replay_drawing()

    def save_drawing_video_emit(self):
        if getattr(self, "_on_save_drawing", None):
            self._on_save_drawing()

    def set_drawing_available(self, available: bool) -> None:
        """Включить/выключить пункты рисунка — до первого рисунка они серые."""
        for action in (self.dismiss_action, self.replay_action,
                       self.save_video_action):
            action.setEnabled(bool(available))

    def ask_requested_emit(self):
        if getattr(self, "_on_ask", None):
            self._on_ask()

    def job_requested_emit(self):
        if getattr(self, "_on_job", None):
            self._on_job()

    def quit_requested_emit(self):
        if getattr(self, "_on_quit", None):
            self._on_quit()

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.ask_requested_emit()

    def open_config(self):
        try:
            os.startfile(self.config_path)  # noqa: S606 — доверенный путь конфига
        except OSError:
            self.showMessage("Clicky", f"не открыл {self.config_path}", QSystemTrayIcon.MessageIcon.Warning, 4000)

    def notify(self, title: str, message: str) -> None:
        self.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 5000)

    # ---------------------------------------------------------------- личность

    def set_personality_callback(self, on_personality) -> None:
        """Подключить выбор личности (из __main__)."""
        self._on_personality = on_personality
        self._rebuild_personality_menu()

    def _rebuild_personality_menu(self) -> None:
        from PySide6.QtGui import QActionGroup

        from .personalities import PERSONALITIES

        menu = self.personality_menu
        menu.clear()
        current = getattr(self.app_config.personality, "key", "") or ""
        group = QActionGroup(menu)
        for key in sorted(PERSONALITIES):
            data = PERSONALITIES[key]
            action = QAction(data["label"], menu)
            action.setCheckable(True)
            action.setChecked(key == current)
            action.setToolTip(f"характер: {data['mood']}")
            action.triggered.connect(
                lambda _checked=False, k=key: self._personality_picked(k))
            group.addAction(action)
            menu.addAction(action)

    def _personality_picked(self, key: str) -> None:
        if self._on_personality is not None:
            self._on_personality(key)
        self._rebuild_personality_menu()

    # ---------------------------------------------------------------- скиллы

    def skills_root(self) -> Path:
        configured = Path(self.app_config.agent.skills_dir)
        return configured if configured.is_absolute() else app_dir() / configured

    def set_skill_callbacks(self, on_run, on_rescan) -> None:
        self._on_skill = on_run
        self._on_rescan = on_rescan

    def set_skills(self, skills: list[Skill]) -> None:
        self._skills = list(skills)
        self._rebuild_skills_menu()

    def rescan_skills(self) -> None:
        self.set_skills(load_skills(self.skills_root()))

    def open_skills_folder(self) -> None:
        root = self.skills_root()
        try:
            os.startfile(str(root))  # noqa: S606 — доверенная папка программы
        except OSError:
            self.showMessage("Clicky", f"не открыл {root}",
                             QSystemTrayIcon.MessageIcon.Warning, 4000)

    def _rebuild_skills_menu(self) -> None:
        menu = self.skills_menu
        menu.clear()
        if not self._skills:
            empty = QAction("(скиллов не найдено)", menu)
            empty.setEnabled(False)
            menu.addAction(empty)
        for skill in self._skills:
            if skill.starter:
                action = QAction(f"▶ {skill.name}", menu)
                action.setToolTip(skill.description or skill.name)
                starter = skill.starter
                action.triggered.connect(
                    lambda _checked=False, s=starter: self._run_skill(s))
                menu.addAction(action)
            else:
                info = QAction(skill.name, menu)
                info.setToolTip(skill.description or "")
                info.setEnabled(False)
                menu.addAction(info)
        menu.addSeparator()
        open_action = QAction("📂 Открыть папку скиллов", menu)
        open_action.triggered.connect(self.open_skills_folder)
        menu.addAction(open_action)
        rescan_action = QAction("↻ Обновить список", menu)
        rescan_action.triggered.connect(self._rescan_clicked)
        menu.addAction(rescan_action)

    def _run_skill(self, starter: str) -> None:
        if getattr(self, "_on_skill", None):
            self._on_skill(starter)

    def _rescan_clicked(self) -> None:
        self.rescan_skills()
        if getattr(self, "_on_rescan", None):
            self._on_rescan()

    def set_suggestions(self, suggestions, on_do, on_adjust, on_nah) -> None:
        """M3: подменю «Утренние предложения» = карточки Do / Adjust / Nah."""
        if self._suggestions_menu is None:
            self._suggestions_menu = QMenu("☀ Утренние предложения")
            self._suggestions_action = self._menu.insertMenu(self.show_action,
                                                             self._suggestions_menu)
        menu = self._suggestions_menu
        menu.clear()
        self._suggestion_actions = []
        if not suggestions:
            placeholder = QAction("(пока нечего предложить)", menu)
            placeholder.setEnabled(False)
            menu.addAction(placeholder)
            self._suggestion_actions.append(placeholder)
            return
        for index, text in enumerate(suggestions):
            short = text if len(text) <= 70 else text[:67] + "…"
            item_menu = menu.addMenu(f"{index + 1}. {short}")
            for title, handler in (("Сделать", on_do), ("Поправить…", on_adjust),
                                   ("Не надо", on_nah)):
                action = QAction(title, item_menu)
                action.triggered.connect(
                    lambda _checked=False, i=index, h=handler: h(i))
                item_menu.addAction(action)
                self._suggestion_actions.append(action)
            self._suggestion_actions.append(item_menu)
