"""Batería de dispositivos Logitech inalámbricos por el protocolo HID++ 2.0 (sin G HUB, sin librerías).

Cómo funciona, capa a capa
--------------------------
1. Transporte: el receptor USB (o el dongle de los cascos) tiene una colección HID "del fabricante"
   para HID++. La abrimos con `deskglance.hid` (hid.dll de Windows).
2. Mensaje HID++ "largo" (20 bytes):
       [0x11, índice_dispositivo, índice_feature, (función << 4) | software_id, parámetros...]
   - índice_dispositivo: la "ranura" del receptor (1-6) o 0xFF si el dispositivo va enchufado directo.
   - software_id: un número nuestro (1-15) que el dispositivo copia en la respuesta. Así distinguimos
     nuestras respuestas de las de G HUB, que también está hablando con el ratón.
3. Features: cada capacidad del dispositivo (nombre, batería, DPI...) es una "feature" con un número
   fijo (0x1004 = batería unificada), pero cada modelo la coloca en un índice distinto. La feature
   IRoot (siempre en el índice 0) traduce número -> índice: getFeature(0x1004) -> 6, por ejemplo.
4. Batería, según lo que soporte el modelo:
   - 0x1004 Unified Battery: da el % directamente.
   - 0x1000 Battery Level Status: da el % directamente (modelos más antiguos).
   - 0x1001 Battery Voltage: da milivoltios; el % lo estimamos con una curva típica de LiPo.
   - 0x1F20 ADC Measurement: también milivoltios (lo usan cascos como los G535).
5. Errores: si la feature no existe o falla, el dispositivo responde con índice 0xFF y un código.
   Si el ratón está apagado o dormido, no responde: lo tratamos como "sin datos", no como fallo.
6. Ranuras del receptor: preguntar a una ranura vacía por la colección larga obliga a esperar el
   tiempo máximo, porque el receptor contesta el error (HID++ 1.0, "0x8F") por la colección *corta*.
   Por eso el ping a un receptor sale por la corta y escuchamos las dos: error = ranura vacía al momento.

Solo hacemos *preguntas* (get...). Nunca escribimos configuración ni tocamos el firmware.
"""
from __future__ import annotations

import logging
import sys
import time

from deskglance.hid import HidDevice, HidInterface, enumerate_hid
from deskglance.model import DeviceBattery, ProviderResult

log = logging.getLogger(__name__)

LOGITECH_VID = 0x046D
REPORT_SHORT = 0x10
REPORT_LONG = 0x11
SOFTWARE_ID = 0x0D  # nuestro "remite"; cualquiera de 1 a 15
DIRECT = 0xFF       # índice de un dispositivo conectado directamente (no por receptor)

# Colecciones HID++ largas: receptores (página 0xFF00) y cascos (página 0xFF43).
HIDPP_LONG_COLLECTIONS = {(0xFF00, 0x0002), (0xFF43, 0x0202)}
HIDPP_SHORT_COLLECTION = (0xFF00, 0x0001)  # solo en receptores

F_ROOT = 0x0000
F_DEVICE_NAME = 0x0005
F_BATTERY_STATUS = 0x1000
F_BATTERY_VOLTAGE = 0x1001
F_UNIFIED_BATTERY = 0x1004
F_ADC_MEASUREMENT = 0x1F20

# Tipo de dispositivo que devuelve la feature 0x0005 -> nuestro "kind".
_DEVICE_TYPES = {0: "teclado", 2: "teclado", 3: "raton", 4: "raton", 5: "raton", 8: "audio",
                 12: "mando", 14: "audio"}

# Curva aproximada de una batería LiPo de una celda: (milivoltios, %). Entre puntos, interpolación lineal.
_LIPO_CURVE = [(4186, 100), (4067, 90), (3989, 80), (3922, 70), (3859, 60), (3811, 50),
               (3778, 40), (3751, 30), (3717, 20), (3671, 10), (3646, 5), (3579, 2), (3500, 0)]


# 0x1004 sin "state of charge": nivel en bits (crítico, bajo, bueno, lleno) -> % aproximado.
LEVELS = {1: 5, 2: 20, 4: 50, 8: 100}

class HidppError(Exception):
    def __init__(self, code: int):
        super().__init__(f"error HID++ 0x{code:02X}")
        self.code = code


def voltage_to_percent(mv: int) -> int:
    if mv >= _LIPO_CURVE[0][0]:
        return 100
    for (v_hi, p_hi), (v_lo, p_lo) in zip(_LIPO_CURVE, _LIPO_CURVE[1:]):
        if mv >= v_lo:
            return round(p_lo + (p_hi - p_lo) * (mv - v_lo) / (v_hi - v_lo))
    return 0


