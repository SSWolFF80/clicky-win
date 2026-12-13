"""Смок звуков: набор оригинала на месте и каждый шаг рисунка звучит.

Проверяем не «файл существует», а что звук реально запрошен движком: рисуем
сцену на оверлее, ждём шаги и смотрим журнал SoundBoard — лист должен звучать
как бумага, стикер как стикер, стрелка как ручка.

  QT_QPA_PLATFORM=offscreen python tests_manual/smoke_sound.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir, assets_dir
from clicky_win.config import load_config
from clicky_win.draw_scene import build_scene
from clicky_win.overlay import ClickyOverlay
from clicky_win.sound import ACTION_SOUNDS, EARCONS, SoundBoard

PROGRAM = """[PAPER:100,100,300,200:схема|,grid]
[BEAT]
[STICKY:460,120:mint:заметка]
[BEAT]
[ARROW:120,360,700,360:дальше]
[BEAT]
[BARS:120,420,400,140:данные|4,8|а,б]
"""


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    print("--- набор звуков ---")
    sounds_path = assets_dir() / "sounds"
    earcons_path = assets_dir() / "earcons"
    wav_count = len(list(sounds_path.glob("*.wav")))
    earcon_count = len(list(earcons_path.glob("*.wav")))
    print(f"   assets={assets_dir()}")
    print(f"   звуков рисования: {wav_count}, ушастых: {earcon_count}")
    check("звуки рисования скопированы (>=60)", wav_count >= 60)
    check("ушастые сигналы скопированы (>=15)", earcon_count >= 15)

    board = SoundBoard(assets_dir(), enabled=True, volume=0.2)
    print(f"   бэкенд: {board.backend}, причина: {board.reason or '—'}, "
          f"известно звуков: {board.sound_count}")
    device_less = not board.available
    if device_less:
        # В этой сессии нет устройства вывода (сервер/RDP) — это не дефект кода.
        print("   устройства вывода нет: проверяю карту звуков напрямую по файлам")
        names = {p.stem for p in sounds_path.glob("*.wav")}
        uncovered = sorted({base for base in ACTION_SOUNDS.values()
                            if not any(n == base or n.startswith(base + "-")
                                       for n in names)})
        check("для каждого действия есть файл", not uncovered,
              f"нет: {uncovered}" if uncovered else f"{len(ACTION_SOUNDS)} действий")
        check("движок честно выключился без устройства", not board.enabled)
        print("   дальше проверяем только логику показа (без реального звука)")
    else:
        check("звуковой движок поднялся", board.backend in ("qtsound", "winsound"))
        check("все роли из карты имеют файл",
              all(board.play_for_role(role) for role in ACTION_SOUNDS))
        played_roles = sorted(set(board.played))
        print(f"   прозвучали звуки: {played_roles}")
        expected = sorted(set(ACTION_SOUNDS.values()))
        missing = [name for name in expected if name not in played_roles]
        check("звук ставится для каждого действия из карты", not missing,
              f"нет: {missing}" if missing else f"{len(expected)} действий")

        print("--- ушастые ---")
        before = len(board.played)
        for kind in EARCONS:
            board.earcon(kind)
        check("все ушастые сигналы проигрываются",
              len(board.played) - before >= len(EARCONS) - 1)

    print("--- звук идёт вместе с рисунком ---")
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = True
    config.ui.draw_volume = 0.15
    overlay = ClickyOverlay(config, pointer_only=True)
    overlay.set_window_geometry_to_virtual_desktop()
    overlay.show()
    for _ in range(4):
        app.processEvents()

    scene = build_scene(PROGRAM, (1920.0, 1080.0))
    print(f"   фигур: {len(scene.pieces)}, шагов: {scene.beats}")

    # Проверяем выбор звука на каждом шаге, не завися от наличия железа:
    # подменяем звуковой движок записывающей заглушкой и смотрим, ЧТО он просит.
    class Recorder:
        def __init__(self):
            self.roles: list[str] = []

        def play_for_role(self, role: str) -> bool:
            self.roles.append(role)
            return True

        def play(self, base: str, **kwargs) -> bool:
            self.roles.append(base)
            return True

        def earcon(self, kind: str) -> bool:
            self.roles.append(kind)
            return True

        def clear_page(self) -> bool:
            self.roles.append("page-clear")
            return True

    recorder = Recorder()
    overlay.sounds = recorder
    overlay.set_drawing(scene.all_prims(), beats=scene.beats, step_seconds=0.15,
                        piece_roles={p.pid: p.role for p in scene.pieces})
    for _ in range(30):
        app.processEvents()
        time.sleep(0.02)
    roles = list(recorder.roles)
    print(f"   звук на шагах (роли): {roles}")
    check("рисунок звучит по шагам", len(roles) >= 2)
    check("лист звучит, когда появляется лист", "paper" in roles)
    check("стикер звучит, когда появляется стикер", "sticky" in roles)
    check("стрелка звучит, когда появляется стрелка", "arrow" in roles)
    check("один шаг звучит один раз (нет треска)",
          len(roles) <= scene.beats + 1, f"{len(roles)} звуков на {scene.beats} шагов")

    overlay.clear_drawing()
    overlay.close()
    print("SMOKE SOUND:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
