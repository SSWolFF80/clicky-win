# -*- coding: utf-8 -*-
"""Сверка таймингов и слов нотча с декомпилированным оригиналом.

Оригинал: HeyClicky.Core.Notch/NotchPresenter.cs (v1.1.7, decompiled):
  - HoldAfterListening  = 2.5 с
  - HoldAfterProcessing = 30 с
  - HoldAfterResponding = 0.3 с
  - AutoDismissForTextResponse: ''→10; ≤32 слов и ≤3 строк→10;
    ≤90 слов и ≤8 строк→20; иначе 30
  - notch.speaking = «Отвечаю…» (ru.json оригинала)
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


# --- слова-статусы из ru.json оригинала
from clicky_win.notch import STATE_WORDS, HOLD_AFTER_LISTENING_S, HOLD_AFTER_PROCESSING_S, HOLD_AFTER_RESPONDING_S
check("«отвечаю…» как в оригинале (notch.speaking)", STATE_WORDS.get("talking") == "отвечаю…")
check("«слушаю…» (notch.listening2)", STATE_WORDS.get("listening") == "слушаю…")
check("«думаю…» (notch.thinking)", STATE_WORDS.get("thinking") == "думаю…")

# --- тайминги heldVoiceEvent
check("HoldAfterListening = 2.5 c", HOLD_AFTER_LISTENING_S == 2.5)
check("HoldAfterProcessing = 30 c", HOLD_AFTER_PROCESSING_S == 30.0)
check("HoldAfterResponding = 0.3 c", HOLD_AFTER_RESPONDING_S == 0.3)

# --- авто-скрытие ответа:AutoDismissForTextResponse
from clicky_win.notch import ClickyNotch
ads = ClickyNotch._auto_dismiss_seconds
check("пустой ответ → 10 c", ads("") == 10.0)
check("короткий (≤32 слов, ≤3 строк) → 10 c", ads("раз два три четыре пять") == 10.0)
check("средний (≤90 слов, ≤8 строк) → 20 c", ads(" ".join(["слово"] * 50)) == 20.0)
check("длинный → 30 c", ads(" ".join(["слово"] * 120)) == 30.0)
check("перенос строк считается по 74 символа", ads("x" * 200 + "\n" + "y" * 200) == 20.0)

# --- живой прогон set_state: холды запускают таймер нужной длительности
from pathlib import Path
from PySide6.QtWidgets import QApplication
from clicky_win.config import load_config
from clicky_win.overlay import VoiceState

ROOT = Path(__file__).resolve().parents[1]
app = QApplication.instance() or QApplication([])
config = load_config(ROOT / "config.toml")
config.ui.show_text = True
notch = ClickyNotch(config)
notch.show_buddy_at_cursor()

def timer_ms_left():
    return notch._collapse_timer.remainingTime() if notch._collapse_timer.isActive() else -1

# после LISTENING -> IDLE: холд 2.5 c
notch.set_state(VoiceState.LISTENING); app.processEvents()
notch.set_state(VoiceState.IDLE); app.processEvents()
ms = timer_ms_left()
check(f"холд после слушания ~2500 мс (факт {ms})", 2000 <= ms <= 2500)

# после THINKING -> IDLE: холд 30 c
notch.set_state(VoiceState.THINKING); app.processEvents()
notch.set_state(VoiceState.IDLE); app.processEvents()
ms = timer_ms_left()
check(f"холд после думанья ~30000 мс (факт {ms})", 28000 <= ms <= 30000)

# после TALKING -> IDLE: холд 0.3 c
notch.set_state(VoiceState.TALKING); app.processEvents()
notch.set_state(VoiceState.IDLE); app.processEvents()
ms = timer_ms_left()
check(f"холд после ответа ~300 мс (факт {ms})", 100 <= ms <= 300)

# ответ: таймер авто-скрытия = AutoDismissForTextResponse
notch.update_response_text("раз два три")  # короткий → 10 c
ms = timer_ms_left()
check(f"короткий ответ скрылся бы через ~10000 мс (факт {ms})", 9000 <= ms <= 10000)

notch.update_response_text(" ".join(["слово"] * 120))  # длинный → 30 c
ms = timer_ms_left()
check(f"длинный ответ скрылся бы через ~30000 мс (факт {ms})", 28000 <= ms <= 30000)

print()
if FAILS:
    print("ИТОГ: FAIL", len(FAILS)); sys.exit(1)
print("ИТОГ: ВСЕ ПРОВЕРКИ PASS")