class Hidpp:
    """Conversación HID++ 2.0 con un dispositivo concreto (colección + índice)."""

    def __init__(self, dev: HidDevice, index: int, timeout_s: float = 0.6):
        self.dev, self.index, self.timeout_s = dev, index, timeout_s
        self._features: dict[int, int] = {}

    def request(self, feature_index: int, function: int, params: bytes = b"") -> bytes | None:
        """Manda una petición y espera su respuesta. None = el dispositivo no contestó a tiempo."""
        tag = (function << 4) | SOFTWARE_ID
        self.dev.write(bytes([REPORT_LONG, self.index, feature_index, tag]) + params)
        deadline = time.monotonic() + self.timeout_s
        while (left := deadline - time.monotonic()) > 0:
            r = self.dev.read(left)
            if r is None:
                break
            if len(r) < 6 or r[0] != REPORT_LONG or r[1] != self.index:
                continue  # otro report (de G HUB, una notificación...): no es el nuestro
            if r[2] == feature_index and r[3] == tag:
                return r[4:]
            if r[2] == 0xFF and r[3] == feature_index and r[4] == tag:
                raise HidppError(r[5])
        return None

    def feature(self, feature_id: int) -> int | None:
        """Índice de una feature (cacheado). 0/None = no la tiene."""
        if feature_id not in self._features:
            r = self.request(0x00, 0, feature_id.to_bytes(2, "big"))  # IRoot.getFeature
            if r is None:
                return None
            self._features[feature_id] = r[0]
        return self._features[feature_id] or None

    def ping(self) -> bool:
        try:
            return self.request(0x00, 1, bytes([0, 0, 0x5A])) is not None  # IRoot.ping
        except HidppError:
            return False

    def name_and_kind(self) -> tuple[str | None, str]:
        fi = self.feature(F_DEVICE_NAME)
        if not fi:
            return None, "desconocido"
        r = self.request(fi, 0)  # getDeviceNameCount
        length = r[0] if r else 0
        name = b""
        while len(name) < length:
            r = self.request(fi, 1, bytes([len(name)]))  # getDeviceName(desde)
            if not r:
                break
            name += r[: length - len(name)]
        r = self.request(fi, 2)  # getDeviceType
        kind = _DEVICE_TYPES.get(r[0], "desconocido") if r else "desconocido"
        return name.decode("utf-8", "replace").rstrip("\0") or None, kind

    def battery(self) -> tuple[int | None, bool | None, bool]:
        """(%, cargando, estimado). (None, None, False) si no hay forma de saberlo ahora."""
        try:
            return self._battery()
        except HidppError as exc:  # p. ej. cascos apagados: el dongle responde, pero no puede medir
            log.debug("%s: batería no disponible (%s)", self.index, exc)  # normal con cascos apagados
            return None, None, False

    def _battery(self) -> tuple[int | None, bool | None, bool]:
        if fi := self.feature(F_UNIFIED_BATTERY):
            r = self.request(fi, 1)  # get_status: [%, nivel, estado_carga, alimentación_externa]
            if r:
                if r[0] == 0 and r[1] in LEVELS:  # modelos que solo dan nivel, sin %: aproximado
                    return LEVELS[r[1]], r[2] in (1, 2), True
                return r[0], r[2] in (1, 2), False
        if fi := self.feature(F_BATTERY_STATUS):
            r = self.request(fi, 0)  # GetBatteryLevelStatus: [%, siguiente_nivel, estado]
            if r:
                return r[0], r[2] in (1, 2, 4), False  # 4 = carga lenta
        if fi := self.feature(F_BATTERY_VOLTAGE):
            r = self.request(fi, 0)  # GetBatteryInfo: [mV alto, mV bajo, flags]
            if r:
                mv = int.from_bytes(r[0:2], "big")
                charging = bool(r[2] & 0x80)
                return voltage_to_percent(mv), charging, True
        if fi := self.feature(F_ADC_MEASUREMENT):
            r = self.request(fi, 0)  # [mV alto, mV bajo, ...]; el significado de la carga, sin confirmar
            if r:
                return voltage_to_percent(int.from_bytes(r[0:2], "big")), None, True
        return None, None, False


def _base_path(path: str) -> str:
    """La ruta de una colección sin su "&colNN": sirve para emparejar la corta y la larga."""
    low = path.lower()
    i = low.find("&col")
    return low[:i] if i >= 0 else low


def _slot_answers(short_dev: HidDevice, long_dev: HidDevice, index: int, timeout_s: float) -> bool | None:
    """Ping por la colección corta de un receptor. True = hay dispositivo; False = ranura vacía
    (el receptor lo dice al momento); None = no contestó nadie a tiempo (¿dormido?)."""
    tag = (1 << 4) | SOFTWARE_ID  # IRoot.ping
    short_dev.write(bytes([REPORT_SHORT, index, 0x00, tag, 0, 0, 0x5A]))
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for dev in (long_dev, short_dev):
            r = dev.read(0.03)
            if not r or len(r) < 6 or r[1] != index:
                continue
            if r[2] == 0x00 and r[3] == tag:
                return True
            if r[0] == REPORT_SHORT and r[2] == 0x8F and r[3] == 0x00:
                return False  # error HID++ 1.0 del receptor: 0x08 ranura vacía, 0x09 emparejado sin enlace (dormido/apagado)
    return None


