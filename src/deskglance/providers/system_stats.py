"""Telemetría del PC: CPU, RAM, disco y red, con la API de Windows (sin psutil).

Cómo se mide cada cosa
----------------------
- **CPU:** GetSystemTimes da el tiempo acumulado (en unidades de 100 ns) que todos los núcleos han
  pasado ociosos, en modo núcleo y en modo usuario. El tiempo "kernel" ya incluye el ocioso. Entre
  dos lecturas: uso = 1 − Δocioso / (Δkernel + Δusuario). Por eso la primera lectura se hace al crear
  el provider: un % de CPU siempre es una diferencia entre dos instantes.
- **RAM:** GlobalMemoryStatusEx da memoria total, libre y el % de uso que calcula Windows.
- **Disco:** GetDiskFreeSpaceExW de C:\\ (total y libre).
- **Red:** GetBestInterface pregunta a la tabla de rutas qué adaptador se usaría para salir a
  Internet (es una consulta local: no se envía nada). GetIfEntry2 da los bytes recibidos y enviados
  de ese adaptador desde que arrancó; la velocidad es Δbytes / Δtiempo.
"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

from deskglance.i18n import dec
from deskglance.model import ProviderResult
from deskglance.winapi import GUID

log = logging.getLogger(__name__)


class FILETIME(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

    def value(self) -> int:
        return (self.high << 32) | self.low


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class MIB_IF_ROW2(ctypes.Structure):
    """Fila de la tabla de interfaces de red (netioapi.h). Debe medir 1352 bytes."""
    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64), ("InterfaceIndex", wintypes.ULONG), ("InterfaceGuid", GUID),
        ("Alias", wintypes.WCHAR * 257), ("Description", wintypes.WCHAR * 257),
        ("PhysicalAddressLength", wintypes.ULONG), ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32), ("Mtu", wintypes.ULONG), ("Type", wintypes.ULONG),
        ("TunnelType", ctypes.c_int), ("MediaType", ctypes.c_int), ("PhysicalMediumType", ctypes.c_int),
        ("AccessType", ctypes.c_int), ("DirectionType", ctypes.c_int),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte), ("OperStatus", ctypes.c_int),
        ("AdminStatus", ctypes.c_int), ("MediaConnectState", ctypes.c_int), ("NetworkGuid", GUID),
        ("ConnectionType", ctypes.c_int), ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64), ("InOctets", ctypes.c_uint64),
        ("InUcastPkts", ctypes.c_uint64), ("InNUcastPkts", ctypes.c_uint64), ("InDiscards", ctypes.c_uint64),
        ("InErrors", ctypes.c_uint64), ("InUnknownProtos", ctypes.c_uint64),
        ("InUcastOctets", ctypes.c_uint64), ("InMulticastOctets", ctypes.c_uint64),
        ("InBroadcastOctets", ctypes.c_uint64), ("OutOctets", ctypes.c_uint64),
        ("OutUcastPkts", ctypes.c_uint64), ("OutNUcastPkts", ctypes.c_uint64),
        ("OutDiscards", ctypes.c_uint64), ("OutErrors", ctypes.c_uint64),
        ("OutUcastOctets", ctypes.c_uint64), ("OutMulticastOctets", ctypes.c_uint64),
        ("OutBroadcastOctets", ctypes.c_uint64), ("OutQLen", ctypes.c_uint64),
    ]


assert ctypes.sizeof(MIB_IF_ROW2) == 1352, "MIB_IF_ROW2 mal declarada"

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.GetSystemTimes.argtypes = [ctypes.POINTER(FILETIME)] * 3
_k32.GetSystemTimes.restype = wintypes.BOOL
_k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
_k32.GlobalMemoryStatusEx.restype = wintypes.BOOL
_k32.GetDiskFreeSpaceExW.argtypes = [wintypes.LPCWSTR] + [ctypes.POINTER(ctypes.c_ulonglong)] * 3
_k32.GetDiskFreeSpaceExW.restype = wintypes.BOOL
_ip = ctypes.WinDLL("iphlpapi", use_last_error=True)
_ip.GetBestInterface.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_ip.GetBestInterface.restype = wintypes.DWORD
_ip.GetIfEntry2.argtypes = [ctypes.POINTER(MIB_IF_ROW2)]
_ip.GetIfEntry2.restype = wintypes.DWORD

# 8.8.8.8 como DWORD en orden de red; solo sirve para preguntar a la tabla de rutas local.
_PROBE_ADDR = int.from_bytes(bytes([8, 8, 8, 8]), "little")
IF_TYPE_ETHERNET, IF_TYPE_WIFI = 6, 71


def _cpu_times() -> tuple[int, int]:
    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    return idle.value(), kernel.value() + user.value()


def _net_counters() -> tuple[int, int, str, int] | None:
    idx = wintypes.DWORD()
    if _ip.GetBestInterface(_PROBE_ADDR, ctypes.byref(idx)) != 0:
        return None  # sin red
    row = MIB_IF_ROW2()
    row.InterfaceIndex = idx.value
    if _ip.GetIfEntry2(ctypes.byref(row)) != 0:
        return None
    return row.InOctets, row.OutOctets, row.Alias, row.Type


class SystemStatsProvider:
    name = "system_stats"
    interval_s = 2.0

    def __init__(self, drive: str = "C:\\"):
        self.drive = drive
        self._cpu_prev = _cpu_times()
        self._net_prev: tuple[float, int, int] | None = None
        net = _net_counters()
        if net:
            self._net_prev = (time.monotonic(), net[0], net[1])

    def _read(self) -> dict:
        m: dict = {}
        idle, total = _cpu_times()
        d_idle, d_total = idle - self._cpu_prev[0], total - self._cpu_prev[1]
        self._cpu_prev = (idle, total)
        m["cpu"] = round(100 * (1 - d_idle / d_total)) if d_total > 0 else 0

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(mem)
        if _k32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            m["ram"] = mem.dwMemoryLoad
            m["ram_used_gb"] = (mem.ullTotalPhys - mem.ullAvailPhys) / 2**30
            m["ram_total_gb"] = mem.ullTotalPhys / 2**30

        free, total_b, total_free = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if _k32.GetDiskFreeSpaceExW(self.drive, ctypes.byref(free), ctypes.byref(total_b), ctypes.byref(total_free)):
            m["disk"] = round(100 * (1 - total_free.value / total_b.value)) if total_b.value else 0
            m["disk_free_gb"] = total_free.value / 2**30
            m["disk_total_gb"] = total_b.value / 2**30
            m["disk_name"] = self.drive.rstrip("\\")

        net = _net_counters()
        now = time.monotonic()
        if net:
            rx, tx, alias, if_type = net
            m["net_name"] = alias
            m["net_kind"] = "wifi" if if_type == IF_TYPE_WIFI else "ethernet" if if_type == IF_TYPE_ETHERNET else "otra"
            if self._net_prev and now > self._net_prev[0]:
                dt = now - self._net_prev[0]
                # Si cambia de adaptador, los contadores no son comparables: max(0, ...) evita negativos.
                m["net_down"] = max(0, rx - self._net_prev[1]) / dt
                m["net_up"] = max(0, tx - self._net_prev[2]) / dt
            self._net_prev = (now, rx, tx)
        else:
            self._net_prev = None
        return m

    def poll(self) -> ProviderResult:
        try:
            return ProviderResult(self.name, metrics=self._read())
        except Exception as exc:  # un provider nunca tumba el panel
            log.exception("system_stats falló")
            return ProviderResult(self.name, error=f"{type(exc).__name__}: {exc}")


def format_rate(bytes_per_s: float) -> str:
    if bytes_per_s < 1000:
        return f"{bytes_per_s:.0f} B/s"
    if bytes_per_s < 1_000_000:
        return f"{bytes_per_s / 1000:.0f} kB/s"
    return dec(f"{bytes_per_s / 1_000_000:.1f} MB/s")


if __name__ == "__main__":
    p = SystemStatsProvider()
    for _ in range(3):
        time.sleep(1)
        t = time.perf_counter()
        r = p.poll()
        ms = (time.perf_counter() - t) * 1000
        m = r.metrics
        print(r.error or f"CPU {m['cpu']} % | RAM {m['ram']} % ({m['ram_used_gb']:.1f}/{m['ram_total_gb']:.1f} GB) | "
              f"{m['disk_name']} {m['disk']} % ({m['disk_free_gb']:.0f} GB libres) | "
              f"{m.get('net_name')} ↓ {format_rate(m.get('net_down', 0))} ↑ {format_rate(m.get('net_up', 0))}"
              f"  ({ms:.1f} ms)")
