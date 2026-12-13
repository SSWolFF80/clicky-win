"""Мини-3D для скетч-слоя (эмуляция three.js-сцены на QPainter).

Рисунки модели живут не «плоским слоем», а на объёмной сцене: плоскость экрана
ставится в камеру с перспективой, сцена медленно «дышит» (yaw/pitch/bob) и даёт
параллакс от курсора — как оригинальная three.js-рисовалка, где набросок
прилипает к сцене и слегка поворачивается/парит. Когда повороты ~0, проекция
становится тождественной (sx=x, sy=y) — то есть без анимации это ровно обычный
2D-слой. Всё считается на CPU, без WebGL.
"""

from __future__ import annotations

import math


class Scene3D:
    """Перспективная проекция плоскости сцены (центр cx,cy) с лёгким движением камеры."""

    def __init__(self, cx: float, cy: float, depth: float = 1500.0):
        self.cx = cx
        self.cy = cy
        self.D = depth              # расстояние камеры; глубже = слабее перспектива
        self.f = depth              # фокусное => s ≈ 1 «в лоб»
        self.yaw = 0.0
        self.pitch = 0.0
        self.bob = 0.0
        self.zoom = 1.0             # ручной зум сцены (колесо мыши)

    def project(self, x: float, y: float, z: float = 0.0):
        """Точка сцены (x,y на плоскости + z к зрителю) -> (sx, sy, масштаб) на экране."""
        X = x - self.cx
        Y = y - self.cy
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        Yr = Y * cp - z * sp
        Zr = Y * sp + z * cp
        Xr = X
        cy_, sy_ = math.cos(self.yaw), math.sin(self.yaw)
        Xw = Xr * cy_ + Zr * sy_
        Zw = -Xr * sy_ + Zr * cy_
        denom = self.D - Zw
        if denom < 40.0:            # почти у камеры — не даём разорваться
            denom = 40.0
        s = self.f / denom
        if s < 0.5:
            s = 0.5
        elif s > 2.0:
            s = 2.0
        z = self.zoom
        return self.cx + Xw * s * z, self.cy + Yr * s * z + self.bob, s * z

    @classmethod
    def breathing(cls, cx, cy, elapsed: float, parallax_x: float, parallax_y: float,
                  depth: float = 1500.0) -> "Scene3D":
        """Камера «дышит»: медленный yaw/pitch + bob + параллакс от курсора (0..1).

        Углы маленькие (±≈6°), чтобы набросок оставался там же, где задуман,
        но ощущался объёмным.
        """
        scene = cls(cx, cy, depth)
        yaw = 0.09 * math.sin(elapsed * 0.5) + (parallax_x - 0.5) * 0.16
        pitch = 0.06 * math.sin(elapsed * 0.37 + 1.0) + (parallax_y - 0.5) * 0.10
        scene.yaw = max(-0.16, min(0.16, yaw))
        scene.pitch = max(-0.12, min(0.12, pitch))
        scene.bob = math.sin(elapsed * 1.1) * 5.0
        return scene
