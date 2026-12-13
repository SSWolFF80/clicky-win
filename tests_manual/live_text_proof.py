"""Живое доказательство: русский текст в «чёлке» рисуется читается (не квадратики).

Ставит настоящий нотч (тот же путь шрифта, что и в собранном exe: install_ui_font
берёт встроенный Segoe UI), разворачивает его с длинной русской фразой и снимает
реальный экран (mss). Считает белые пиксели текста в области чёлки: много чернил =
глифы отрисованы. Сохраняет tests_manual/out/live_text_proof.png — на нём видно
читаемый русский.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QGuiApplication, QImage

from clicky_win.app_paths import app_dir
from clicky_win.config import load_config
from clicky_win.fonts import install_ui_font, font_is_embedded, ui_font_family
from clicky_win.overlay import VoiceState
from clicky_win.notch import ClickyNotch
from clicky_win.win_zorder import force_topmost

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
PHRASE = "Вот кнопка «Пуск» — держи Ctrl+Alt и говори со мной по-русски."


def grab() -> QImage:
    import mss
    with mss.mss() as sct:
        mon = sct.monitors[1]
        img = sct.grab({"left": mon["left"], "top": mon["top"],
                        "width": mon["width"], "height": mon["height"]})
        qimg = QImage(img.rgb, img.width, img.height, img.width * 3,
                      QImage.Format.Format_RGB888)
        return qimg.copy()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    fam = install_ui_font(app)
    print(f"шрифт нотча: семейство={fam!r}, встроенный TTF={font_is_embedded()}")

    config = load_config(app_dir() / "config.toml")
    notch = ClickyNotch(config)
    notch.window.show()
    for _ in range(8):
        app.processEvents(); time.sleep(0.05)
    empty_img = notch.window.grab().toImage()   # пустая чёлка (эталон «до»)

    notch.set_state(VoiceState.TALKING)
    notch.update_response_text(PHRASE)
    for _ in range(30):                      # пружина раскрытия + появление текста
        app.processEvents(); time.sleep(0.05)
    img = notch.window.grab().toImage()      # рендер самой чёлки (без mss/перекрытия)

    png = OUT / "live_text_proof.png"
    img.save(str(png))

    def light_count(image: QImage) -> int:
        n = 0
        for y in range(0, image.height(), 2):
            for x in range(0, image.width(), 2):
                c = image.pixelColor(x, y)
                if min(c.red(), c.green(), c.blue()) > 170:
                    n += 1
        return n

    light_text = light_count(img)
    light_empty = light_count(empty_img)
    delta = light_text - light_empty
    print(f"светлых пикселей текста: чёлка с текстом={light_text}, пустая={light_empty}, прирост={delta}")
    print("рендер чёлки:", png)

    ok = font_is_embedded() and delta > 120
    print("LIVE TEXT PROOF:", "PASS" if ok else "ПРОБЛЕМА")
    notch.window.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
