"""Batería de dispositivos Bluetooth leída de las propiedades PnP de Windows.

Cómo funciona, capa a capa
--------------------------
1. Cuando un dispositivo Bluetooth informa de su batería (BLE con el servicio 0x180F, o un
   cascos por el perfil manos libres HFP), el driver de Windows la guarda como una *propiedad*
   del nodo del dispositivo en el Administrador de dispositivos. Es lo que ves en Configuración.
2. Una propiedad se identifica con un DEVPROPKEY = un GUID (la "familia") + un número (pid).
   La de batería es {104EA319-6EE2-4701-BD47-8DDBF425BBE5}, pid 2, y su valor es un byte (0-100).
3. SetupAPI (setupapi.dll) es la API de Windows para recorrer dispositivos y leer sus propiedades.
   Es lo que usa por debajo `Get-PnpDeviceProperty`; aquí la llamamos directamente con `ctypes`,
   sin lanzar PowerShell: unos milisegundos en vez de > 20 s.
4. La batería no siempre está en el nodo "principal": en unos cascos clásicos está en el nodo
   "Hands-Free AG" (clase System). Por eso recorremos todas las clases y agrupamos por la
   dirección Bluetooth (MAC) que aparece en el InstanceId de cada nodo.
5. Windows no borra el % al desconectar: leemos también "conectado" para no dar un dato viejo
   por bueno.
"""
from __future__ import annotations

import ctypes
import logging
import re
import sys
from ctypes import wintypes
from dataclasses import dataclass

from deskglance.model import DeviceBattery, ProviderResult
from deskglance.winapi import (
    DIGCF_ALLCLASSES, DIGCF_PRESENT, ERROR_INSUFFICIENT_BUFFER, ERROR_NO_MORE_ITEMS,
    INVALID_HANDLE_VALUE, SP_DEVINFO_DATA, DEVPROPKEY, devpropkey as _key,
    SetupDiDestroyDeviceInfoList as _SetupDiDestroyDeviceInfoList,
    SetupDiEnumDeviceInfo as _SetupDiEnumDeviceInfo,
    SetupDiGetClassDevsW as _SetupDiGetClassDevsW,
    SetupDiGetDevicePropertyW as _SetupDiGetDevicePropertyW,
)

log = logging.getLogger(__name__)

