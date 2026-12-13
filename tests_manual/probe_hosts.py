import httpx

for host in ("10.10.90.101", "10.10.90.102"):
    url = f"http://{host}:11434/v1/models"
    try:
        r = httpx.get(url, timeout=6)
        ids = [m["id"] for m in r.json().get("data", [])]
        print(f"== {host} status={r.status_code} моделей={len(ids)}")
        for i in ids:
            print("   ", i)
    except Exception as e:
        print(f"== {host} ОШИБКА {type(e).__name__}: {e}")
