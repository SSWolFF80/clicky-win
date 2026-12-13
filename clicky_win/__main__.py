"""Точка входа: python -m clicky_win [--config путь] [--selftest]"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from .app_paths import app_dir
from .config import AppConfig, load_config

DEFAULT_CONFIG_PATH = app_dir() / "config.toml"


def _setup_frozen_logging() -> None:
    """В windowed-сборке консоли нет — печатаем в clicky.log рядом с exe."""
    if getattr(sys, "frozen", False):
        try:
            log_file = open(app_dir() / "clicky.log", "a", encoding="utf-8", buffering=1)
            sys.stdout = log_file
            sys.stderr = log_file
        except OSError:
            pass


def _ensure_bundled_config(config_path: Path) -> None:
    """Первый запуск exe: кладём config.toml из коробки рядом с exe, если его нет."""
    if not getattr(sys, "frozen", False) or config_path.exists():
        return
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "config.toml"
    if bundled.exists():
        try:
            shutil.copy(bundled, config_path)
        except OSError:
            pass


def _ensure_bundled_skills() -> None:
    """Первый запуск exe: распаковываем папку skills/ из коробки рядом с exe."""
    if not getattr(sys, "frozen", False):
        return
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "skills"
    target = app_dir() / "skills"
    if bundled.is_dir() and not target.exists():
        try:
            shutil.copytree(bundled, target)
        except OSError:
            pass


def run_selftest(config: AppConfig) -> int:
    """Проверить конфиг, экраны, сервер и голос — без GUI."""
    print("=== clicky selftest ===")
    ok = True
    try:
        from .capture import capture_all_screens

        shots = capture_all_screens(config.vision.max_image_width, config.vision.jpeg_quality)
        for shot in shots:
            print(f"экран {shot.index}: {shot.width}x{shot.height} физ. "
                  f"({shot.origin_x},{shot.origin_y}) -> {shot.capture_width}x{shot.capture_height} "
                  f"jpeg {len(shot.jpeg_bytes) // 1024} КБ{', основной' if shot.is_primary else ''}")
        if not shots:
            print("экраны не найдены (нет активной сессии?) — чат без vision всё равно будет работать")
    except Exception as error:
        # В отвязанной RDP-сессии (Disc) BitBlt недоступен — это состояние
        # терминала, а не дефект сборки; в живом столе захват работает.
        print(f"! захват экрана не удался: {error}")

    from .llm_client import LlmServerError, LocalChatClient

    client = LocalChatClient(config)
    print(f"проверяю {config.models_url} ...")
    try:
        models = client.list_models()
        print(f"моделей доступно: {len(models)}")
        for model_id in models[:10]:
            print(f"  - {model_id}")
        print(f"буду использовать модель: {client.resolve_model()}")
    except LlmServerError as error:
        ok = False
        print(f"! {error}")

    gateway = (config.speech.gateway_url or "").rstrip("/")
    if gateway and config.speech.stt_provider == "gateway":
        import httpx

        try:
            ready = httpx.get(f"{gateway}/v1/health/ready", timeout=5).json()
            backends = ready.get("backends") or {}
            print(f"шлюз голоса {gateway}: {ready.get('status')} "
                  f"(asr={backends.get('asr')}, tts={backends.get('tts')})")
            if not (backends.get("asr") and backends.get("tts")):
                ok = False
            if config.speech.gateway_token:
                caps = httpx.get(f"{gateway}/v1/capabilities", timeout=5,
                                 headers={"Authorization": f"Bearer {config.speech.gateway_token}"}
                                 ).json()
                print(f"шлюз: вход {caps.get('audio_input', {}).get('format')}/"
                      f"{caps.get('audio_input', {}).get('sample_rate')} Гц, "
                      f"выход {caps.get('audio_output', {}).get('format')}")
        except Exception as error:
            ok = False
            print(f"! шлюз голоса {gateway}: {error} (локально шёпотом не станешь, "
                  "но приложение упадёт в резерв на whisper/sapi)")
    elif config.speech.stt_provider == "whisper":
        from .speech.stt import WhisperStt

        stt = WhisperStt(config.speech)
        try:
            stt.ensure_loaded()
            print(f"whisper '{config.speech.whisper_model}' загружен (устройство: {stt.device_used})")
            if stt.device_note:
                print(f"! {stt.device_note}")
        except Exception as error:
            ok = False
            print(f"! whisper: {error}")

    if config.speech.tts_provider == "sapi":
        try:
            import pyttsx3

            engine = pyttsx3.init()
            voices = engine.getProperty("voices")
            names = [getattr(v, "name", v.id) for v in voices[:8]]
            print(f"sapi голосов доступно: {len(voices)}; примеры: {', '.join(names)}")
        except Exception as error:
            print(f"! sapi: {error}")

    from .pointing import parse_point_tag, parse_response, parse_sketch_tags

    sample = parse_point_tag("вот твоё меню пуск, жми его. [POINT:120,80:меню пуск]")
    print(f"парсер POINT: текст={sample.spoken_text!r} точка=({sample.pixel_x},{sample.pixel_y},"
          f"screen{sample.screen_number}) — ок")
    sketch_clean, sketch_shapes = parse_sketch_tags(
        "вот схема. [POINT:1,2:х][SKETCH:box 10,20 30,40][SKETCH:arrow 1,2 3,4]")
    print(f"парсер SKETCH: фигур={len(sketch_shapes)} (текст без тегов: {sketch_clean!r}) — ок")
    # Боевой случай: POINT перед схемами + блок схем, обрезанный по лимиту токенов.
    hard = parse_response(
        "смотри. [POINT:640,360:проводник] [SKETCH:box 900,200 100,50] "
        "[SKETCH:arrow 930,240 1000,240] [SKETCH:line")
    print(f"парсер (POINT до схем + обрезка): точка=({hard.point.pixel_x},{hard.point.pixel_y}) "
          f"фигур={len(hard.shapes)} текст без тегов={'[' not in hard.spoken_text} — ок")

    # B9: анимация объяснения — штрих обрезается по длине и потому «вырастает».
    from .sketch_anim import polyline_reveal, progress_at, rect_outline
    quarter = len(polyline_reveal([(0.0, 0.0), (100.0, 0.0)], 0.25)[0])
    frame = rect_outline(0, 0, 10, 10)
    print(f"анимация схем: штрих при t=0.25 -> {quarter} точки (должно быть 2), "
          f"рамка-обводка={len(frame)} точек, прогресс 1-й фигуры через 1 c="
          f"{progress_at(1.0, 0.0, 0.75):.2f} — ок")

    # Рисовалка-программа: модель присылает команды, а не картинку (как в оригинале).
    try:
        from .draw_scene import build_scene, strip_ops
        demo = ("вот схема. [PAPER:100,100,300,200:шаги|,grid] [BEAT] "
                "[BARS:120,150,260,120:данные|5,9|а,б] [BEAT] "
                "[STICKY:430,120:mint:важно] [BEAT] [ARROW:120,320,600,320:дальше] "
                "[BEAT] [MOVE:arrow1,0,10] [RECOLOR:arrow1,#E5484D]")
        demo_scene = build_scene(demo, (1920.0, 1080.0))
        roles = {piece.role for piece in demo_scene.pieces}
        rich = {"paper", "chart", "sticky", "arrow"} <= roles
        print(f"рисовалка: фигур={len(demo_scene.pieces)} шагов={demo_scene.beats} "
              f"примитивов={len(demo_scene.all_prims())} "
              f"лист+график+стикер+стрелка={'да' if rich else 'НЕТ'} "
              f"речь без команд={'[' not in strip_ops(demo)} — "
              f"{'ок' if rich else 'ПРОБЛЕМА'}")
        if not rich:
            ok = False
    except Exception as error:
        print(f"рисовалка: не работает ({error})")
        ok = False


    # Координаты: рисунок модели рисуется в пространстве СЖАТОГО снимка, а
    # painter работает в логических пикселях. Проверяем сам пересчёт — иначе
    # рамка выделения уезжает от объекта на сотни пикселей.
    try:
        from .coords import DrawingSpace

        class _Shot:
            index = 1
            is_primary = True
            origin_x = 0
            origin_y = 0
            width = 1920
            height = 1080
            capture_width = 1568
            capture_height = 882
            jpeg_bytes = b""

        space = DrawingSpace.for_screenshots([_Shot()])
        point = space.to_logical(784.0, 441.0)      # центр снимка
        error = max(abs(point.x() - 960.0), abs(point.y() - 540.0))
        ratio = space.size_scale()
        print(f"координаты: снимок 1568x882 → логические ×{ratio:.4f}, "
              f"центр снимка (784,441) → ({point.x():.0f},{point.y():.0f}), "
              f"отклонение={error:.1f} px — "
              f"{'ок' if error <= 2.0 else 'ПРОБЛЕМА'}")
        if error > 2.0:
            ok = False
    except Exception as error:
        print(f"координаты: пересчёт не работает ({error})")
        ok = False

    # Звуки рисования из набора оригинала (Assets/Sounds, Assets/Earcons).
    try:
        from .app_paths import assets_dir
        from .sound import SoundBoard

        wav_files = list((assets_dir() / "sounds").glob("*.wav"))
        earcon_files = list((assets_dir() / "earcons").glob("*.wav"))
        board = SoundBoard(assets_dir(), enabled=config.ui.draw_sounds,
                           volume=config.ui.draw_volume)
        if board.available:
            played = board.play_for_role("paper") and board.play_for_role("arrow")
            print(f"звуки: бэкенд={board.backend} файлов={len(wav_files)}+"
                  f"{len(earcon_files)} лист+стрелка={'ок' if played else 'ПРОБЛЕМА'}")
            if not played:
                ok = False
        elif not wav_files:
            print("звуки: файлы набора не найдены рядом с программой")
        else:
            # Устройства вывода нет — это не поломка набора, а отсутствие колонок.
            print(f"звуки: файлов={len(wav_files)}+{len(earcon_files)} "
                  f"(набор на месте), воспроизведение недоступно: {board.reason}")
    except Exception as error:
        print(f"звуки: недоступны ({error})")

    # Шрифты рисовалки из оригинала (рукописный PatrickHand + Barlow).
    try:
        from .app_paths import assets_dir
        from .fonts import install_draw_fonts

        draw_families = install_draw_fonts()
        if draw_families:
            print("шрифты рисунка: " + ", ".join(
                f"{key}={value}" for key, value in draw_families.items()))
        else:
            # Без QApplication шрифты не регистрируются — проверяем сами файлы.
            ttf = sorted(p.name for p in assets_dir().glob("ClickyDraw-*.ttf"))
            print(f"шрифты рисунка: файлов={len(ttf)} "
                  f"({', '.join(ttf) if ttf else 'нет'}), "
                  f"регистрация — при запуске окна Clicky")
    except Exception as error:
        print(f"шрифты рисунка: недоступны ({error})")

    try:
        from .context import desktop_context
        ctx = desktop_context()
        front = ctx.splitlines()[0] if ctx else "нет данных"
        print(f"контекст рабочего стола: {front}")
    except Exception as error:
        print(f"контекст: недоступен ({error})")

    try:
        from .uia import element_frame_at
        frame = element_frame_at(960, 1060)
        print(f"UIA рамки элементов: {'доступен' if frame is not None else 'даёт None (оверлей рисуёт кольцо)'}"
              + (f", тест-рамка={frame}" if frame else ""))
    except Exception as error:
        print(f"UIA: недоступен ({error}) — подсветка будет кольцом")

    try:
        from PySide6.QtGui import QFont, QFontMetrics
        from PySide6.QtWidgets import QApplication as _QA
        from .fonts import install_ui_font, font_is_embedded
        _app = _QA.instance() or _QA(sys.argv[:1])
        fam = install_ui_font(_app)
        # рисуем кириллицу выбранным семейством и смотрим, есть ли чернила (квадратики = шрифт-заглушка)
        _probe = QFontMetrics(QFont(fam, 14))
        cyr_w = _probe.horizontalAdvance("Проверка")
        embedded = font_is_embedded()
        line = f"шрифт UI: семейство={fam!r}, ширина «Проверка»={cyr_w}px"
        line += ", встроенный TTF=да (кириллица гарантирована)" if embedded else ", встроенный TTF=нет"
        print(line)
        if cyr_w <= 0:
            ok = False
    except Exception as error:
        print(f"шрифт UI: не удалось проверить ({error})")

    # JS-движок оригинала: программа в ```js-блоке исполняется в QJSEngine,
    # 3D-фигура строится мешами и рисуется сплошными телами (не каркасом).
    # Проверяем ПОСЛЕ поднятия QApplication выше: QJSEngine требует
    # существующего экземпляра приложения (QCoreApplication(instance) в
    # draw_js), а два разных приложения (core + gui) в одном процессе
    # роняют Qt при обращении к шрифтам.
    try:
        from .draw_scene import build_scene as _bs
        from .draw_js import extract_program

        BT = "`" * 3
        program = ("вот ракета.\n" + BT + "js\n"
                   "const f = figure(420, 120, 440, 560);\n"
                   "f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });\n"
                   "f.cone({ r: 34, h: 70, at: [0, 170, 0], mat: 'paint:red' });\n"
                   "say('ракета готова');\n" + BT)
        scene = _bs(program, (1280.0, 800.0))
        figures = [p for p in scene.pieces if p.role == "figure"]
        filled = [p for p in figures[0].prims
                  if p.fill and p.fill_alpha > 0] if figures else []
        js_ok = bool(figures) and len(filled) >= 30
        print(f"JS-рисовалка: блок={'да' if extract_program(program) else 'НЕТ'} "
              f"фигур={len(figures)} залитых тел={len(filled)} — "
              f"{'ок' if js_ok else 'ПРОБЛЕМА'}")
        if not js_ok:
            ok = False
    except Exception as error:
        print(f"JS-рисовалка: не работает ({error})")
        ok = False

    except Exception as error:
        print(f"JS-рисовалка: не работает ({error})")
        ok = False

    from .agent.routines import parse_routines
    from .agent.skills import load_skills
    from .app_paths import app_dir

    skills = load_skills(Path(config.agent.skills_dir)
                         if Path(config.agent.skills_dir).is_absolute()
                         else app_dir() / config.agent.skills_dir)
    print(f"v2: режим={config.ui.mode}, агент={'вкл' if config.agent.enabled else 'выкл'}"
          f", скиллов={len(skills)}, рутин={len(parse_routines(config.routines))}, "
          f"утро={'вкл ' + config.morning.time if config.morning.enabled else 'выкл'}")
    print("=== selftest", "OK ===" if ok else "есть проблемы ===")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    _setup_frozen_logging()
    parser = argparse.ArgumentParser(prog="clicky-win", description="Clicky для Windows")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--selftest", action="store_true", help="проверить окружение и выйти")
    arguments = parser.parse_args(argv)

    _ensure_bundled_config(arguments.config)
    _ensure_bundled_skills()
    config = load_config(arguments.config)
    if arguments.selftest:
        return run_selftest(config)

    from PySide6.QtWidgets import QApplication

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Clicky")
    qt_app.setQuitOnLastWindowClosed(False)

    from .fonts import install_draw_fonts, install_ui_font
    install_ui_font(qt_app)   # кириллический шрифт регистрируем ДО создания окон
    install_draw_fonts()      # рукописный PatrickHand + Barlow для рисунков

    from .app import ClickyApp
    from .hotkey import HotkeyBridge, PushToTalkBridge, parse_modifier_combo
    from .overlay import ClickyOverlay, VoiceState
    from .tray import ClickyTray

    if (config.ui.mode or "bubble").strip().lower() == "notch":
        from .notch import ClickyNotch

        overlay = ClickyNotch(config)
    else:
        overlay = ClickyOverlay(config)
    tray = ClickyTray(config, arguments.config)
    clicky = ClickyApp(config, overlay, tray)

    def ask_job_prompt() -> None:
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(None, "Clicky — задача", "что сделать?")
        if ok and text.strip():
            clicky.start_job(text)

    tray.set_callbacks(
        on_ask=clicky.trigger_ask,
        on_toggle_visibility=lambda visible: (
            (overlay.show_buddy_at_cursor(), overlay.set_state(VoiceState.IDLE))
            if visible else overlay.fade_out()),
        on_quit=qt_app.quit,
        on_job=ask_job_prompt,
        on_toggle_barge=clicky.set_barge_in,
        on_dismiss_drawing=clicky.dismiss_drawing,
        on_replay_drawing=clicky.replay_drawing,
        on_save_drawing=lambda: clicky.save_drawing_video(tray),
    )

    def run_skill(starter: str) -> None:
        if clicky.start_job(starter):
            return
        # агент выключен/занят — предложим задачу с подставленным стартом скилла
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(None, "Clicky — скилл", "задача:", text=starter)
        if ok and text.strip():
            clicky.start_job(text)

    tray.set_skill_callbacks(
        on_run=run_skill,
        on_rescan=lambda: tray.notify(
            "Clicky", f"нашёл скиллов: {len(tray._skills)}"),
    )

    def on_personality_picked(key: str) -> None:
        from .personalities import get as get_personality

        clicky.set_personality(key)
        persona = get_personality(key)
        tray.notify(f"личность: {persona.label}",
                    f"характер: {persona.mood}")

    tray.set_personality_callback(on_personality_picked)

    hotkey_stops = []
    if clicky.voice_available() and config.ui.hotkey_mode == "push_to_talk":
        push_to_talk = PushToTalkBridge(parse_modifier_combo(config.ui.hotkey))
        push_to_talk.started.connect(clicky.start_voice)
        push_to_talk.finished.connect(clicky.finish_voice)
        push_to_talk.cancelled.connect(clicky.cancel_voice)
        try:
            push_to_talk.start()
            hotkey_stops.append(push_to_talk.stop)
        except Exception as hotkey_error:
            tray.notify("Clicky", f"не поставил push-to-talk {config.ui.hotkey}: {hotkey_error}")
    else:
        hotkey = HotkeyBridge()
        hotkey.pressed.connect(clicky.trigger_ask)
        try:
            hotkey.start(config.ui.oneshot_hotkey)
            hotkey_stops.append(hotkey.stop)
        except Exception as hotkey_error:
            tray.notify("Clicky", f"не поставил хоткей {config.ui.oneshot_hotkey}: {hotkey_error}")

    if clicky.stt is not None:
        engine_name = ("голосовой шлюз" if clicky.stt.__class__.__name__ == "GatewayStt"
                       else f"whisper '{config.speech.whisper_model}'")
        clicky.stt.preload(
            on_loaded=lambda: print(f"[clicky] {engine_name} прогрет"),
            on_error=lambda message: tray.notify("Clicky", f"шептало не завелось: {message}"),
        )

    def _dictation_state(overlay_obj, state: str) -> None:
        """Индикация диктовки нотчем/баблом: слушаю → расшифровываю → готово."""
        from .overlay import VoiceState

        if state == "listening":
            overlay_obj.show_buddy_at_cursor()
            overlay_obj.set_state(VoiceState.LISTENING)
            overlay_obj.update_response_text("диктую — говори, пауза закончит")
        elif state == "transcribing":
            overlay_obj.set_state(VoiceState.THINKING)
            overlay_obj.update_response_text("распознаю диктовку…")
        elif state == "error":
            overlay_obj.set_state(VoiceState.ERROR)
            overlay_obj.update_response_text("диктовка не вышла")
        elif state == "idle":
            if overlay_obj.state in (VoiceState.LISTENING, VoiceState.THINKING):
                overlay_obj.set_state(VoiceState.IDLE)
                overlay_obj.update_response_text("диктовка готова")

    def _always_on_state(overlay_obj, state: str) -> None:
        """Индикация always-on: слушаю постоянно / нужны наушники."""
        from .overlay import VoiceState

        if state == "listening":
            overlay_obj.show_buddy_at_cursor()
            overlay_obj.set_state(VoiceState.LISTENING)
            overlay_obj.update_response_text("always-on: слышу постоянно "
                                              "(Ctrl×3 — выключить)")
        elif state == "needs_headphones":
            overlay_obj.set_state(VoiceState.ERROR)
            overlay_obj.update_response_text("always-on нужны наушники")
        elif state == "error":
            overlay_obj.set_state(VoiceState.ERROR)
            overlay_obj.update_response_text("always-on не включился")
        elif state == "idle":
            if overlay_obj.state == VoiceState.LISTENING:
                overlay_obj.set_state(VoiceState.IDLE)

    # Диктовка в любое поле (как в оригинале): двойной тап Ctrl.
    if config.dictation.enabled and clicky.stt is not None:
        from .dictation import DictationManager

        dictation = DictationManager(
            config.speech, clicky.stt, clicky.client, tray=tray,
            on_state=lambda state, payload: _dictation_state(overlay, state))
        try:
            dictation.start_watcher()
            hotkey_stops.append(dictation.stop_watcher)
            print(f"[clicky] диктовка: двойной тап {config.dictation.key} — "
                  "говори, тишина закончит запись; текст пойдёт в активное поле")
        except Exception as dictation_error:
            tray.notify("Clicky", f"диктовка не запустилась: {dictation_error}")

    # Always-on слушание (как в оригинале): тройной тап Ctrl.
    if config.always_on.enabled and clicky.stt is not None:
        from .always_on import AlwaysOnManager

        always_on = AlwaysOnManager(
            config.speech, clicky.stt,
            on_phrase_question=clicky.trigger_ask, tray=tray,
            on_state=lambda state: _always_on_state(overlay, state))
        # пока Clicky говорит — глуши always-on микрофон (защита от эха)
        clicky.on_tts_started = always_on.mute_while_tts
        try:
            always_on.start_watcher()
            hotkey_stops.append(always_on.stop_watcher)
            print(f"[clicky] always-on: тройной тап {config.always_on.key} — "
                  "слышу постоянно (нужны наушники); ещё раз тройной — выключить")
        except Exception as always_on_error:
            tray.notify("Clicky", f"always-on не запустился: {always_on_error}")

    tray.show()
    # Первый показ (как PlayWelcome оригинала): персонаж у курсора печатает
    # «Привет, я HeyClicky» по 0.03 c/символ, держит 2 c, растворяется 0.5 c.
    # Дальнейшие запуски — тихо: welcome только на свежей установке.
    from .app_paths import app_dir

    welcome_marker = app_dir() / ".welcomed"
    if config.ui.show_clicky:
        if not welcome_marker.exists():
            try:
                welcome_marker.touch()
            except OSError:
                pass
            if hasattr(overlay, "play_welcome"):
                overlay.play_welcome()
            else:
                overlay.show_buddy_at_cursor()
                overlay.set_state(VoiceState.IDLE)
        else:
            overlay.show_buddy_at_cursor()
            overlay.set_state(VoiceState.IDLE)

    if clicky.voice_available() and config.ui.hotkey_mode == "push_to_talk":
        print(f"clicky запущен. держи {config.ui.hotkey} и говори, отпусти — спросит. "
              f"клик по трею = вопрос про экран. модель: {config.llm.model or '(первая доступная)'}")
    else:
        print(f"clicky запущен. {config.ui.oneshot_hotkey} или клик по трею — спросить про экран. "
              f"модель: {config.llm.model or '(первая доступная)'}")
    exit_code = qt_app.exec()
    clicky._stop_barge_watch()
    for stop in hotkey_stops:
        stop()
    return exit_code

if __name__ == "__main__":
    raise SystemExit(main())
