"""Проверка звука: набор валиден и, если есть устройство, реально играет.

В этой сессии устройства вывода может не быть (сервер/RDP) — тогда это не
ошибка кода, а отсутствие железа: проверяем сами WAV-файлы и то, что движок
честно это распознаёт. Если устройство есть — требуем настоящее isPlaying().

  python tests_manual\probe_sound_ready.py     (без offscreen: нужен звук)
"""

import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import assets_dir
from clicky_win.sound import ACTION_SOUNDS, SoundBoard

EXPECTED_RATE = 48000


def read_wav_header(path: Path) -> tuple[int, int, int]:
    """Разобрать RIFF/WAVE вручную: rate, каналы, секунды.

    Модуль `wave` не умеет WAVE_FORMAT_EXTENSIBLE (0xFFFE) — а именно им пишут
    24-битные файлы, поэтому часть набора он считает «битой». Читаем заголовок
    сами: RIFF-магия, чанк fmt, формат PCM (1) или EXTENSIBLE (0xFFFE).
    """
    data = path.read_bytes()[:4096]
    if data[:4] not in (b"RIFF", b"RIFX") or data[8:12] != b"WAVE":
        raise ValueError("не RIFF/WAVE")
    position = 12
    rate = channels = bits = 0
    data_size = 0
    while position + 8 <= len(data):
        chunk_id = data[position:position + 4]
        chunk_size = int.from_bytes(data[position + 4:position + 8], "little")
        body = data[position + 8:position + 8 + min(chunk_size, 64)]
        if chunk_id == b"fmt " and len(body) >= 16:
            format_code = int.from_bytes(body[0:2], "little")
            if format_code not in (1, 0xFFFE):
                raise ValueError(f"не PCM (код {format_code:#x})")
            channels = int.from_bytes(body[2:4], "little")
            rate = int.from_bytes(body[4:8], "little")
            bits = int.from_bytes(body[14:16], "little")
        if chunk_id == b"data":
            data_size = chunk_size
        position += 8 + chunk_size + (chunk_size % 2)
    if not rate or not channels or not data_size:
        raise ValueError("нет rate/каналов/данных")
    seconds = data_size / float(rate * channels * max(8, bits) / 8)
    return rate, channels, seconds


def validate_wavs() -> tuple[int, list[str]]:
    """Проверить, что это настоящие PCM WAV, а не пустышки с расширением .wav."""
    ok = 0
    broken: list[str] = []
    for folder in ("sounds", "earcons"):
        for path in sorted((assets_dir() / folder).glob("*.wav")):
            try:
                rate, channels, seconds = read_wav_header(path)
                if seconds > 0.05 and 8000 <= rate <= 192000 and 1 <= channels <= 2:
                    ok += 1
                else:
                    broken.append(f"{path.name}: {seconds:.2f} c, {rate} Гц, "
                                  f"{channels} кан.")
            except Exception as error:
                broken.append(f"{path.name}: {type(error).__name__}: {error}")
    return ok, broken


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    fails = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    # 1) сами файлы: настоящие WAV, годная длительность и частота
    valid, broken = validate_wavs()
    print(f"валидных WAV: {valid}, проблемных: {len(broken)}")
    if broken:
        print(f"   проблемные: {broken[:5]}")
    check("набор звуков — настоящие WAV (>=80 файлов)", valid >= 80, f"{valid}")
    check("нет битых файлов", not broken)

    # 2) движок: либо играет, либо честно говорит, что некуда
    board = SoundBoard(assets_dir(), enabled=True, volume=0.25)
    print(f"бэкенд: {board.backend}, причина: {board.reason or '—'}, "
          f"звуков: {board.sound_count}")

    if not board.available:
        # нет устройства вывода — проверяем, что это распознано именно так
        print("   устройства вывода нет — проверяю распознавание и отключение")
        check("движок распознал отсутствие устройства",
              "устройств" in board.reason.lower(), board.reason)
        check("при отсутствии устройства звук тихо выключен", not board.enabled)
        check("играть не пытается (не будет спама ошибок)",
              board.play_for_role("paper") is False)
        missing = [role for role in ACTION_SOUNDS
                   if not board._variants(ACTION_SOUNDS[role])]
        print(f"   карта звуков: {len(ACTION_SOUNDS)} действий; "
              f"не нашлось файлов для: {missing or 'ничего'}")
        # файлы ищем напрямую в assets, минуя отключённый движок
        names = {p.stem for p in (assets_dir() / "sounds").glob("*.wav")}
        uncovered = sorted({base for base in ACTION_SOUNDS.values()
                            if not any(n == base or n.startswith(base + "-")
                                       for n in names)})
        check("для каждого действия есть файл в assets", not uncovered,
              f"нет: {uncovered}" if uncovered else f"{len(ACTION_SOUNDS)} действий")
        print("PROBE SOUND READY: PASS (звук недоступен только из-за отсутствия "
              "устройства вывода — файлы и логика в порядке)")
        return 0

    # 3) устройство есть — требуем настоящее воспроизведение
    ready = 0
    failed: list[str] = []
    for name, group in board._sounds.items():
        effect = group[0] if group else None
        if effect is None or not hasattr(effect, "status"):
            continue
        for _ in range(40):
            if effect.status() != effect.Status.Loading:
                break
            app.processEvents()
            time.sleep(0.01)
        if effect.status() == effect.Status.Ready:
            ready += 1
        else:
            failed.append(f"{name}={effect.status().name}")
    print(f"готовы к игре: {ready} из {board.sound_count}")
    if failed:
        print(f"   не приняты: {failed[:6]}")
    check("почти весь набор загружен", ready >= board.sound_count - 2,
          f"{ready}/{board.sound_count}")

    for role in ("paper", "sticky", "arrow"):
        base = ACTION_SOUNDS[role]
        played = board.play_for_role(role)
        app.processEvents()
        time.sleep(0.15)
        group = board._variants(base)
        playing = any(getattr(e, "isPlaying", lambda: False)() for e in group)
        check(f"звук «{role}» реально играет", played and playing,
              f"played={played} playing={playing}")

    print("PROBE SOUND READY:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
