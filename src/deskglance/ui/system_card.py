"""Tarjeta de sistema: CPU, RAM y disco como anillos de uso, y la red como velocidades.

Colores de uso (al revés que la batería: lleno es malo): azul hasta 60 %, amarillo hasta 85 %, rojo.
"""
from __future__ import annotations

from deskglance.providers.system_stats import format_rate
from deskglance.ring import ring_image
from deskglance.i18n import dec, pct, t
from deskglance.ui.card import FONT, Card

NET_GLYPHS = {"wifi": "", "ethernet": "", "otra": ""}


class SystemCard(Card):
    key = "sistema"

    def __init__(self, app) -> None:
        self._m: dict = {}
        super().__init__(app)

    def default_position(self, w: int, h: int) -> tuple[int, int]:
        """Debajo de la tarjeta de baterías, si la hay; si no, la posición por defecto."""
        bat = self.app.cards.get("baterias") if hasattr(self.app, "cards") else None
        if bat is not None and bat.winfo_viewable():
            return bat.winfo_x(), bat.winfo_y() + bat.winfo_height() + self.px(12)
        return super().default_position(w, h)

    def usage_color(self, p: int) -> str:
        pal = self.pal
        return pal.blue if p <= 60 else pal.yellow if p <= 85 else pal.red

    def view_key(self) -> object:
        self._m = self.app.metrics("system_stats")
        m = self._m
        # Redondeos para no repintar por cambios invisibles.
        return (m.get("cpu"), m.get("ram"), m.get("disk"), m.get("net_kind"),
                format_rate(m.get("net_down", 0)), format_rate(m.get("net_up", 0)))

    def draw(self) -> None:
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        w, h, cell = self.card_size(1)
        c.config(width=w, height=h)
        if not m:
            c.create_text(w / 2, h / 2, text=t("Leyendo…"), fill=pal.sub, font=(FONT, 10))
            return
        ring, thick = px(58), px(6)
        cy = px(16) + ring / 2
        ty = cy + ring / 2 + px(15)
        slots = [
            ("cpu", "CPU", m.get("cpu"), lambda: t("Procesador · {pct} de uso", pct=pct(m.get("cpu", 0)))),
            ("ram", "RAM", m.get("ram"), lambda: t("Memoria · {used} de {total} GB", used=dec(f"{m.get('ram_used_gb', 0):.1f}"),
                                                   total=dec(f"{m.get('ram_total_gb', 0):.1f}"))),
            ("disk", m.get("disk_name", "C:"), m.get("disk"),
             lambda: t("Disco {name} · {free} GB libres de {total}", name=m.get("disk_name", "C:"),
                       free=f"{m.get('disk_free_gb', 0):.0f}", total=f"{m.get('disk_total_gb', 0):.0f}")),
        ]
        for i, (tag, short, value, hover) in enumerate(slots):
            cx = px(16) + i * cell + cell / 2
            if value is None:
                continue
            img = ring_image(self, ring, thick, value, self.usage_color(value), pal.track, pal.card)
            self._images.append(img)
            c.create_image(cx, cy, image=img, tags=tag)
            c.create_text(cx, cy, text=short, fill=pal.txt, font=(FONT + " Semibold", 10), tags=tag)
            c.create_text(cx, ty, text=pct(value), fill=pal.txt, font=(FONT + " Semibold", 10), tags=tag)
            self.bind_hover(tag, hover, cx)
        # Red: icono del tipo de conexión y las dos velocidades debajo.
        cx = px(16) + 3 * cell + cell / 2
        kind = m.get("net_kind")
        icon = NET_GLYPHS.get(kind, NET_GLYPHS["otra"]) if kind else ""  # sin red
        c.create_text(cx, cy - px(10), text=icon, fill=pal.txt if kind else pal.sub,
                      font=(self.app.icon_font, 18), tags="net")
        down, up = format_rate(m.get("net_down", 0)), format_rate(m.get("net_up", 0))
        # "Segoe UI Symbol": si no, Windows pinta las flechas con la fuente de emojis (en color).
        arrows = ("Segoe UI Symbol", 9)
        c.create_text(cx, cy + px(16), text=f"↓ {down}", fill=pal.txt, font=arrows, tags="net")
        c.create_text(cx, ty, text=f"↑ {up}", fill=pal.sub, font=arrows, tags="net")
        name = m.get("net_name") or t("Sin conexión")
        self.bind_hover("net", lambda: t("Red · {name}", name=name) if kind else t("Sin conexión a la red"), cx)
