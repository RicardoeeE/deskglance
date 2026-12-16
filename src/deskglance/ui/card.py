"""Base común de los widgets: una tarjeta fija en el escritorio.

Lo que hace cualquier tarjeta (las concretas solo dibujan su contenido):
- Se ancla al escritorio (`desktop.py`): detrás de las aplicaciones, sin activarse, esquinas de Win 11.
- La coloca la app con una rejilla común (`App.layout_position`): mismo ancho, alto en bloques,
  12 px entre widgets y 24 px de margen. En colocación "libre" recuerda su posición
  (config["cards"][clave]) y se mueve solo en modo "Mover widgets", con rejilla de 8 px.
- Clic derecho: el menú común de la app. Clic sin arrastrar: `on_click` (detalle o desplegar).
- Desplegable: las que tienen `expandable` crecen al hacer clic (2 → 4 bloques) y las demás se recolocan.
- Al pasar el ratón por un elemento con etiqueta, muestra su nombre (`hover_text`).
"""
from __future__ import annotations

import logging
import tkinter as tk
from typing import TYPE_CHECKING

from deskglance import config, desktop
from deskglance.ui.popups import Bubble

if TYPE_CHECKING:
    from deskglance.app import App

log = logging.getLogger(__name__)

GRID = 8      # rejilla de colocación, en píxeles lógicos
SLOTS = 4     # huecos por fila: todas las tarjetas tienen el mismo ancho
BLOCK_H = 114  # alto de un bloque; un widget ocupa 1 o 2 bloques (2 = 2 bloques + un hueco)
GAP = 12       # separación entre widgets
MARGIN = 24    # margen con los bordes del área útil de la pantalla
FONT = "Segoe UI Variable Text"


