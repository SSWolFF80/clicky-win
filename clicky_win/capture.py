"""Захват экранов через mss (аналог CompanionScreenCaptureUtility.swift).

Все экраны, каждый доедет до vision-модели с меткой размеров и номера —
модель возвращает [POINT:x,y] именно в этом пространстве пикселей.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass

import mss
from PIL import Image


@dataclass
class ScreenShot:
    index: int            # номер экрана для модели (1 = основной)
    is_primary: bool
    origin_x: int         # физический левый верхний угол экрана на виртуальном столе, px
    origin_y: int
    width: int            # физические пиксели экрана
    height: int
    capture_width: int    # ширина отправляемого изображения (после сжатия)
    capture_height: int
    jpeg_bytes: bytes

    def describe_for_model(self) -> str:
        focus_note = ", primary focus (курсор здесь)" if self.is_primary else ""
        return f"screen {self.index}, {self.capture_width}x{self.capture_height} px{focus_note}"


def capture_all_screens(max_image_width: int, jpeg_quality: int) -> list[ScreenShot]:
    """Сделать JPEG-снимок каждого монитора; основной экран идёт первым (index=1)."""
    screenshots: list[ScreenShot] = []
    with mss.mss() as sct:
        for monitor in sct.monitors[1:]:  # monitors[0] — это «весь виртуальный стол»
            origin_x, origin_y = monitor["left"], monitor["top"]
            width, height = monitor["width"], monitor["height"]
            if width < 2 or height < 2:
                continue
            primary = origin_x <= 0 <= (origin_x + width) and origin_y <= 0 <= (origin_y + height)

            grab = sct.grab(monitor)
            image = Image.frombytes("RGB", grab.size, grab.bgra, "raw", "BGRX")
            capture_width, capture_height = width, height
            if width > max_image_width:
                capture_height = round(height * max_image_width / width)
                capture_width = max_image_width
                image = image.resize((capture_width, capture_height), Image.LANCZOS)

            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=jpeg_quality)
            screenshots.append(ScreenShot(
                index=0,  # перенумеровываем после сортировки
                is_primary=primary,
                origin_x=origin_x,
                origin_y=origin_y,
                width=width,
                height=height,
                capture_width=capture_width,
                capture_height=capture_height,
                jpeg_bytes=buffer.getvalue(),
            ))

    # Основной экран — первым, чтобы модель считала его «primary focus».
    screenshots.sort(key=lambda shot: (not shot.is_primary, shot.origin_x, shot.origin_y))
    for position, shot in enumerate(screenshots, start=1):
        shot.index = position
    return screenshots


def build_user_content(question_text: str, screenshots: list[ScreenShot]) -> list[dict]:
    """Собрать content user-сообщения в формате OpenAI: текст + подписанные картинки."""
    content_parts: list[dict] = []
    for shot in screenshots:
        content_parts.append({"type": "text", "text": shot.describe_for_model()})
        content_parts.append({
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(shot.jpeg_bytes).decode("ascii")},
        })
    content_parts.append({"type": "text", "text": question_text})
    return content_parts
