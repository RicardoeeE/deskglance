"""Acceso a dispositivos HID con las DLL de Windows (hid.dll, kernel32.dll), sin librerías externas.

Cómo funciona
-------------
- HID (Human Interface Device) es la clase USB de teclados, ratones, mandos... Un dispositivo HID
  intercambia *reports*: bloques de bytes cuyo primer byte es el "report ID".
- Un mismo receptor USB se presenta a Windows como varias *interfaces* (MI_00, MI_01...), y cada una
  puede tener varias *colecciones* (COL01, COL02...). Cada colección tiene una "usage page" que dice
  para qué sirve: 0x0001 = escritorio genérico (ratón, teclado), 0xFF00-0xFFFF = del fabricante.
- Windows da una "ruta" por colección. Con CreateFile la abrimos como si fuera un fichero:
  WriteFile manda un report al dispositivo y ReadFile recibe el siguiente report que llegue.
- Cada programa que abre la colección recibe su propia copia de lo que llega: por eso podemos
  convivir con G HUB. Los reports se leen de forma asíncrona (OVERLAPPED) para poder poner un
  tiempo máximo de espera y no quedarnos colgados si el ratón está dormido.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

from deskglance.winapi import (
    DIGCF_DEVICEINTERFACE, DIGCF_PRESENT, ERROR_NO_MORE_ITEMS, GUID, INVALID_HANDLE_VALUE,
    SP_DEVICE_INTERFACE_DATA, SetupDiDestroyDeviceInfoList, SetupDiEnumDeviceInterfaces,
    SetupDiGetClassDevsW, SetupDiGetDeviceInterfaceDetailW,
)

_hid = ctypes.WinDLL("hid", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", wintypes.ULONG), ("VendorID", wintypes.USHORT),
                ("ProductID", wintypes.USHORT), ("VersionNumber", wintypes.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("Counts", wintypes.USHORT * 10)]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]


_hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
_hid.HidD_GetHidGuid.restype = None
_hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
_hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
_hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
_hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
_hid.HidD_GetProductString.restype = wintypes.BOOLEAN
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
_hid.HidP_GetCaps.restype = wintypes.LONG

_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.ResetEvent.argtypes = [wintypes.HANDLE]
_k32.ResetEvent.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                          ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(OVERLAPPED)]
_k32.ReadFile.restype = wintypes.BOOL
_k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                           ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(OVERLAPPED)]
_k32.WriteFile.restype = wintypes.BOOL
_k32.GetOverlappedResult.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED),
                                     ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
_k32.GetOverlappedResult.restype = wintypes.BOOL
_k32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
_k32.CancelIoEx.restype = wintypes.BOOL

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0
HIDP_STATUS_SUCCESS = 0x00110000


@dataclass(frozen=True)
class HidInterface:
    """Una colección HID tal como la ve Windows."""

    path: str
    vendor_id: int
    product_id: int
    usage_page: int
    usage: int
    input_len: int
    output_len: int
    product: str


def _open(path: str, access: int, overlapped: bool) -> int:
    flags = FILE_FLAG_OVERLAPPED if overlapped else 0
    h = _k32.CreateFileW(path, access, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, flags, None)
    if h in (None, INVALID_HANDLE_VALUE):
        raise ctypes.WinError(ctypes.get_last_error())
    return h


def _describe(path: str) -> HidInterface | None:
    """Abre la colección sin permisos de lectura/escritura (acceso 0): basta para preguntar
    quién es y sus "caps", y funciona incluso con teclados y ratones que Windows reserva."""
    try:
        h = _open(path, 0, overlapped=False)
    except OSError:
        return None
    try:
        attrs = HIDD_ATTRIBUTES()
        attrs.Size = ctypes.sizeof(attrs)
        if not _hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
            return None
        pre = ctypes.c_void_p()
        if not _hid.HidD_GetPreparsedData(h, ctypes.byref(pre)):
            return None
        try:
            caps = HIDP_CAPS()
            if _hid.HidP_GetCaps(pre, ctypes.byref(caps)) != HIDP_STATUS_SUCCESS:
                return None
        finally:
            _hid.HidD_FreePreparsedData(pre)
        name = ctypes.create_unicode_buffer(128)
        product = name.value if _hid.HidD_GetProductString(h, name, ctypes.sizeof(name)) else ""
        return HidInterface(path, attrs.VendorID, attrs.ProductID, caps.UsagePage, caps.Usage,
                            caps.InputReportByteLength, caps.OutputReportByteLength, product)
    finally:
        _k32.CloseHandle(h)


def enumerate_hid(vendor_id: int | None = None) -> list[HidInterface]:
    """Lista todas las colecciones HID presentes (opcionalmente, de un fabricante)."""
    guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(guid))
    hdi = SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if hdi in (None, INVALID_HANDLE_VALUE):
        raise ctypes.WinError(ctypes.get_last_error())
    found: list[HidInterface] = []
    # SP_DEVICE_INTERFACE_DETAIL_DATA_W = DWORD cbSize + WCHAR DevicePath[]; cbSize vale 8 en 64 bits.
    detail_cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
    try:
        index = 0
        while True:
            iface = SP_DEVICE_INTERFACE_DATA()
            iface.cbSize = ctypes.sizeof(iface)
            if not SetupDiEnumDeviceInterfaces(hdi, None, ctypes.byref(guid), index, ctypes.byref(iface)):
                if ctypes.get_last_error() == ERROR_NO_MORE_ITEMS:
                    break
                raise ctypes.WinError(ctypes.get_last_error())
            index += 1
            required = wintypes.DWORD()
            SetupDiGetDeviceInterfaceDetailW(hdi, ctypes.byref(iface), None, 0, ctypes.byref(required), None)
            if required.value < detail_cb + 2:
                continue  # la primera llamada falló por otro motivo: esta interfaz se salta, no todas
            buf = ctypes.create_string_buffer(required.value)
            ctypes.c_uint32.from_buffer(buf).value = detail_cb
            if not SetupDiGetDeviceInterfaceDetailW(hdi, ctypes.byref(iface), buf, required,
                                                    None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if vendor_id is not None and f"vid_{vendor_id:04x}" not in path.lower():
                continue  # filtro rápido por la ruta, antes de abrir nada
            info = _describe(path)
            if info and (vendor_id is None or info.vendor_id == vendor_id):
                found.append(info)
    finally:
        SetupDiDestroyDeviceInfoList(hdi)
    return found


class HidDevice:
    """Una colección HID abierta para leer y escribir reports. Usar con `with`."""

    def __init__(self, info: HidInterface):
        self.info = info
        self._h = _open(info.path, GENERIC_READ | GENERIC_WRITE, overlapped=True)
        self._event = _k32.CreateEventW(None, True, False, None)
        if not self._event:
            err = ctypes.get_last_error()
            _k32.CloseHandle(self._h)
            self._h = None
            raise ctypes.WinError(err)

    def close(self) -> None:
        if self._h:
            _k32.CloseHandle(self._event)
            _k32.CloseHandle(self._h)
            self._h = None

    def __enter__(self) -> "HidDevice":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _io(self, func, buf, size: int, timeout_s: float) -> int | None:
        """Lanza una operación asíncrona y espera como mucho `timeout_s`. None = no llegó a tiempo."""
        ov = OVERLAPPED()
        ov.hEvent = self._event
        _k32.ResetEvent(self._event)
        done = wintypes.DWORD()
        if not func(self._h, buf, size, None, ctypes.byref(ov)):
            err = ctypes.get_last_error()
            if err != ERROR_IO_PENDING:
                raise ctypes.WinError(err)
            if _k32.WaitForSingleObject(self._event, max(1, int(timeout_s * 1000))) != WAIT_OBJECT_0:
                # Cancelamos y esperamos a que Windows suelte el buffer antes de salir.
                _k32.CancelIoEx(self._h, ctypes.byref(ov))
                _k32.GetOverlappedResult(self._h, ctypes.byref(ov), ctypes.byref(done), True)
                return None
        if not _k32.GetOverlappedResult(self._h, ctypes.byref(ov), ctypes.byref(done), False):
            raise ctypes.WinError(ctypes.get_last_error())
        return done.value

    def write(self, report: bytes, timeout_s: float = 1.0) -> bool:
        data = report.ljust(self.info.output_len, b"\0")  # Windows exige el tamaño exacto del report
        buf = ctypes.create_string_buffer(data, len(data))
        return self._io(_k32.WriteFile, buf, len(data), timeout_s) is not None

    def read(self, timeout_s: float) -> bytes | None:
        buf = ctypes.create_string_buffer(self.info.input_len)
        n = self._io(_k32.ReadFile, buf, self.info.input_len, timeout_s)
        return None if n is None else buf.raw[:n]


def _main() -> None:
    """Lista las colecciones HID de Logitech: python -m deskglance.hid"""
    for i in enumerate_hid(0x046D):
        print(f"{i.vendor_id:04X}:{i.product_id:04X}  page=0x{i.usage_page:04X} usage=0x{i.usage:04X}  "
              f"in={i.input_len:>2} out={i.output_len:>2}  {i.product}")


if __name__ == "__main__":
    _main()
