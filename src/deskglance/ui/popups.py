"""Etiquetas flotantes: el nombre al pasar el ratón y la ficha de detalle al hacer clic."""
from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

from deskglance import desktop

if TYPE_CHECKING:
    from deskglance.ui.card import Card

FONT = "Segoe UI Variable Text"


class Bubble:
    """Ventanita sin bordes, con esquinas de Windows 11, que aparece centrada encima de un punto
    de la tarjeta (o debajo si no cabe). No se activa al aparecer: no roba el foco."""

    def __init__(self, card: "Card", size: int = 9, justify: str = "center") -> None:
        self.card = card
        self.win = tk.Toplevel(card)
        self.win.overrideredirect(True)
        self.label = tk.Label(self.win, font=(FONT, size), justify=justify,
                              padx=card.px(10), pady=card.px(5),
                              wraplength=card.px(320))  # nunca más ancha que una tarjeta: parte la línea
        self.label.pack()
        self.win.update_idletasks()
        self.hwnd = int(self.win.wm_frame(), 16)
        desktop.make_noactivate(self.hwnd)
        self.retheme()
        self.visible = False
        self.hide()

    def retheme(self) -> None:
        pal = self.card.pal
        self.win.configure(bg=pal.pill)
        self.label.configure(bg=pal.pill, fg=pal.txt)
        desktop.round_corners(self.hwnd, pal.border)

    def show(self, text: str, center_x: int, card_top: int, card_bottom: int) -> None:
        self.label.config(text=text)
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        gap = self.card.px(6)
        y = card_top - h - gap
        if y < desktop.work_area()[1]:  # sin sitio encima (tarjeta pegada arriba): debajo
            y = card_bottom + gap
        self.win.geometry(f"+{round(center_x - w / 2)}+{y}")
        desktop.set_owner(self.hwnd, self.card.hwnd())  # siempre por encima de su tarjeta
        self.win.deiconify()
        self.visible = True

    def hide(self) -> None:
        self.win.withdraw()
        self.visible = False
