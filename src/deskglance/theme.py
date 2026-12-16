"""Tema claro/oscuro que sigue al de Windows.

Windows guarda la preferencia de las aplicaciones en el registro del usuario:
HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize → AppsUseLightTheme (1 = claro).
Aquí solo se *lee* (winreg viene con Python). La app lo consulta cada 30 s y, si cambia, repinta.
"""
from __future__ import annotations

import winreg
from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    card: str                      # fondo de la tarjeta
    border: tuple[int, int, int]   # borde fino que dibuja Windows 11
    track: str                     # aro vacío
    pill: str                      # fondo de las etiquetas flotantes
    txt: str
    sub: str
    edit: str                      # borde en modo mover
    green: str
    yellow: str
    red: str
    blue: str
    purple: str                    # Claude: Opus y el aro de la ventana
    cyan: str                      # Claude: Sonnet


DARK = Palette("oscuro", "#1c1c1e", (58, 58, 60), "#3a3a3c", "#2c2c2e", "#ffffff", "#8e8e93",
               "#0a84ff", "#30d158", "#ffd60a", "#ff453a", "#0a84ff",
               "#bf8cff", "#64d2ff")
# En claro, el amarillo puro no se lee sobre blanco: se usa el naranja de iOS.
LIGHT = Palette("claro", "#ffffff", (209, 209, 214), "#e5e5ea", "#f2f2f7", "#000000", "#6e6e73",
                "#007aff", "#34c759", "#ff9f0a", "#ff3b30", "#007aff",
                "#af52de", "#32ade6")

_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def windows_uses_light() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1
    except OSError:
        return False  # sin dato: oscuro


def current() -> Palette:
    return LIGHT if windows_uses_light() else DARK


if __name__ == "__main__":
    print("Tema de Windows:", current().name)