class Card(tk.Toplevel):
    key = "card"
    expandable = False

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.app = app
        self.title(f"deskglance · {self.key}")
        self.overrideredirect(True)
        self._images: list[tk.PhotoImage] = []  # tkinter borra las imágenes sin referencia viva
        self._bottom_job: str | None = None
        self._press: tuple[int, int, int, int] | None = None
        self._moved = False
        self._shown_key: object = None
        self._placed = False  # hasta colocarla, no tiene sentido comprobar el ancla
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=self.pal.card)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_menu)
        self.canvas.bind("<Leave>", lambda e: self.hide_popups())
        self.tip = Bubble(self, size=10)
        self.detail = Bubble(self, size=10, justify="left")
        self.render(force=True)
        self.after(50, self._place_and_pin)

    # --- utilidades ----------------------------------------------------------------------------
    @property
    def pal(self):
        return self.app.palette

    def px(self, v: float) -> int:
        return self.app.px(v)

    def hwnd(self) -> int:
        return int(self.wm_frame(), 16)

    @property
    def pos_cfg(self) -> dict:
        return self.app.cfg["cards"].setdefault(self.key, {})

    @property
    def locked(self) -> bool:
        return bool(self.app.cfg["locked"])

    @property
    def expanded(self) -> bool:
        return self.expandable and bool(self.pos_cfg.get("expanded", False))

    def toggle_expanded(self) -> None:
        self.hide_popups()
        self.pos_cfg["expanded"] = not self.expanded
        config.save(self.app.cfg)
        self.render(force=True)  # cambia de alto: render() pide recolocar todas

    def draw_header(self, title: str, sub: str) -> None:
        """Título a la izquierda (con flecha si se despliega) y subtítulo a la derecha."""
        c, px, pal = self.canvas, self.px, self.pal
        w = int(c.cget("width"))
        item = c.create_text(px(18), px(26), text=title, anchor="w", fill=pal.txt, font=(FONT + " Semibold", 10))
        if self.expandable:
            c.create_text(c.bbox(item)[2] + px(6), px(26), text="▴" if self.expanded else "▾", anchor="w",
                          fill=pal.sub, font=("Segoe UI Symbol", 9))
        c.create_text(w - px(18), px(26), text=sub, anchor="e", fill=pal.sub, font=(FONT, 9))

    def card_size(self, blocks: int) -> tuple[int, int, int]:
        """Ancho fijo de 4 huecos; alto en bloques. Devuelve (ancho, alto, ancho de hueco)."""
        px = self.px
        cell = px(78)
        w = px(16) * 2 + SLOTS * cell
        h = px(blocks * BLOCK_H + (blocks - 1) * GAP)
        return w, h, cell

    # --- colocación ----------------------------------------------------------------------------
    def default_position(self, w: int, h: int) -> tuple[int, int]:
        left, top, right, bottom = desktop.work_area()
        return right - w - self.px(24), top + self.px(24)

    def _place_and_pin(self) -> None:
        if not self.app.card_visible(self.key):
            return  # oculta en la configuración: anclarla la volvería a mostrar (ShowWindow)
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        if self.app.cfg["layout"] != "libre":
            x, y = self.app.layout_position(self)
        else:
            x, y = self.pos_cfg.get("x"), self.pos_cfg.get("y")
            # Primera vez, o el monitor donde estaba ya no existe: posición por defecto.
            if x is None or y is None or not desktop.on_any_monitor(x, y):
                x, y = self.default_position(w, h)
        hwnd = self.hwnd()
        desktop.round_corners(hwnd, self.pal.border)
        # Primero se ancla (restaurarla si venía minimizada le cambia la posición) y luego se coloca.
        if not desktop.pin_to_desktop(hwnd):
            log.warning("no encuentro el escritorio (Progman): %s no queda anclado", self.key)
        self.geometry(f"+{x}+{y}")
        self._placed = True
        if self.app.cfg["layout"] == "libre":
            self.app.relayout()  # por si la de encima ya está desplegada y la taparía
        self.keep_at_bottom()

    def keep_at_bottom(self) -> None:
        """Cada 3 s: sigue al fondo, y si el Explorador se reinició, se vuelve a anclar.

        Si alguien la minimiza («Minimizar todo», otra app), se vuelve a mostrar: un widget de escritorio no
        se minimiza. Antes el bucle se paraba (una ventana minimizada no es «viewable») y la tarjeta se
        quedaba como una barrita encima de la barra de tareas para siempre.
        """
        if not self._placed or not self.app.card_visible(self.key):
            return  # oculta en la configuración: se queda oculta
        hwnd = self.hwnd()
        if desktop.is_minimized(hwnd):
            log.info("%s: estaba minimizada: la vuelvo a mostrar en su sitio", self.key)
            self._place_and_pin()  # restaura, recoloca y vuelve a lanzar este bucle
            return
        self.update_idletasks()
        if not desktop.is_pinned(hwnd):
            log.info("%s: el escritorio cambió (¿Explorador reiniciado?): vuelvo a anclar", self.key)
            desktop.pin_to_desktop(hwnd)
        desktop.send_to_bottom(hwnd)
        if self._bottom_job:
            self.after_cancel(self._bottom_job)
        self._bottom_job = self.after(3000, self.keep_at_bottom)

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.deiconify()
            self.after(50, self._place_and_pin)
        else:
            self.hide_popups()
            self.withdraw()

    def _snap(self, v: int) -> int:
        g = self.px(GRID)
        return round(v / g) * g

    # --- tema y dibujo -------------------------------------------------------------------------
    def retheme(self) -> None:
        self.canvas.configure(bg=self.pal.card)
        desktop.round_corners(self.hwnd(), self.pal.border)
        self.tip.retheme()
        self.detail.retheme()
        self.render(force=True)

    def render(self, force: bool = False) -> None:
        """Repinta solo si cambió algo visible (`view_key`)."""
        key = (self.view_key(), self.locked, self.pal.name, self.expanded)
        if not force and key == self._shown_key:
            return
        self._shown_key = key
        old_h = self.canvas.cget("height")
        self.canvas.delete("all")
        self._images.clear()
        self.draw()
        if self._placed and self.canvas.cget("height") != old_h:
            self.app.relayout()  # cambió de alto (p. ej. una fila más de baterías): se recoloca todo
        if not self.locked:  # modo mover: borde azul discontinuo, como al editar widgets del móvil
            w, h = int(self.canvas.cget("width")), int(self.canvas.cget("height"))
            p = self.px
            self.canvas.create_rectangle(p(4), p(4), w - p(4), h - p(4), outline=self.pal.edit,
                                         width=p(2), dash=(5, 4))
        if self.winfo_viewable():
            self.keep_at_bottom()  # cambiar de tamaño puede subirla

    def view_key(self) -> object:
        raise NotImplementedError

    def draw(self) -> None:
        raise NotImplementedError

    def _visible_height(self) -> int:
        """Alto real de la tarjeta. No se usa `winfo_height()`: anclada al escritorio, Tk deja de enterarse de
        los cambios de tamaño y devuelve el de antes (p. ej. el desplegado), y la etiqueta salía lejos."""
        return int(self.canvas.cget("height"))

    def bind_hover(self, tag: str, text_fn, cx: float) -> None:
        """Al entrar en los elementos con `tag`, enseña `text_fn()` centrado encima de `cx`."""
        def enter(_e):
            if not self.detail.visible:
                top = self.winfo_rooty()
                self.tip.show(text_fn(), round(self.winfo_rootx() + cx), top, top + self._visible_height())
        self.canvas.tag_bind(tag, "<Enter>", enter)
        self.canvas.tag_bind(tag, "<Leave>", lambda e: self.tip.hide())

    def show_detail(self, text: str, cx: float) -> None:
        self.tip.hide()
        top = self.winfo_rooty()
        self.detail.show(text, round(self.winfo_rootx() + cx), top, top + self._visible_height())

    def hide_popups(self) -> None:
        self.tip.hide()
        self.detail.hide()

    # --- interacción ---------------------------------------------------------------------------
    def _on_press(self, e) -> None:
        self._press = (e.x_root, e.y_root, e.x_root - self.winfo_x(), e.y_root - self.winfo_y())
        self._moved = False

    def _on_motion(self, e) -> None:
        if self.locked or not self._press:
            return  # fijo: como un widget del móvil, solo se mueve en modo edición
        x0, y0, dx, dy = self._press
        if not self._moved and abs(e.x_root - x0) + abs(e.y_root - y0) < self.px(4):
            return  # temblor del ratón: todavía es un clic
        self._moved = True
        self.hide_popups()
        self.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def _on_release(self, e) -> None:
        if self._moved:
            self.app.freeze_layout()  # mover a mano = colocación libre, desde donde estaban
            x, y = self._snap(self.winfo_x()), self._snap(self.winfo_y())
            self.geometry(f"+{x}+{y}")
            self.pos_cfg.update(x=x, y=y)
            config.save(self.app.cfg)
            self.keep_at_bottom()
        else:
            self.on_click(e)
        self._press, self._moved = None, False

    def on_click(self, e) -> None:
        """Clic sin arrastrar. Las tarjetas lo sobrescriben para enseñar detalle."""

    def _on_menu(self, e) -> None:
        self.hide_popups()
        self.app.show_menu(e)
