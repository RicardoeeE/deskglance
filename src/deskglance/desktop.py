"""Integración con el escritorio de Windows (user32/kernel32 vía ctypes, sin librerías).

Dos problemas que resolver para que el panel se comporte como un widget y no como una ventana:

1. **Una sola instancia.** Un *mutex con nombre* es un objeto del sistema que solo puede existir una
   vez por sesión. Al arrancar intentamos crearlo; si ya existía, otra copia está abierta y salimos.
   Windows lo borra solo cuando el proceso termina (aunque se cierre mal).

2. **Fijo en el escritorio.** El escritorio (fondo + iconos) es una ventana más, de clase "Progman",
   que está siempre al fondo de todo. Si declaramos a Progman como *propietaria* (owner) de nuestra
   ventana, Windows la mantiene justo encima del escritorio y debajo de las aplicaciones, igual que
   los iconos. Además le ponemos WS_EX_NOACTIVATE: al hacer clic no se "activa", así que no salta
   delante de las demás ventanas ni les roba el foco del teclado.

3. **Esquinas redondeadas nativas (Windows 11).** Le pedimos al compositor de ventanas (DWM) que
   redondee la ventana como las suyas: el borde sale suavizado, cosa que tkinter no sabe hacer.
   En Windows 10 la llamada no hace nada y el widget queda con esquinas rectas.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_u32.FindWindowW.restype = wintypes.HWND
_u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_u32.GetWindowLongW.restype = wintypes.LONG
_u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
_u32.SetWindowLongW.restype = wintypes.LONG
_u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
_u32.SetWindowPos.restype = wintypes.BOOL
_u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_u32.ShowWindow.restype = wintypes.BOOL
_u32.IsIconic.argtypes = [wintypes.HWND]
_u32.IsIconic.restype = wintypes.BOOL
_u32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
_u32.SystemParametersInfoW.restype = wintypes.BOOL
_u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_u32.GetWindow.restype = wintypes.HWND
_u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_u32.GetClassNameW.restype = ctypes.c_int
_u32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
_u32.MonitorFromPoint.restype = wintypes.HANDLE

try:
    _dwm = ctypes.WinDLL("dwmapi")
    _dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _dwm.DwmSetWindowAttribute.restype = ctypes.c_long
except OSError:
    _dwm = None

ERROR_ALREADY_EXISTS = 183
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8          # en una ventana de primer nivel, esto es su "propietaria"
WS_EX_NOACTIVATE = 0x08000000
HWND_BOTTOM = 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
SW_SHOWNOACTIVATE = 4
SPI_GETWORKAREA = 0x0030
GW_OWNER = 4
MONITOR_DEFAULTTONULL = 0
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2

_mutex = None  # se guarda aquí para que viva tanto como el proceso


def acquire_single_instance(name: str = "Local\\deskglance") -> bool:
    """True si somos la única copia; False si ya hay otra abierta."""
    global _mutex
    if _mutex:  # ya lo tenemos nosotros (p. ej. el lanzador reintenta tras un fallo al arrancar)
        return True
    _mutex = _k32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def set_owner(hwnd: int, owner: int) -> None:
    """Una ventana con propietario siempre queda por encima de él (y se mueve en bloque en el orden)."""
    _u32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, owner)


def make_noactivate(hwnd: int) -> None:
    ex = _u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    _u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE)


def is_pinned(hwnd: int) -> bool:
    """¿Sigue siendo el escritorio su propietario? Si el Explorador se reinicia, Progman cambia."""
    owner = _u32.GetWindow(hwnd, GW_OWNER)
    if not owner:
        return False
    buf = ctypes.create_unicode_buffer(32)
    _u32.GetClassNameW(owner, buf, 32)
    return buf.value == "Progman"


def is_minimized(hwnd: int) -> bool:
    return bool(_u32.IsIconic(hwnd))


def round_corners(hwnd: int, border_rgb: tuple[int, int, int] | None = None) -> bool:
    """Esquinas redondeadas del sistema (Windows 11). Devuelve False si no está disponible."""
    if _dwm is None:
        return False
    pref = ctypes.c_int(DWMWCP_ROUND)
    ok = _dwm.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), 4) == 0
    if ok and border_rgb:
        r, g, b = border_rgb
        color = wintypes.DWORD(r | (g << 8) | (b << 16))  # COLORREF va al revés: 0x00BBGGRR
        _dwm.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(color), 4)
    return ok


def on_any_monitor(x: int, y: int) -> bool:
    """¿Cae ese punto dentro de algún monitor conectado ahora mismo?"""
    return bool(_u32.MonitorFromPoint(wintypes.POINT(x, y), MONITOR_DEFAULTTONULL))


def pin_to_desktop(hwnd: int) -> bool:
    """Ancla la ventana al escritorio. Devuelve False si no encuentra el escritorio (Explorer cerrado)."""
    _u32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)  # por si nos lanzaron minimizados
    make_noactivate(hwnd)
    progman = _u32.FindWindowW("Progman", None)
    if progman:
        set_owner(hwnd, progman)
    send_to_bottom(hwnd)
    return bool(progman)


def send_to_bottom(hwnd: int) -> None:
    """Lo baja al fondo del orden de ventanas (justo encima del escritorio, que es su propietario).
    Hay que repetirlo: al mover o redimensionar la ventana, tkinter puede volver a subirla."""
    _u32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def work_area() -> tuple[int, int, int, int]:
    """Rectángulo útil de la pantalla principal (sin la barra de tareas): izq, arriba, der, abajo."""
    r = wintypes.RECT()
    _u32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom
