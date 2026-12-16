"""Anillos de batería suavizados (antialiasing), calculados píxel a píxel con Python puro.

Por qué: el lienzo de tkinter dibuja los arcos sin suavizar (bordes en escalera). En vez de añadir
una librería gráfica, calculamos nosotros la imagen: para cada píxel medimos su distancia al centro
del trazo del anillo y, según lo cerca que esté del borde, mezclamos el color del trazo con el del
fondo. Un píxel a medio camino del borde queda a medio color: eso es el antialiasing.

- El aro de fondo (gris) es un anillo completo.
- El arco de carga va en sentido horario desde las 12, con extremos redondeados como en iOS:
  fuera del arco, la distancia se mide al centro de cada extremo (un "círculo" en cada punta).
Una imagen de 60x60 son 3.600 píxeles: unos milisegundos, y se cachea por (%, color, tamaño).
"""
from __future__ import annotations

import math
import tkinter as tk
from functools import lru_cache


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a, b, t: float):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


@lru_cache(maxsize=256)  # batería + CPU/RAM/disco: muchos % distintos
def ring_pixels(size: int, thick: float, percent: int, color: str, track: str, bg: str) -> str:
    """Devuelve los píxeles en el formato que acepta PhotoImage.put: '{#rrggbb ...} {...}'."""
    bgc, trc, fgc = _rgb(bg), _rgb(track), _rgb(color)
    c = (size - 1) / 2
    rmid = (size - thick) / 2 - 0.5
    half = thick / 2
    end = max(0.0, min(percent, 100)) / 100 * 2 * math.pi
    sx, sy = c, c - rmid                                         # extremo inicial (las 12)
    ex, ey = c + rmid * math.sin(end), c - rmid * math.cos(end)  # extremo final
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            dx, dy = x - c, y - c
            d_ring = abs(math.hypot(dx, dy) - rmid)
            cov_track = min(1.0, max(0.0, half - d_ring + 0.5))
            if percent >= 100:
                d_arc = d_ring
            elif percent <= 0:
                d_arc = math.inf
            else:
                a = math.atan2(dx, -dy) % (2 * math.pi)  # ángulo horario desde las 12
                d_arc = d_ring if a <= end else min(math.hypot(x - sx, y - sy), math.hypot(x - ex, y - ey))
            cov_arc = min(1.0, max(0.0, half - d_arc + 0.5))
            col = _mix(_mix(bgc, trc, cov_track), fgc, cov_arc)
            row.append("#%02x%02x%02x" % (round(col[0]), round(col[1]), round(col[2])))
        rows.append("{" + " ".join(row) + "}")
    return " ".join(rows)


def ring_image(master: tk.Misc, size: int, thick: float, percent: int, color: str,
               track: str, bg: str) -> tk.PhotoImage:
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(ring_pixels(size, thick, percent, color, track, bg))
    return img
