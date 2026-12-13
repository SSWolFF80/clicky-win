# -*- coding: utf-8 -*-
"""Сверка полёта указателя и welcome с декомпилированным оригиналом.

Оригинал (decompiled, HeyClicky v1.1.7):
  OverlayCursorFlightPath.cs:
    - duration = clamp(dist/800, 0.6, 1.4) c
    - arc = min(dist*0.2, 80) над серединой
    - Scale = 1 + sin(pi*t)*0.3
  CursorLayer.PointAt: пустой label -> случайная фраза из 6:
    «Вот тут!» / «Вот это!» / «Смотри сюда!» / «Жми сюда!» / «Вот, смотри!» / «Нашлось!»
  CursorMessageBubble.ShowWelcome: «Привет, я HeyClicky» (notch.hiImHeyclicky),
    печать 0.03 c/символ, hold 2 c, fade 0.5 c.
"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pathlib import Path
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QApplication

from clicky_win.config import load_config
from clicky_win.overlay import ClickyOverlay, POINTING_PHRASES

ROOT = Path(__file__).resolve().parents[1]
FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


app = QApplication.instance() or QApplication([])
config = load_config(ROOT / "config.toml")
config.ui.show_text = True
overlay = ClickyOverlay(config)

# --- фразы указателя: ровно 6, ровно как в ru.json оригинала
expected = {"Вот тут!", "Вот это!", "Смотри сюда!", "Жми сюда!", "Вот, смотри!", "Нашлось!"}
check(f"фраз указания ровно 6 и все из ru.json ({len(POINTING_PHRASES)})", set(POINTING_PHRASES) == expected and len(POINTING_PHRASES) == 6)

# --- пустой label -> случайная фраза из набора
overlay.fly_cursor_to(QPointF(500, 400), "")
app.processEvents()
check("пустая подпись заменена фразой указания", overlay._flight_label in expected)

# --- именованный label остаётся
overlay.fly_cursor_to(QPointF(500, 400), "меню пуск")
check("именованная подпись сохраняется", overlay._flight_label == "меню пуск")

# --- длительность полёта по формуле оригинала
start = QPointF(100, 100)
for dist, want in ((50, 0.6), (400, 0.6), (800, 1.0), (2000, 1.4)):
    overlay._avatar_center = QPointF(start)
    overlay.fly_cursor_to(QPointF(start.x() + dist, start.y()), "тест")
    flight = overlay._flight
    check(f"дистанция {dist}px -> длительность ~{want}c (факт {flight[4]:.2f})", abs(flight[4] - want) < 0.02)

# --- дуга = min(20% дистанции, 80) над серединой
overlay._avatar_center = QPointF(0, 0)
overlay.fly_cursor_to(QPointF(1000, 0), "тест")
_, control, finish, _, _ = overlay._flight
mid_y = (0 + 0) / 2.0
check(f"высота дуги 80px (min(200,80)) (факт {mid_y - control.y():.0f})", abs((mid_y - control.y()) - 80.0) < 1.0)
overlay._avatar_center = QPointF(0, 0)
overlay.fly_cursor_to(QPointF(200, 0), "тест")
_, control2, _, _, _ = overlay._flight
check(f"высота дуги 40px (20% от 200) (факт {mid_y - control2.y():.0f})", abs((mid_y - control2.y()) - 40.0) < 1.0)

# --- welcome: печать по 0.03 c/символ, текст = «Привет, я HeyClicky»
done_flag = []
overlay.play_welcome(on_done=lambda: done_flag.append(True))
app.processEvents()
check("welcome запущен: текст пуст в начале", overlay.response_text == "")
time.sleep(0.2); app.processEvents()
typed = overlay.response_text
check(f"welcome печатается по буквам (факт «{typed}»)", 0 < len(typed) < len("Привет, я HeyClicky"))
time.sleep(len("Привет, я HeyClicky") * 0.03 + 0.3); app.processEvents()
check(f"welcome целиком (факт «{overlay.response_text}»)", overlay.response_text == "Привет, я HeyClicky")
time.sleep(2.6); app.processEvents()
check("welcome растворился", overlay.response_text == "")
check("welcome сообщил о завершении", len(done_flag) == 1)

# --- welcome отменяется (как CancelWelcome при новом действии)
overlay.play_welcome()
time.sleep(0.2); app.processEvents()
overlay.cancel_welcome()
check("welcome отменён мгновенно", overlay.response_text == "" or overlay._welcome_typed == "")

print()
if FAILS:
    print("ИТОГ: FAIL", len(FAILS)); sys.exit(1)
print("ИТОГ: ВСЕ ПРОВЕРКИ PASS")
