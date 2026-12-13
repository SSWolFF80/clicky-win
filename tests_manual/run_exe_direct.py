"""Прямой запуск exe из pwsh-процесса (без cmd start)."""

import subprocess
import time
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist" / "Clicky"
exe = DIST / "Clicky.exe"
log = DIST / "clicky.log"
if log.exists():
    log.unlink()

print("старт:", time.strftime("%H:%M:%S"))
proc = subprocess.Popen([str(exe), "--selftest"], cwd=str(DIST),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
code = proc.wait(timeout=600)
print(f"готово: {time.strftime('%H:%M:%S')} exit={code}")
text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
for line in text.splitlines():
    if line.startswith(("!", "===")) or "экран" in line or "sapi" in line:
        print("  " + line)