def _device_entry(hp: Hidpp, iface: HidInterface, index: int, verbose: bool) -> DeviceBattery:
    name, kind = hp.name_and_kind()
    pct, charging, estimated = hp.battery()
    if verbose:
        feats = {hex(k): v for k, v in hp._features.items()}
        print(f"  {iface.product} [{iface.product_id:04X}] índice {index}: {name!r} features={feats}")
    return DeviceBattery(
        name=name or f"{iface.product} ({index})", percent=pct,
        # Si el receptor contesta pero el dispositivo no puede medir (cascos apagados), lo damos por
        # desconectado: el receptor responde por él lo básico, pero el dispositivo no está.
        connected=pct is not None,
        kind=kind, source="logitech_hidpp", device_id=f"{iface.product_id:04X}:{index}",
        charging=charging, estimated=estimated,
    )


# Último error por interfaz. Un fallo que se repite (p. ej. WinError 31 de un receptor que Windows tiene
# en mal estado) se avisa una sola vez y no cada minuto: antes llenaba el log (135 avisos iguales).
_failing: dict[str, str] = {}


def read_batteries(verbose: bool = False) -> list[DeviceBattery]:
    ifaces = enumerate_hid(LOGITECH_VID)
    shorts = {_base_path(i.path): i for i in ifaces if (i.usage_page, i.usage) == HIDPP_SHORT_COLLECTION}
    out: list[DeviceBattery] = []
    for iface in ifaces:
        if (iface.usage_page, iface.usage) not in HIDPP_LONG_COLLECTIONS:
            continue
        short = shorts.get(_base_path(iface.path))
        label = f"{iface.product or 'receptor Logitech'} [{iface.product_id:04X}]"
        try:
            out.extend(_read_interface(iface, short, verbose))
        except OSError as exc:  # p. ej. otro programa la tiene en exclusiva: seguimos con las demás
            msg = str(exc)
            if _failing.get(iface.path) != msg:
                log.warning("no puedo leer %s: %s (no se repetirá mientras siga igual)", label, msg)
            else:
                log.debug("sigue sin poder leerse %s: %s", label, msg)
            _failing[iface.path] = msg
        else:
            if _failing.pop(iface.path, None) is not None:
                log.info("vuelve a leerse %s", label)
    return out


def _read_interface(iface: HidInterface, short: HidInterface | None, verbose: bool) -> list[DeviceBattery]:
    """Lee una colección HID++: un dispositivo directo, o las 6 ranuras de un receptor."""
    out: list[DeviceBattery] = []
    with HidDevice(iface) as dev:
        if short is None:  # dispositivo directo (p. ej. el dongle de los cascos)
            hp = Hidpp(dev, DIRECT)
            if hp.ping():
                out.append(_device_entry(hp, iface, DIRECT, verbose))
            elif verbose:
                print(f"  {iface.product} [{iface.product_id:04X}]: sin respuesta")
            return out
        with HidDevice(short) as sdev:  # receptor: recorremos sus 6 ranuras
            for index in range(1, 7):
                found = _slot_answers(sdev, dev, index, 0.6)
                if found is None:  # sin respuesta: puede estar dormido; un segundo intento lo despierta
                    found = _slot_answers(sdev, dev, index, 1.5)
                if verbose and not found:
                    print(f"  {iface.product} [{iface.product_id:04X}] ranura {index}: "
                          f"{'vacía, dormido o apagado' if found is False else 'sin respuesta'}")
                if found:
                    out.append(_device_entry(Hidpp(dev, index, timeout_s=1.0), iface, index, verbose))
    return out


class LogitechHidppProvider:
    name = "logitech_hidpp"
    interval_s = 60.0

    def poll(self) -> ProviderResult:
        try:
            return ProviderResult(self.name, read_batteries())
        except Exception as exc:  # un provider nunca tumba el panel
            log.exception("logitech_hidpp falló")
            return ProviderResult(self.name, error=f"{type(exc).__name__}: {exc}")


def _main() -> None:
    t = time.perf_counter()
    if "--detalle" in sys.argv:
        items = read_batteries(verbose=True)
    else:
        res = LogitechHidppProvider().poll()
        if res.error:
            print("ERROR:", res.error)
        items = res.items
    for d in items:
        pct = "¿?" if d.percent is None else f"{d.percent}{'~' if d.estimated else ''}"
        carga = " cargando" if d.charging else ""
        print(f"{pct:>4} %  {d.name:<28} {d.kind:<10}{carga}")
    if not items:
        print("Ningún dispositivo Logitech ha respondido (¿apagados o dormidos?).")
    print(f"({len(items)} dispositivos en {(time.perf_counter() - t) * 1000:.0f} ms)")


if __name__ == "__main__":
    _main()