# Propiedades que leemos (GUID + pid), sacadas de devpkey.h y de la documentación de Bluetooth.
KEY_BATTERY = _key("104EA319-6EE2-4701-BD47-8DDBF425BBE5", 2)       # byte 0-100
KEY_CONNECTED = _key("83DA6326-97A6-4088-9453-A1923F573B29", 15)    # booleano
KEY_INSTANCE_ID = _key("78C34FC8-104A-4ACA-9EA4-524D52996E57", 256)  # DEVPKEY_Device_InstanceId
KEY_FRIENDLY_NAME = _key("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)  # DEVPKEY_Device_FriendlyName
KEY_DEVICE_DESC = _key("A45C254E-DF1C-4EFD-8020-67D146A850E0", 2)    # DEVPKEY_Device_DeviceDesc
KEY_BT_COD = _key("2BD67D8B-8BEB-48D5-87E0-6CDA3428040A", 10)        # Bluetooth Class of Device

# Tipos de valor (DEVPROPTYPE) que nos interesan.
DEVPROP_TYPE_BYTE = 0x03
DEVPROP_TYPE_UINT32 = 0x07
DEVPROP_TYPE_BOOLEAN = 0x11
DEVPROP_TYPE_STRING = 0x12


def _get_prop(hdi, info: SP_DEVINFO_DATA, key: DEVPROPKEY):
    """Lee una propiedad y la convierte a tipo Python. None si el nodo no la tiene."""
    prop_type = wintypes.ULONG()
    required = wintypes.DWORD()
    size = 256
    while True:
        buf = ctypes.create_string_buffer(size)
        ok = _SetupDiGetDevicePropertyW(hdi, ctypes.byref(info), ctypes.byref(key),
                                        ctypes.byref(prop_type), buf, size, ctypes.byref(required), 0)
        if ok:
            break
        if ctypes.get_last_error() == ERROR_INSUFFICIENT_BUFFER and required.value > size:
            size = required.value  # buffer corto: repetimos con el tamaño que pide Windows
            continue
        return None  # lo normal: ERROR_NOT_FOUND, el nodo no tiene esa propiedad
    t = prop_type.value
    if t == DEVPROP_TYPE_BYTE:
        return buf.raw[0]
    if t == DEVPROP_TYPE_BOOLEAN:
        return buf.raw[0] != 0  # DEVPROP_TRUE vale 0xFF
    if t == DEVPROP_TYPE_UINT32:
        return int.from_bytes(buf.raw[:4], "little")
    if t == DEVPROP_TYPE_STRING:
        return ctypes.wstring_at(buf)
    return buf.raw[: required.value]


@dataclass
class _Node:
    instance_id: str
    name: str
    battery: int | None
    connected: bool | None
    cod: int | None


def _enumerate_nodes() -> list[_Node]:
    """Recorre todos los dispositivos presentes y se queda con los que importan aquí:
    los que tienen batería y los nodos Bluetooth (para saber nombre y si están conectados)."""
    hdi = _SetupDiGetClassDevsW(None, None, None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    if hdi in (None, INVALID_HANDLE_VALUE):
        raise ctypes.WinError(ctypes.get_last_error())
    nodes: list[_Node] = []
    try:
        index = 0
        while True:
            info = SP_DEVINFO_DATA()
            info.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not _SetupDiEnumDeviceInfo(hdi, index, ctypes.byref(info)):
                if ctypes.get_last_error() == ERROR_NO_MORE_ITEMS:
                    break
                raise ctypes.WinError(ctypes.get_last_error())
            index += 1
            instance_id = _get_prop(hdi, info, KEY_INSTANCE_ID) or ""
            battery = _get_prop(hdi, info, KEY_BATTERY)
            is_bt = instance_id.upper().startswith(("BTHENUM\\", "BTHLE\\"))
            if battery is None and not is_bt:
                continue
            name = _get_prop(hdi, info, KEY_FRIENDLY_NAME) or _get_prop(hdi, info, KEY_DEVICE_DESC) or "?"
            nodes.append(_Node(
                instance_id=instance_id,
                name=name,
                battery=battery,
                connected=_get_prop(hdi, info, KEY_CONNECTED),
                cod=_get_prop(hdi, info, KEY_BT_COD),
            ))
    finally:
        _SetupDiDestroyDeviceInfoList(hdi)
    return nodes


# La MAC son 12 cifras hex precedidas de "_" o "&" y seguidas de "_", "\" o el final.
# Ejemplos: BTHENUM\DEV_001122AABBCC\...   ...&0&001122AABBCC_C00000000
_MAC_RE = re.compile(r"(?<=[_&])([0-9A-F]{12})(?=[_\\]|$)")


def _mac(instance_id: str) -> str | None:
    m = _MAC_RE.search(instance_id.upper())
    return m.group(1) if m else None


def _is_main_node(instance_id: str) -> bool:
    """El nodo "principal" de un dispositivo BT es BTHENUM\\DEV_<mac> o BTHLE\\DEV_<mac>."""
    up = instance_id.upper()
    return up.startswith(("BTHENUM\\DEV_", "BTHLE\\DEV_"))


# Class of Device (Bluetooth clásico): los bits 8-12 son la "clase mayor".
_MAJOR_CLASS = {1: "ordenador", 2: "telefono", 3: "red", 4: "audio", 5: "periferico", 6: "imagen",
                7: "wearable", 8: "juguete", 9: "salud"}


def _kind(cod: int | None, name: str) -> str:
    if cod is not None:
        major = (cod >> 8) & 0x1F
        kind = _MAJOR_CLASS.get(major, "desconocido")
        if kind == "periferico":  # bits 6-7: teclado (01), ratón (10)
            minor = (cod >> 6) & 0x03
            return {1: "teclado", 2: "raton", 3: "teclado"}.get(minor, "periferico")
        return kind
    low = name.lower()  # BLE no tiene CoD: pista por el nombre, sin más pretensión
    for word, kind in (("ear", "audio"), ("bud", "audio"), ("keyboard", "teclado"),
                       ("mouse", "raton"), ("ipad", "ordenador"), ("phone", "telefono")):
        if word in low:
            return kind
    return "desconocido"


def read_batteries() -> list[DeviceBattery]:
    nodes = _enumerate_nodes()
    main_by_mac = {_mac(n.instance_id): n for n in nodes if _is_main_node(n.instance_id)}
    result: dict[str, DeviceBattery] = {}
    for n in nodes:
        if n.battery is None:
            continue
        mac = _mac(n.instance_id)
        main = main_by_mac.get(mac)
        dev_id = mac or n.instance_id
        if dev_id in result:
            continue  # el mismo dispositivo con batería en dos nodos: basta con uno
        name = main.name if main else n.name
        connected = main.connected if main and main.connected is not None else n.connected
        cod = main.cod if main and main.cod is not None else n.cod
        result[dev_id] = DeviceBattery(
            name=name, percent=int(n.battery), connected=connected,
            kind=_kind(cod, name), source="bt_pnp", device_id=dev_id,
        )
    return sorted(result.values(), key=lambda d: d.name.lower())


class BtPnpProvider:
    name = "bt_pnp"
    interval_s = 60.0

    def poll(self) -> ProviderResult:
        try:
            return ProviderResult(self.name, read_batteries())
        except Exception as exc:  # un provider nunca tumba el panel
            log.exception("bt_pnp falló")
            return ProviderResult(self.name, error=f"{type(exc).__name__}: {exc}")


def _main() -> None:
    import time

    if "--nodos" in sys.argv:  # depuración: todos los nodos relevantes en bruto
        for n in _enumerate_nodes():
            print(f"{str(n.battery):>4}  conectado={str(n.connected):5}  mac={_mac(n.instance_id)}  "
                  f"{n.name}  [{n.instance_id}]")
        return
    t = time.perf_counter()
    res = BtPnpProvider().poll()
    ms = (time.perf_counter() - t) * 1000
    if res.error:
        print("ERROR:", res.error)
    for d in res.items:
        estado = {True: "conectado", False: "desconectado (último dato)", None: "¿?"}[d.connected]
        print(f"{d.percent:>3} %  {d.name:<28} {d.kind:<12} {estado}")
    if not res.items and not res.error:
        print("Ningún dispositivo expone batería por PnP.")
    print(f"({len(res.items)} dispositivos en {ms:.0f} ms)")


if __name__ == "__main__":
    _main()
