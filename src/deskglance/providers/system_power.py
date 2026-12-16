"""Batería del propio portátil, con GetSystemPowerStatus (kernel32.dll), sin librerías.

Windows rellena una estructura SYSTEM_POWER_STATUS con el % de batería, si está enchufado
y si está cargando. Es la misma información que el icono de batería de la barra de tareas.
"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

from deskglance.model import DeviceBattery, ProviderResult

log = logging.getLogger(__name__)


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),         # 0 = batería, 1 = enchufado, 255 = desconocido
        ("BatteryFlag", wintypes.BYTE),          # bits: 8 = cargando, 128 = no hay batería
        ("BatteryLifePercent", wintypes.BYTE),   # 0-100, 255 = desconocido
        ("SystemStatusFlag", wintypes.BYTE),     # 1 = ahorro de batería activo
        ("BatteryLifeTime", wintypes.DWORD),     # segundos restantes (o 0xFFFFFFFF)
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SYSTEM_POWER_STATUS)]
_k32.GetSystemPowerStatus.restype = wintypes.BOOL


def read_batteries() -> list[DeviceBattery]:
    st = SYSTEM_POWER_STATUS()
    if not _k32.GetSystemPowerStatus(ctypes.byref(st)):
        raise ctypes.WinError(ctypes.get_last_error())
    flag = st.BatteryFlag & 0xFF
    ac = st.ACLineStatus & 0xFF
    pct = st.BatteryLifePercent & 0xFF
    if flag & 128 or flag == 255 or pct == 255:
        return []  # sobremesa o estado desconocido: no hay nada que mostrar
    return [DeviceBattery(
        name="Portátil", percent=pct, connected=True, kind="portatil", source="system_power",
        device_id="system", charging=bool(flag & 8),  # enchufado no es cargando (límite de carga de ASUS)
        plugged=None if ac == 255 else ac == 1,
        # Windows calcula el tiempo restante solo descargando; 0xFFFFFFFF = desconocido.
        remaining_s=None if st.BatteryLifeTime in (0xFFFFFFFF, -1) or flag & 8 else st.BatteryLifeTime,
    )]


class SystemPowerProvider:
    name = "system_power"
    interval_s = 30.0

    def poll(self) -> ProviderResult:
        try:
            return ProviderResult(self.name, read_batteries())
        except Exception as exc:  # un provider nunca tumba el panel
            log.exception("system_power falló")
            return ProviderResult(self.name, error=f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    t = time.perf_counter()
    res = SystemPowerProvider().poll()
    print(res.error or "\n".join(f"{d.percent:>3} %  {d.name}{'  cargando' if d.charging else '  enchufado' if d.plugged else '  con batería'}"
                                 for d in res.items) or "Sin batería (¿sobremesa?).")
    print(f"({(time.perf_counter() - t) * 1000:.1f} ms)")
