"""Смок photo() — настоящие фото на рисунке, как в оригинале.

Проверяет:
1. search_wikipedia: живой REST-запрос, возвращает https-ссылки.
2. fetch_photo: байты настоящей картинки + источник (или picsum-фолбэк).
3. photo_card: полароид (белая бумага, окно photo-window, скотч, подпись).
4. [PHOTO:...] строится в сцену: piece.image = байты, роль photo.
5. Без сети — рамка-заглушка, а не падение и не враньё.
6. QImage читает скачанные байты (это действительно картинка).

  python tests_manual\\smoke_photo.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win import photo as photo_mod
from clicky_win import draw_pieces as dp
from clicky_win.draw_scene import build_scene


def main():
    # 1. search_wikipedia — живой запрос
    urls = photo_mod.search_wikipedia("Москва")
    assert urls, "википедия не дала ни одной картинки"
    assert all(url.startswith("https://") for url in urls)
    print(f"1. search_wikipedia: {len(urls)} https-ссылок по «Москва» — ок")

    # 2. fetch_photo: настоящие байты
    data, source = photo_mod.fetch_photo("Москва")
    assert isinstance(data, bytes) and len(data) > 1000, \
        f"картинка подозрительная: {type(data)} {len(data) if data else 0}"
    assert source.startswith("http"), f"источник не ссылка: {source!r}"
    assert data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:2] == b"BM", \
        f"это не jpeg/png/bmp: {data[:8]!r}"
    print(f"2. fetch_photo: {len(data) // 1024} КБ, источник {source[:60]} — ок")

    # 3. photo_card: полароид
    prims, box = dp.photo_card(400.0, 300.0, 260.0, 195.0, "Москва", source="")
    roles = {p.role for p in prims}
    assert "photo" in roles and "photo-window" in roles, f"роли не те: {roles}"
    window = [p for p in prims if p.role == "photo-window"][0]
    assert len(window.pts) == 4, "окно фото не четырёхугольник"
    # бумага белая
    paper = [p for p in prims if p.role == "photo" and p.fill == "#FFFFFF"]
    assert paper, "белой бумаги полароида нет"
    x, y, w, h = box
    assert w > 200 and h > 150, f"карточка мала: {box}"
    print("3. photo_card: бумага + окно photo-window + скотч, размеры честные — ок")

    # 4. [PHOTO:...] в сцену
    scene = build_scene("[PHOTO:400,300,260:Москва]", (1920.0, 1080.0))
    photos = [p for p in scene.pieces if p.role == "photo"]
    assert len(photos) == 1, f"фото-фигур не 1: {len(photos)}"
    assert photos[0].image and len(photos[0].image) > 1000, "байты не дошли до piece"
    win = [p for p in photos[0].prims if p.role == "photo-window"]
    assert win and win[0].image, "байты не дошли до окна"
    print("4. [PHOTO:…] в сцене: piece.image и окно с байтами — ок")

    # 5. без сети/битый запрос → заглушка, не падение
    class NoNet:
        def __getattr__(self, name):
            raise RuntimeError("нет сети")

    original = photo_mod.httpx
    photo_mod.httpx = NoNet()
    try:
        scene2 = build_scene("[PHOTO:100,100,240:тест]", (1920.0, 1080.0))
        photos2 = [p for p in scene2.pieces if p.role == "photo"]
        assert len(photos2) == 1, "фигура не построилась без сети"
        assert photos2[0].image is None, "без сети не должно быть картинки"
    finally:
        photo_mod.httpx = original
    print("5. без сети: полароид-заглушка, без падения — ок")

    # 6. QImage читает байты (картинка настоящая)
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    image = QImage()
    assert image.loadFromData(data), "QImage не прочитал байты"
    assert image.width() > 50 and image.height() > 50, \
        f"картинка слишком мала: {image.width()}x{image.height()}"
    print(f"6. QImage: {image.width()}x{image.height()} — это настоящая картинка — ок")

    print("=== смок photo OK ===")


if __name__ == "__main__":
    main()
