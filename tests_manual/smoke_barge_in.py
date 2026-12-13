"""Доказательство детектора перебивания голоса (barge-in) — чисто, без микрофона.

Кормим BargeInDetector синтетическими уровнями и проверяем ЧЕСТНУЮ семантику:

  A) голос Clicky из колонок (непрерывный уровень без паузы) — НЕ перебивает сам себя;
  B) пользователь заговорил ПОСЛЕ паузы тишины — перебивает;
  C) пользователь КРИЧНО перекрывает речь (сразу громко) — перебивает даже без паузы;
  D) тихой фоновый шум — никогда не перебивает;
  E) сработал один раз — больше не срабатывает; reset() снова готов.

  python tests_manual/smoke_barge_in.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clicky_win.speech.barge_in import BargeInDetector

DT = 32.0  # мс на один отсчёт (512 выборкa @ 16 кГц)


def make():
    return BargeInDetector(level=0.035, on_ms=220.0, quiet_level=0.02,
                           quiet_ms=180.0, lead_in_ms=350.0, strong_level=0.09)


def run(detector, levels, dt=DT):
    """Прогнать список уровней; вернуть True, если детектор сработал хоть раз."""
    fired = False
    for lvl in levels:
        if detector.feed(lvl, dt):
            fired = True
    return fired


def main() -> int:
    fails: list[str] = []

    def check(label: str, cond: bool) -> None:
        print(("ok   " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    # A) непрерывный голос Clicky из колонок: 0.05 (>level, <strong) без паузы — не трогает
    det = make()
    a_fired = run(det, [0.05] * 120)          # ~3840 мс подряд
    check("A: свой голос из колонок НЕ перебивает сам себя", not a_fired)
    check("A: тихая пауза не накоплена => нет ложного срабатывания", not det.fired)

    # B) сначала тишина (после lead_in), потом речь 0.06 дольше on_ms — перебивает
    det = make()
    levels_b = [0.005] * 25                    # 800 мс тишины (покрывает lead_in+quiet)
    levels_b += [0.06] * 12                     # ~384 мс речи > on_ms
    check("B: речь ПОСЛЕ паузы тишины перебивает", run(det, levels_b))

    # C) сразу громко (0.12 >= strong) — перебивает даже без паузы (перекрываем колонки)
    det = make()
    levels_c = [0.05] * 20                     # Clicky говорит (0.05, не strong)
    levels_c += [0.12] * 12                     # пользователь перекрыл громко
    check("C: громкий голос ПОВЕРХ речи перебивает без паузы", run(det, levels_c))

    # D) фоновый шум 0.01 (<level, >quiet) — никогда
    det = make()
    check("D: тихий фоновый шум никогда не перебивает",
          not run(det, [0.01] * 200))

    # E) сработал один раз — повторных срабатываний нет; reset() снова вооружает
    det = make()
    fired_flags = [det.feed(0.005, DT) for _ in range(25)]
    fired_flags += [det.feed(0.06, DT) for _ in range(12)]
    check("E: ровно одно срабатывание за речь", sum(1 for f in fired_flags if f) == 1)
    det.reset()
    check("E: reset() снимает флаг", not det.fired)
    again = run(det, [0.005] * 25 + [0.06] * 12)
    check("E: после reset() снова перебивает", again)

    # F) слишком короткая речь (< on_ms) — не перебивает (защита от кашля/щелчка)
    det = make()
    check("F: речь короче on_ms не перебивает",
          not run(det, [0.005] * 25 + [0.06] * 3))   # 96 мс речи < 220

    print("SMOKE BARGE-IN:", "PASS" if not fails else f"FAIL {fails}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
