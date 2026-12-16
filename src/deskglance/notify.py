"""Notificaciones de Windows con Shell_NotifyIconW (shell32.dll), sin librerías.

Cómo funciona: Windows muestra una notificación ("globo", que en Windows 10/11 sale como aviso
normal) asociada a un icono del área de notificación. Así que: se añade un icono temporal, se le
pide la notificación y, pasados unos segundos, se quita el icono. Nada sale del equipo.
"""
from __future__ import annotations

import ctypes
import itertools
import threading
from ctypes import wintypes

from deskglance.winapi import GUID


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeout", wintypes.UINT),          # unión con uVersion
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_ICON, NIF_TIP, NIF_INFO = 0x02, 0x04, 0x10
NIIF_INFO, NIIF_WARNING = 0x01, 0x02
IDI_WARNING = 32515

_shell = ctypes.WinDLL("shell32", use_last_error=True)
_shell.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
_shell.Shell_NotifyIconW.restype = wintypes.BOOL
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_u32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
_u32.LoadIconW.restype = wintypes.HICON

_ids = itertools.count(1)
_active: dict[int, NOTIFYICONDATAW] = {}
_lock = threading.Lock()


def show(hwnd: int, title: str, message: str, warning: bool = True, seconds: float = 20) -> bool:
    """Muestra una notificación. `hwnd`: cualquier ventana nuestra (Windows la asocia al icono)."""
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = next(_ids)
    nid.uFlags = NIF_ICON | NIF_TIP
    nid.hIcon = _u32.LoadIconW(None, ctypes.c_void_p(IDI_WARNING))
    nid.szTip = "deskglance"
    if not _shell.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
        return False
    nid.uFlags = NIF_INFO
    nid.szInfoTitle = title[:63]
    nid.szInfo = message[:255]
    nid.dwInfoFlags = NIIF_WARNING if warning else NIIF_INFO
    ok = bool(_shell.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
    with _lock:
        _active[nid.uID] = nid
    timer = threading.Timer(seconds, _remove, args=(nid.uID,))
    timer.daemon = True
    timer.start()
    return ok


def _remove(uid: int) -> None:
    with _lock:
        nid = _active.pop(uid, None)
    if nid is not None:
        nid.uFlags = 0
        _shell.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))


def remove_all() -> None:
    """Al cerrar la app: que no quede ningún icono fantasma en la bandeja."""
    for uid in list(_active):
        _remove(uid)


if __name__ == "__main__":  # prueba: python -m deskglance.notify
    import time
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    root.update_idletasks()
    print("enviada:", show(int(root.wm_frame(), 16), "deskglance · prueba",
                           "Así se verá el aviso de batería baja.", warning=False, seconds=8))
    time.sleep(9)
    remove_all()
