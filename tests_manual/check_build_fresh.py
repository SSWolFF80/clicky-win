"""Проверка: все правки вошли в собранный exe (исходники старее exe)."""
import os
import time

exe = "dist/Clicky/Clicky.exe"
t_exe = os.path.getmtime(exe)
print("exe собран:", time.strftime("%H:%M:%S", time.localtime(t_exe)))
ok = True
for name in ("draw_js.py", "draw_mesh.py", "figure3d.py", "draw_scene.py",
             "prompts.py", "app.py"):
    t = os.path.getmtime(f"clicky_win/{name}")
    included = t <= t_exe
    ok = ok and included
    print(f"{name}: правка {time.strftime('%H:%M:%S', time.localtime(t))}"
          f" — {'в exe' if included else 'НОВЕЕ EXE (проблема!)'}")
print("ИТОГ:", "все правки в exe" if ok else "ПЕРЕСОБРАТЬ")
raise SystemExit(0 if ok else 1)
