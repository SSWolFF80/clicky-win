"""Запись рисунка в видео — как «Сохранить рисунок как видео» в оригинале.

В HeyClicky готовый рисунок можно записать в MP4: он проигрывается один раз,
кадр за кадром, и ложится в «Загрузки». Здесь то же самое: берём уже собранный
рисунок (примитивы + шаги) и сами «прокручиваем» его время, снимая кадры в
изображение. Видео собирает ffmpeg, если он есть в системе; иначе остаются PNG —
честный результат, который видно.

Рисование не зависит от живого экрана: `_paint_drawing(painter, origin, age)`
рисует в любой QPainter, поэтому кадр можно снять где угодно.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter


def find_ffmpeg() -> str | None:
    """ffmpeg для сборки MP4: сначала в PATH, потом рядом (portable)."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in ("ffmpeg.exe", "assets/ffmpeg.exe", "bin/ffmpeg.exe"):
        path = Path(candidate)
        if path.is_file():
            return str(path.resolve())
    return None


def scene_frame(overlay, *, age: float, width: int, height: int,
                background: QColor | None = None) -> QImage:
    """Один кадр рисунка на заданном времени (age секунд от начала)."""
    image = QImage(int(width), int(height), QImage.Format.Format_ARGB32)
    image.fill(background or QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    origin = QPointF(0.0, 0.0)
    overlay._paint_drawing(painter, origin, age=age)
    painter.end()
    return image


def scene_duration(overlay) -> float:
    """Сколько длится показ: все шаги + запас, чтобы последний дорисовался."""
    beat_span = max(0.35, float(getattr(overlay, "_sketch_step", 0.45)))
    beats = max(1, int(getattr(overlay, "_drawing_beats", 1)))
    return beats * beat_span + beat_span + 1.2


def record_drawing(overlay, out_path: Path | str, *, fps: int = 30,
                   scale: float = 1.0, background: QColor | None = None,
                   hold_seconds: float = 2.0) -> dict:
    """Записать текущий рисунок в MP4 (или в папку с PNG, если ffmpeg нет).

    Возвращает словарь с результатом: путь, число кадров, размеры, чем собрано.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    box = getattr(overlay, "_sketch_bbox_global", None)
    if box is None or not overlay._drawing:
        return {"ok": False, "reason": "нечего записывать: рисунка нет"}

    pad = 24
    region = QRectF(box.x() - pad, box.y() - pad,
                    box.width() + pad * 2, box.height() + pad * 2)
    width = max(64, int(round(region.width() * scale)))
    height = max(64, int(round(region.height() * scale)))
    width += width % 2            # yuv420 требует чётные стороны
    height += height % 2

    duration = scene_duration(overlay) + max(0.0, hold_seconds)
    total_frames = max(2, int(duration * fps))
    ffmpeg = find_ffmpeg()

    # координаты рисунка переносим в кадр: сдвиг и масштаб делает QTransform
    from PySide6.QtGui import QTransform

    def make_frame(age: float) -> QImage:
        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(background or QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        transform = QTransform()
        transform.scale(scale, scale)
        transform.translate(-region.x(), -region.y())
        painter.setTransform(transform)
        overlay._paint_drawing(painter, QPointF(0.0, 0.0), age=age)
        painter.end()
        return image

    result = {
        "ok": False,
        "frames": 0,
        "width": width,
        "height": height,
        "duration": round(duration, 2),
        "encoder": "none",
    }

    if ffmpeg:
        command = [
            ffmpeg, "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgba",
            "-s", f"{width}x{height}", "-r", str(fps),
            "-i", "-",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out_path),
        ]
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                       stdout=subprocess.DEVNULL,
                                       stderr=subprocess.PIPE)
            written = 0
            for index in range(total_frames):
                age = duration * index / max(1, total_frames - 1)
                image = make_frame(age)
                bits = image.constBits()
                process.stdin.write(bytes(bits))
                written += 1
            process.stdin.close()
            process.wait(timeout=180)
            result.update(ok=out_path.is_file() and out_path.stat().st_size > 1000,
                          frames=written, encoder="ffmpeg/libx264")
            if not result["ok"]:
                result["reason"] = (process.stderr.read() or b"").decode("utf-8", "replace")[:400]
            return result
        except Exception as error:
            result["reason"] = f"ffmpeg не справился: {type(error).__name__}: {error}"

    # ffmpeg нет — пишем кадры в папку, чтобы результат всё равно был виден
    frames_dir = out_path.with_suffix("") if out_path.suffix else out_path
    frames_dir = Path(str(frames_dir) + "_frames")
    frames_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    step = max(1, total_frames // 40)      # не больше 40 PNG
    for index in range(0, total_frames, step):
        age = duration * index / max(1, total_frames - 1)
        make_frame(age).save(str(frames_dir / f"frame_{written:03d}.png"))
        written += 1
    result.update(ok=written > 0, frames=written, encoder="png-frames",
                  path=str(frames_dir),
                  reason="ffmpeg не найден — сохранены кадры PNG")
    return result
