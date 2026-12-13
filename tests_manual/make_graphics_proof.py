"""Собрать картинку-доказательство: как наши фигуры легли на настоящий экран.
Рисуем «поддельный рабочий стол» (окно с кнопкой, строка поиска) и поверх —
наши фигуры через настоящий код оверлея (`_paint_prim`). Результат —

`graphics_parity.png`: видно пилюлю-гель, рамку с пунктиром вокруг кнопки,
обводку, точку, номер шага, галочку/крестик, лист с заголовком, стикер со
скотчем, легенду, «свет гаснет» и пилюли-вопросы.

  python tests_manual\make_graphics_proof.py

"""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    print("нужен настоящий экран: снимите QT_QPA_PLATFORM")
    raise SystemExit(2)
from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from clicky_win.config import load_config  # noqa: E402
from clicky_win.app_paths import app_dir  # noqa: E402
from clicky_win.fonts import install_draw_fonts  # noqa: E402
from clicky_win.overlay import ClickyOverlay  # noqa: E402
def desktop(width: int, height: int) -> QImage:
    """Простой «рабочий стол»: обои, окно, кнопка, строка поиска."""
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#2B3A55"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # окно приложения
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(QRect(90, 90, 760, 470), 10, 10)
    painter.setBrush(QColor("#EDEFF3"))
    painter.drawRect(QRect(90, 90, 760, 34))
    painter.setBrush(QColor("#FF736A"))
    painter.drawEllipse(QRect(104, 100, 12, 12))
    painter.setPen(QPen(QColor("#15171C")))
    font = QFont("Segoe UI", 15, QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.drawText(QRect(120, 130, 700, 30), Qt.AlignmentFlag.AlignLeft, "Отчёт за квартал")
    # строка поиска — по ней поставим рамку
    painter.setPen(QPen(QColor("#C9CDD6"), 1))
    painter.setBrush(QColor("#F5F7FA"))
    painter.drawRoundedRect(QRect(120, 170, 290, 45), 8, 8)
    painter.setPen(QPen(QColor("#8A909B")))
    painter.setFont(QFont("Segoe UI", 11))
    painter.drawText(QRect(136, 170, 260, 45), Qt.AlignmentFlag.AlignVCenter,
                     "Поиск по отчёту")
    # кнопка, которую обведём
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3380FF"))
    painter.drawRoundedRect(QRect(430, 170, 150, 45), 8, 8)
    painter.setPen(QPen(QColor("#FFFFFF")))
    painter.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
    painter.drawText(QRect(430, 170, 150, 45), Qt.AlignmentFlag.AlignCenter, "Отправить")
    # немного «текста» для легенды
    painter.setPen(QPen(QColor("#6B7280")))
    painter.setFont(QFont("Segoe UI", 10))
    for index in range(4):
        painter.drawText(QRect(120, 250 + index * 26, 500, 22),
                         Qt.AlignmentFlag.AlignLeft,
                         "строка отчёта " + str(index + 1))
    painter.end()
    return image
def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    install_draw_fonts()
    from clicky_win import draw_pieces as dp
    config = load_config(app_dir() / "config.toml")
    config.ui.animate_pointing = False
    config.ui.draw_sounds = False
    screen = QApplication.primaryScreen()
    width = int(screen.geometry().width())
    height = int(screen.geometry().height())
    image = desktop(width, height)
    overlay = ClickyOverlay(config, pointer_only=True)
    # рисуем тем же кодом, что и в приложении, но на картинке
    prims: list = []
    # 1. рамка на строке поиска (объект остаётся виден)
    frame_prims, _ = dp.frame_mark(120.0, 170.0, 290.0, 45.0, "строка поиска")
    prims += frame_prims
    # 2. обводка кнопки
    ring_prims, _ = dp.ring_mark(430.0, 170.0, 150.0, 45.0, "кнопка")
    prims += ring_prims
    # 3. точка с подписью
    point_prims, _ = dp.point_mark(640.0, 300.0, "здесь цифра")
    prims += point_prims
    # 4. номер шага
    num_prims, _ = dp.num_mark(150.0, 430.0, 1)
    prims += num_prims
    # 5. галочка и крестик
    check, _ = dp.check_mark(210.0, 430.0, color="leaf")
    prims += check
    cross, _ = dp.cross_mark(250.0, 430.0, color="red")
    prims += cross
    # 6. лист с заголовком и клеткой
    paper_prims, _ = dp.paper_card(880.0, 100.0, 370.0, 250.0,
                                   heading="Итоги квартала",
                                   subtitle="по отчёту за 3 месяца", board="grid")
    prims += paper_prims
    # 7. стикер со скотчем
    sticky_prims, _ = dp.sticky_note(900.0, 380.0, "не забыть\nотправить", paper="mint")
    prims += sticky_prims
    # 8. легенда
    legend_prims, _ = dp.legend_row(880.0, 600.0,
                                    [("butter", "рост"), ("mint", "спад"),
                                     ("sky", "план")])
    prims += legend_prims
    # 9. пилюли-вопросы
    ask_prims, _boxes = dp.question_row(560.0, 690.0,
                                        ["как ускорить проверку?",
                                         "что с бюджетом?"])
    prims += ask_prims
    # 9б. куда крутить и куда навести (новые фигуры паритета)
    scroll_prims, _ = dp.scroll_mark(800.0, 700.0, "down")
    prims += scroll_prims
    hover_prims, _ = dp.target_mark(1010.0, 690.0, 150.0, 40.0, "наведи")
    prims += hover_prims
    # 9в. связка слов с блоком и «мордочка» Clicky
    tie_prims, _ = dp.tie_mark(650.0, 655.0, (760.0, 700.0, 120.0, 60.0))
    prims += tie_prims
    cheer_prims, _ = dp.cheer_mark(960.0, 740.0)
    prims += cheer_prims
    # 10. свет гаснет — отдельной картинкой: он затемняет весь экран, и на общей
    # картинке остальные фигуры читались бы «сквозь темноту»
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    origin = QPoint(0, 0)
    for prim in prims:
        overlay._paint_prim(painter, prim, origin, 1.0)
    painter.end()
    out = Path(__file__).resolve().parent.parent / "graphics_parity.png"
    image.save(str(out))
    print(f"готово: {out}  ({image.width()}x{image.height()}, примитивов {len(prims)})")
    # --- отдельно: свет гаснет вокруг блока строк отчёта
    spot_image = desktop(width, height)
    spot = dp.spotlight_mark(110.0, 240.0, 540.0, 120.0, (float(width), float(height)))
    painter = QPainter(spot_image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    for prim in spot:
        overlay._paint_prim(painter, prim, origin, 1.0)
    painter.end()
    out_spot = Path(__file__).resolve().parent.parent / "graphics_spotlight.png"
    spot_image.save(str(out_spot))
    print(f"готово: {out_spot}  ({spot_image.width()}x{spot_image.height()})")
    overlay.close()
    return 0
if __name__ == "__main__":
    raise SystemExit(main())

