"""Tipos comunes entre providers (fuentes de datos) y tiles (visuales).

La idea: cada provider traduce su fuente (PnP, HID++, ...) a estas fichas, y la UI
solo conoce las fichas. Así un tile de batería no sabe ni le importa de dónde sale el %.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class DeviceBattery:
    """La batería de un dispositivo en un momento dado."""

    name: str                 # nombre para mostrar ("Nothing Ear (a)")
    percent: int | None       # 0-100, o None si no se sabe
    connected: bool | None    # None = la fuente no lo dice
    kind: str                 # "audio", "teclado", "raton", "telefono", "ordenador", "desconocido"...
    source: str               # qué provider lo ha leído ("bt_pnp", "logitech_hidpp"...)
    device_id: str            # identificador estable, para no duplicar entre lecturas
    charging: bool | None = None  # None = la fuente no lo dice
    plugged: bool | None = None   # enchufado a la red (solo el portátil); enchufado no siempre es cargando
    estimated: bool = False       # True si el % se calcula (p. ej. a partir del voltaje)
    remaining_s: float | None = None  # tiempo restante si la fuente lo da (Windows, en el portátil)


@dataclass
class ProviderResult:
    """Lo que devuelve un provider en cada sondeo. Nunca una excepción: si falla, `error`."""

    provider: str
    items: list[DeviceBattery] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)  # para providers que no son de batería (CPU, RAM...)
    error: str | None = None
    timestamp: float = field(default_factory=time.time)


class Provider(Protocol):
    name: str
    interval_s: float

    def poll(self) -> ProviderResult: ...
