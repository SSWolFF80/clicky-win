"""Минималка: BitBlt+mss в venv и в exe-окружении — сравнить."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROBE = r'''
import sys
try:
    import mss
    with mss.mss() as sct:
        img = sct.grab(sct.monitors[1])
        print(f"mss: {img.size}")
except Exception as e:
    print(f"mss FAIL: {e}")
try:
    from PIL import ImageGrab
    im = ImageGrab.grab()
    print(f"PIL: {im.size}")
except Exception as e:
    print(f"PIL FAIL: {e}")
sys.exit(0)
'''

probe = ROOT / "tests_manual" / "_probe_bitblt.py"
probe.write_text(PROBE, encoding="utf-8")

print("--- venv python:")
r1 = subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), "-X", "utf8",
                     str(probe)], capture_output=True, text=True, timeout=60)
print(r1.stdout, r1.stderr[:300])

print("--- exe:")
r2 = subprocess.run([str(ROOT / "dist" / "Clicky" / "Clicky.exe")],
                     capture_output=True, text=True, timeout=60)
print(r2.stdout, r2.stderr[:300])
