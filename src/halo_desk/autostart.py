r"""Arranque con Windows: una entrada en la clave Run del usuario (winreg, sin librerías).

HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run guarda los programas que Windows abre al
iniciar sesión *de este usuario*. No necesita administrador y se quita borrando el valor
(también desde Configuración → Aplicaciones → Inicio). Solo se toca el valor "halo-desk".

Ojo (2026-12-14): si este código corre dentro de la app de escritorio de Claude, el registro que
escribe va a una copia privada de la app y Windows no lo ve al iniciar sesión. Para activarlo desde
fuera: `scripts\inicio-windows.ps1` en una terminal normal. El menú del widget sí escribe en el
registro real cuando el widget lo ha lanzado Windows o una terminal normal.
"""
from __future__ import annotations

import sys
import os
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "halo-desk"
LAUNCHER = Path(__file__).resolve().parents[2] / "scripts" / "halo-desk.pyw"


def command() -> str:
    pythonw = Path(sys.executable).with_name("pythonw.exe")  # sin ventana de consola
    return f'"{pythonw}" "{LAUNCHER}"'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            # Basta con que apunte a nuestro lanzador: el script de PowerShell puede escribir la ruta
            # con otras mayúsculas u otro pythonw y seguiría funcionando igual.
            return "halo-desk.pyw" in os.path.normcase(winreg.QueryValueEx(k, VALUE)[0])
    except OSError:
        return False


def set_enabled(enabled: bool, value: str = VALUE) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, value, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, value)
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    print("Arranque con Windows:", "activado" if is_enabled() else "desactivado")
    print("Orden:", command())
