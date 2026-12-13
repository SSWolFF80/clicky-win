"""photo() — настоящие фото на рисунке, как в оригинальном HeyClicky.

В оригинале photo(url|query) качает картинку (image search хоста) и
рисует её как фото: белая рамка с лёгким наклоном и кусочком скотча —
полароид на страницах наброска. Здесь тот же формат без облака:

1. [PHOTO:x,y,w:запрос] — поиск картинки по запросу.
2. Поиск: локальный провайдер (Wikipedia REST — картинки из статей,
   ключей не надо) + фолбэк на picsum (по seed запроса). Оба честные:
   если сети нет — рисуем рамку-заглушку с подписью, не врём.
3. Отрисовка: photo_card из draw_pieces — белая карточка, скотч,
   наклон; картинка вписывается в карточку.

Всё локально: только HTTP-запросы к открытому API, без ключей и облака.
"""

from __future__ import annotations

import hashlib
import re

import httpx

SEARCH_TIMEOUT = httpx.Timeout(4.0, read=10.0)


class PhotoError(RuntimeError):
    pass


def _cache_key(query: str) -> str:
    return hashlib.sha1(query.encode("utf-8")).hexdigest()[:16]


def search_wikipedia(query: str, limit: int = 4) -> list[str]:
    """Картинки из статей Википедии (REST, без ключей).

    Поиск даёт заголовки статей; у каждого заголовка page/summary даёт
    lead-картинку (thumbnail). Возвращаем прямые https-ссылки.
    """
    try:
        response = httpx.get(
            "https://ru.wikipedia.org/w/rest.php/v1/search/page",
            params={"q": query, "limit": limit},
            headers={"User-Agent": "clicky-local/1.0"},
            timeout=SEARCH_TIMEOUT)
        pages = response.json().get("pages") or []
    except Exception:
        return []
    titles = []
    for page in pages:
        title = str(page.get("title") or "").strip()
        if title:
            titles.append(title)
    urls: list[str] = []
    for title in titles[:limit]:
        try:
            summary = httpx.get(
                f"https://ru.wikipedia.org/api/rest_v1/page/summary/"
                + httpx.QueryParams({"t": title}).get("t", title).replace(" ", "_"),
                headers={"User-Agent": "clicky-local/1.0"},
                timeout=SEARCH_TIMEOUT)
            if summary.status_code != 200:
                continue
            thumb = summary.json().get("thumbnail") or {}
            url = str(thumb.get("source") or "")
            if url.startswith("//"):
                url = "https:" + url
            if url.startswith("https://") and url not in urls:
                urls.append(url)
        except Exception:
            continue
    return urls


def search_picsum(query: str, width: int = 640, height: int = 480) -> str:
    """Фолбэк: детерминированная картинка по seed запроса."""
    seed = re.sub(r"[^0-9A-Za-zа-яА-Я]+", "-", query)[:32] or "clicky"
    return f"https://picsum.photos/seed/{seed}/{width}/{height}"


def download_image(url: str) -> bytes:
    """Скачать байты картинки (jpg/png)."""
    try:
        response = httpx.get(url, headers={"User-Agent": "clicky-local/1.0"},
                             timeout=SEARCH_TIMEOUT, follow_redirects=True)
        if response.status_code != 200:
            raise PhotoError(f"HTTP {response.status_code}")
        data = response.content
        if len(data) < 1000:
            raise PhotoError("картинка подозрительно маленькая")
        return data
    except httpx.HTTPError as error:
        raise PhotoError(f"не скачал: {error.__class__.__name__}") from error


def fetch_photo(query: str) -> tuple[bytes, str]:
    """Байты картинки + источник. Wikipedia → picsum-фолбэк.

    Возвращает (данные, источник). Если сети нет — PhotoError: рисунок
    покажет рамку-заглушку вместо вранья.
    """
    query = (query or "").strip()
    if not query:
        raise PhotoError("пустой запрос")
    for url in search_wikipedia(query):
        try:
            return download_image(url), url
        except PhotoError:
            continue
    # фолбэк: picsum (детерминированный по seed, всегда жив)
    fallback = search_picsum(query)
    return download_image(fallback), fallback


# ---------------------------------------------------------------- отрисовка

def photo_piece(x: float, y: float, w: float, query: str,
                ink: str = "#30333A") -> tuple[list, tuple, bytes | None]:
    """Карточка-полароид с картинкой по запросу.

    Возвращает (примитивы, box, bytes|None): bytes = картинка, если
    скачалась (app вписывает её в карточку); None — рамка-заглушка.
    """
    from . import draw_pieces as dp

    data: bytes | None
    source = ""
    try:
        data, source = fetch_photo(query)
    except (PhotoError, Exception):
        data = None
        source = ""

    height = w * 0.75
    prims, box = dp.photo_card(x, y, w, height, query, source=source,
                               color=ink)
    return prims, box, data
