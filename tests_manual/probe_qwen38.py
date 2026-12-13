"""Проверка: где живёт Qwen3.8-27B, и умеет ли он смотреть картинки (vision).

Для Clicky это критично: он шлёт скриншот экрана в запросе. Если модель
текстовая, «что на экране» работать не будет.

  python tests_manual\probe_qwen38.py
"""

import base64
import struct
import zlib

import httpx


def tiny_png(w=32, h=32, rgb=(220, 30, 30)):
    """Собрать маленький PNG вручную (без Pillow): сплошной прямоугольник."""
    raw = b""
    for _ in range(h):
        raw += b"\x00" + bytes(rgb) * w

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


PNG_B64 = base64.b64encode(tiny_png()).decode()

MODELS = ["hf.co/unsloth/Qwen3.8-27B-GGUF:Q8_0", "qwen2.5vl:7b"]


def post(host, model, content, timeout=180):
    payload = {"model": model, "messages": [{"role": "user", "content": content}],
               "stream": False, "max_tokens": 60, "temperature": 0.1}
    r = httpx.post(f"http://{host}:11434/v1/chat/completions", json=payload,
                   timeout=timeout)
    return r.status_code, r.text[:400]


def main():
    # 1) какие порты открыты на .101
    print("== порты на 10.10.90.101")
    for port in (11434, 8000, 1234, 8080, 5000):
        try:
            with httpx.Client(timeout=2.0) as c:
                c.get(f"http://10.10.90.101:{port}/")
            print(f"   {port}: открыт")
        except Exception as e:
            print(f"   {port}: {type(e).__name__}")

    host = "10.10.90.102"
    for model in MODELS:
        print(f"\n== модель {model!r} на {host}")
        code, text = post(host, model, "скажи одно слово: привет")
        print(f"   текст: status={code} -> {text[:160]}")

        content = [
            {"type": "text", "text": "какого цвета картинка? ответь одним словом"},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{PNG_B64}"}},
        ]
        try:
            code, text = post(host, model, content, timeout=240)
            print(f"   зрение: status={code} -> {text[:220]}")
        except Exception as e:
            print(f"   зрение: ОШИБКА {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
