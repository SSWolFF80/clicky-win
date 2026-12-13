"""Проверка Qwen3.8 (vLLM) на 10.10.90.101:8000: модели, текст, зрение, время ответа.

  python tests_manual\probe_qwen38_vllm.py
"""

import base64
import struct
import time
import zlib

import httpx

BASE = "http://10.10.90.101:8000/v1"


def tiny_png(w=64, h=64, rgb=(30, 90, 220)):
    raw = b""
    for _ in range(h):
        raw += b"\x00" + bytes(rgb) * w

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    r = httpx.get(f"{BASE}/models", timeout=10)
    print("== /v1/models:", r.status_code)
    for m in r.json().get("data", []):
        print("   ", m.get("id"), "|", m.get("owned_by"), "|", str(m.get("root"))[:70])

    model = r.json()["data"][0]["id"]
    print(f"\n== модель: {model!r}")

    t0 = time.monotonic()
    r = httpx.post(f"{BASE}/chat/completions", json={
        "model": model,
        "messages": [{"role": "user", "content": "ответь одним словом: столица Франции?"}],
        "max_tokens": 40, "temperature": 0.1}, timeout=180)
    dt = time.monotonic() - t0
    content = ""
    if r.status_code == 200:
        content = (r.json()["choices"][0]["message"].get("content") or "")[:120]
    print(f"== текст: {r.status_code} за {dt:.1f} c -> {content!r}")

    b64 = base64.b64encode(tiny_png()).decode()
    payload = {"model": model, "max_tokens": 40, "temperature": 0.1,
               "messages": [{"role": "user", "content": [
                   {"type": "text", "text": "какого цвета картинка? одно слово"},
                   {"type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"}}]}]}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}/chat/completions", json=payload, timeout=240)
        dt = time.monotonic() - t0
        body = r.text[:300]
        print(f"== зрение: {r.status_code} за {dt:.1f} c -> {body}")
    except Exception as e:
        print(f"== зрение: ОШИБКА {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
