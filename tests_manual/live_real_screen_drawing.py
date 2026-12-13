"""Сквозная проверка на РЕАЛЬНОМ экране: снимок → модель → рамка → пиксели.

Все предыдущие тесты подставляли координаты, посчитанные нами. Здесь всё
по-настоящему: снимок настоящего рабочего стола уходит модели Qwen, она отвечает
своими координатами, а мы проверяем, легла ли рамка на объект — измеряя пиксели
на самом снимке.

Печатает промах «как было» (сырые координаты модели) и «как стало» (после
пересчёта), и сохраняет картинку-доказательство.

  python tests_manual\live_real_screen_drawing.py
"""

import io
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

from clicky_win.app_paths import app_dir
from clicky_win.capture import build_user_content, capture_all_screens
from clicky_win.config import load_config
from clicky_win.coords import DrawingSpace, prims_extent
from clicky_win.draw_scene import build_scene
from clicky_win.llm_client import LocalChatClient, build_messages
from clicky_win.prompts import SYSTEM_PROMPT

QUESTION = ("Выдели на экране РОВНО ОДИН самый заметный элемент интерфейса "
            "(кнопку, строку поиска или крупную панель) рамкой точно по его "
            "границам. Координаты — в пикселях этого изображения.")

OUT = Path(__file__).resolve().parent / "out"


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    config = load_config(app_dir() / "config.toml")

    try:
        screens = capture_all_screens(config.vision.max_image_width,
                                      config.vision.jpeg_quality)
    except Exception as error:
        print(f"снимок экрана не удался: {error}")
        print("LIVE REAL SCREEN DRAWING: SKIP (снимок недоступен)")
        return 0
    if not screens:
        print("LIVE REAL SCREEN DRAWING: SKIP (нет экранов)")
        return 0

    shot = screens[0]
    print(f"снимок: {shot.capture_width}x{shot.capture_height} "
          f"(экран {shot.width}x{shot.height} физических, "
          f"origin={shot.origin_x},{shot.origin_y})")
    squeeze = shot.width / shot.capture_width if shot.capture_width else 1.0
    print(f"сжатие снимка: экран больше снимка в {squeeze:.3f} раза")
    if abs(squeeze - 1.0) < 0.01:
        print("   внимание: снимок не сжат — разница пространств не проявится")

    client = LocalChatClient(config)
    try:
        model = client.resolve_model()
    except Exception as error:
        print(f"модель недоступна: {error}")
        print("LIVE REAL SCREEN DRAWING: SKIP (нет модели)")
        return 0
    print(f"модель: {model}")

    user_content = build_user_content(QUESTION, screens)
    messages = build_messages(SYSTEM_PROMPT, [], user_content)

    started = time.monotonic()
    try:
        bucket: list[str] = []
        for delta in client.stream_chat(messages, model):
            bucket.append(delta)
        answer = "".join(bucket)
    except Exception as error:
        print(f"модель не ответила: {error}")
        print("LIVE REAL SCREEN DRAWING: SKIP (нет ответа)")
        return 0
    print(f"ответ за {time.monotonic() - started:.1f} c, {len(answer)} символов")
    print("--- начало ответа ---")
    print(answer[:600])
    print("--- конец ---")

    scene = build_scene(answer, (float(shot.capture_width), float(shot.capture_height)))
    prims_all = scene.all_prims()
    if not prims_all:
        print("модель не дала фигур — проверять нечего")
        print("LIVE REAL SCREEN DRAWING: SKIP (нет фигур в ответе)")
        return 0
    roles = sorted({getattr(prim, "role", "?") for prim, _ in prims_all})
    print(f"\nфигур={len(scene.pieces)} примитивов={len(prims_all)} "
          f"шагов={scene.beats} роли={roles}")

    space = DrawingSpace.for_screenshots(screens)
    adapted = space.adapt_to(prims_all)
    mapped = adapted.map_prims(prims_all)

    def bbox(prim_list):
        xs = [p[0] for _prim, _b in prim_list for p in _prim.pts]
        ys = [p[1] for _prim, _b in prim_list for p in _prim.pts]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else None

    old_box = bbox(prims_all)
    # замеряем ТОЛЬКО контур выделения: подпись стоит НАД ним и сдвинула бы
    # bbox. Выделением считаем любую рамочную фигуру (frame/ring/target/
    # rect/highlight) — модель выбирает любую из них
    frame_prims = [(prim, b) for prim, b in mapped
                   if getattr(prim, "role", "") in
                   ("frame", "ring", "target", "highlight")]
    if not frame_prims:
        print("модель не дала рамочных фигур (frame/ring/target)")
        print("LIVE REAL SCREEN DRAWING: SKIP (нет выделения в ответе)")
        return 0
    new_box = bbox(frame_prims)
    print(f"\n«как было» (сырые координаты модели, они же логические): "
          f"{old_box[0]:.0f},{old_box[1]:.0f}..{old_box[2]:.0f},{old_box[3]:.0f}")
    print(f"«как стало» (после пересчёта, только рамка):            "
          f"{new_box[0]:.0f},{new_box[1]:.0f}..{new_box[2]:.0f},{new_box[3]:.0f}")

    from PIL import Image
    import numpy as np

    image = Image.open(io.BytesIO(shot.jpeg_bytes)).convert("RGB")
    width, height = image.size
    data = np.array(image).astype(int)

    # логические координаты оверлея обратно в пиксели снимка:
    # сначала логические → физические (это делает Qt-пересчёт), затем
    # физические → снимок. Путать эти шаги нельзя — получится сдвиг.
    from clicky_win.coords import logical_to_physical

    def to_capture(x, y):
        physical = logical_to_physical(x, y)
        if physical is None:
            return x, y
        return ((physical.x() - shot.origin_x) * shot.capture_width / shot.width,
                (physical.y() - shot.origin_y) * shot.capture_height / shot.height)

    fails: list[str] = []

    def check(label, cond, extra=""):
        print(("ok   " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))
        if not cond:
            fails.append(label)

    new_left, new_top = to_capture(new_box[0], new_box[1])
    new_right, new_bottom = to_capture(new_box[2], new_box[3])
    old_left, old_top = to_capture(old_box[0], old_box[1])
    print(f"\n«как стало» на снимке: {new_left:.0f},{new_top:.0f}.."
          f"{new_right:.0f},{new_bottom:.0f} (снимок {width}x{height})")
    print(f"«как было» на снимке:  {old_left:.0f},{old_top:.0f} "
          f"(промах {abs(old_left - new_left):.0f} px по снимку)")

    check("рамка внутри снимка",
          0 <= new_left and 0 <= new_top
          and new_right <= width + 2 and new_bottom <= height + 2,
          f"право={new_right:.0f} низ={new_bottom:.0f}")

    def patch(x0, y0, x1, y1):
        left, top = max(0, int(x0)), max(0, int(y0))
        right, bottom = min(width, int(x1)), min(height, int(y1))
        if right - left < 6 or bottom - top < 6:
            return None
        area = data[top:bottom, left:right]
        return {"std": float(area.std()), "mean": float(area.mean()),
                "w": right - left, "h": bottom - top}

    inside = patch(new_left, new_top, new_right, new_bottom)
    whole_std = float(data.std())
    print(f"\nвесь снимок: разброс={whole_std:.1f} яркость={data.mean():.1f}")
    if inside:
        print(f"внутри «как стало»: разброс={inside['std']:.1f} "
              f"яркость={inside['mean']:.1f} область={inside['w']}x{inside['h']}")
        check("внутри новой рамки есть содержимое, а не пустота",
              inside["std"] > 2.0)
        share = 100.0 * inside["w"] * inside["h"] / (width * height)
        check("рамка выделила объект, а не весь экран",
              share < 90.0, f"{share:.0f}% снимка")
    else:
        check("рамка ненулевого размера", False, "выродилась")

    offset = max(abs(new_box[0] - old_box[0]), abs(new_box[1] - old_box[1]),
                 abs(new_box[2] - old_box[2]), abs(new_box[3] - old_box[3]))
    print(f"\nсдвиг «как было» → «как стало»: {offset:.0f} логических px "
          f"(во столько промахивался прежний код)")
    check("пересчёт реально меняет положение",
          offset > 5.0 or abs(squeeze - 1.0) < 0.01, f"{offset:.1f} px")

    # картинка-доказательство: настоящий снимок + обе рамки
    proof = QImage.fromData(shot.jpeg_bytes)
    painter = QPainter(proof)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#3380FF"), 4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(new_left, new_top,
                            new_right - new_left, new_bottom - new_top))
    painter.setPen(QPen(QColor("#E01E8C"), 2, Qt.PenStyle.DashLine))
    old_right, old_bottom = to_capture(old_box[2], old_box[3])
    painter.drawRect(QRectF(old_left, old_top,
                            old_right - old_left, old_bottom - old_top))
    painter.end()
    OUT.mkdir(exist_ok=True)
    path = OUT / "real_screen_proof.png"
    proof.save(str(path))
    print(f"\nкартинка: {path}")
    print("   синяя сплошная — как стало, малиновый пунктир — как было")

    print("\nLIVE REAL SCREEN DRAWING:",
          "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
