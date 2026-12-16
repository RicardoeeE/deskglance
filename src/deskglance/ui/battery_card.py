"""Tarjeta de baterías: un anillo por dispositivo conectado.

- Pasar el ratón: nombre y, si se sabe, cuánto le queda ("≈ 3 días").
- Clic: ficha de detalle (fuente del dato, estado, última lectura, duración estimada).
"""
from __future__ import annotations

import time
import tkinter.font as tkfont
from datetime import datetime

from deskglance.history import format_duration
from deskglance.i18n import pct, t
from deskglance.model import DeviceBattery
from deskglance.ring import ring_image
from deskglance.ui.card import BLOCK_H, FONT, GAP, SLOTS, Card

GLYPHS = {
    "raton": "", "audio": "", "teclado": "", "portatil": "",
    "telefono": "", "ordenador": "", "mando": "", "desconocido": "",
}
BOLT = ""
SOURCES = {
    "system_power": "Windows (batería del equipo)",
    "bt_pnp": "Bluetooth, vía Windows",
    "logitech_hidpp": "Receptor Logitech (HID++ 2.0)",
}


class BatteryCard(Card):
    key = "baterias"

    def __init__(self, app) -> None:
        self._devs: list[DeviceBattery] = []
        super().__init__(app)

    def ring_color(self, p: int) -> str:
        pal = self.pal
        return pal.green if p > 50 else pal.yellow if p > 20 else pal.red

    def view_key(self) -> object:
        self._devs = self.app.battery_devices()
        return [(d.device_id, d.percent, d.charging, d.plugged, self.short_remaining(d),
                 d.device_id in self.app.asleep) for d in self._devs]

    def short_remaining(self, d: DeviceBattery) -> str | None:
        """Tiempo que le queda al portátil con batería, corto para ir junto al %: "3 h", "45 min"."""
        if d.kind != "portatil" or d.charging or d.plugged:
            return None
        # Windows tarda un rato en calcularlo tras desenchufar: mientras, el del historial.
        secs = self.app.remaining_s(d)
        if not secs:
            return None
        h, m = divmod(max(1, round(secs / 60)), 60)
        return f"{h} h" if h else f"{m} min"

    def draw_plug(self, x: float, y: float, color: str, tag: str) -> None:
        """Enchufe pequeño dibujado con líneas: no depende de que la fuente de iconos lo tenga."""
        c, px = self.canvas, self.px
        c.create_line(x + px(3), y - px(6), x + px(3), y - px(3), fill=color, width=px(1.5), tags=tag)
        c.create_line(x + px(7), y - px(6), x + px(7), y - px(3), fill=color, width=px(1.5), tags=tag)
        c.create_rectangle(x + px(1), y - px(3), x + px(9), y + px(2), fill=color, outline=color, tags=tag)
        c.create_line(x + px(5), y + px(2), x + px(5), y + px(6), fill=color, width=px(1.5), tags=tag)

    def remaining_text(self, d: DeviceBattery) -> str | None:
        secs = self.app.remaining_s(d)
        return f"≈ {format_duration(secs)}" if secs else None

    def draw(self) -> None:
        c, px, pal, devs = self.canvas, self.px, self.pal, self._devs
        rows = max(1, -(-len(devs) // SLOTS))
        w, h, cell = self.card_size(rows)
        c.config(width=w, height=h)
        if not devs:
            c.create_text(w / 2, h / 2, text=t("Nada conectado"), fill=pal.sub, font=(FONT, 10))
            return
        ring, thick = px(58), px(6)
        font = (FONT + " Semibold", 10)
        for i, d in enumerate(devs):
            row, col = divmod(i, SLOTS)
            in_row = min(SLOTS, len(devs) - row * SLOTS)
            cx = px(16) + (SLOTS - in_row) * cell / 2 + col * cell + cell / 2  # filas incompletas, centradas
            cy = px(16) + row * px(BLOCK_H + GAP) + ring / 2  # cada fila, un bloque más
            tag = f"dev{i}"
            asleep = d.device_id in self.app.asleep
            color = pal.sub if asleep else self.ring_color(d.percent)  # dormido: gris, dato viejo
            img = ring_image(self, ring, thick, d.percent, color, pal.track, pal.card)
            self._images.append(img)
            c.create_image(cx, cy, image=img, tags=tag)
            c.create_text(cx, cy, text=GLYPHS.get(d.kind, GLYPHS["desconocido"]),
                          fill=pal.sub if asleep else pal.txt, font=(self.app.icon_font, 16), tags=tag)
            label = pct(d.percent)
            ty = cy + ring / 2 + px(15)
            if short := self.short_remaining(d):  # con batería: el % y lo que queda, juntos
                label += f" · {short}"
            if d.plugged and not d.charging:  # enchufado sin cargar (límite de carga): % y enchufe
                fw = tkfont.Font(family=font[0], size=font[1]).measure(label)
                left = cx - (fw + px(3) + px(10)) / 2
                c.create_text(left, ty, text=label, fill=pal.txt, anchor="w", font=font, tags=tag)
                self.draw_plug(left + fw + px(3), ty, pal.sub, tag)
            elif d.charging:  # % y rayo centrados juntos bajo el anillo
                fw = tkfont.Font(family=font[0], size=font[1]).measure(label)
                bw = tkfont.Font(family=self.app.icon_font, size=9).measure(BOLT)
                left = cx - (fw + px(3) + bw) / 2
                c.create_text(left, ty, text=label, fill=pal.txt, anchor="w", font=font, tags=tag)
                c.create_text(left + fw + px(3), ty, text=BOLT, fill=pal.green, anchor="w",
                              font=(self.app.icon_font, 9), tags=tag)
            else:
                c.create_text(cx, ty, text=label, fill=pal.sub if asleep else pal.txt, font=font, tags=tag)
            self.bind_hover(tag, lambda d=d: self.hover_text(d), cx)

    def hover_text(self, d: DeviceBattery) -> str:
        parts = [t(d.name)]
        if d.device_id in self.app.asleep:
            parts.append(t("dormido"))
        else:
            if d.charging:
                parts.append(t("cargando"))
            elif d.plugged:
                parts.append(t("enchufado, sin cargar"))
            elif d.plugged is False:
                parts.append(t("con batería"))
            if rem := self.remaining_text(d):
                parts.append(rem)
        return " · ".join(parts)

    def on_click(self, e) -> None:
        tags = [t for t in self.canvas.gettags("current") if t.startswith("dev")]
        if not tags:
            self.hide_popups()
            return
        i = int(tags[0][3:])
        if i >= len(self._devs):
            return
        if self.detail.visible and getattr(self, "_detail_for", None) == self._devs[i].device_id:
            self.detail.hide()  # segundo clic en el mismo anillo: cerrar
            return
        self._detail_for = self._devs[i].device_id  # por id: el índice cambia si cambia la lista
        d = self._devs[i]
        bbox = self.canvas.bbox(tags[0])
        self.show_detail(self.detail_text(d), (bbox[0] + bbox[2]) / 2)

    def detail_text(self, d: DeviceBattery) -> str:
        asleep = d.device_id in self.app.asleep
        if asleep:
            estado = t("dormido o apagado (último dato)")
        elif d.charging:
            estado = t("enchufado y cargando")
        elif d.plugged:
            estado = t("enchufado, sin cargar (límite de carga o llena)")
        elif d.plugged is False:
            estado = t("con batería (desenchufado)")
        else:
            estado = t("conectado")
        charge = pct(d.percent) + (t(" (estimado por voltaje)") if d.estimated else "")
        seen = self.app.last_read(d.device_id)
        hora = datetime.fromtimestamp(seen).strftime("%H:%M:%S") if seen else "—"
        hace = t(" (hace {n} min)", n=round((time.time() - seen) / 60)) if seen and time.time() - seen > 90 else ""
        rem = self.remaining_text(d)
        if d.charging or d.plugged:
            dur = "—"
        elif rem:
            dur = rem + (" (Windows)" if d.remaining_s else t(" (según el historial)"))
        else:
            dur = t("calculando: faltan datos de descarga")
        return "\n".join([
            t(d.name),
            t("Batería: {x}", x=charge),
            t("Estado: {x}", x=estado),
            t("Fuente: {x}", x=t(SOURCES.get(d.source, d.source))),
            t("Última lectura: {x}", x=hora + hace),
            t("Duración estimada: {x}", x=dur),
        ])
