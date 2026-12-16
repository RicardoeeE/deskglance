"""Tarjeta de chats de Claude (2 bloques): en qué chats se van los tokens.

- Con una ventana de 5 h abierta: los chats que más han gastado en ella. Si no: los últimos usados.
- Punto verde = chat en proceso (escribió en los últimos 2 min).
- Tokens del chat en ese periodo y qué % son de todo lo gastado en los últimos 7 días.
- Clic: se despliega (4 bloques) con hasta 10 chats y, en cada uno, su contexto (semáforo:
  ámbar desde 350 k o 2 compactaciones, rojo desde 500 k o 3), compactaciones y última actividad.
- Pie: cuándo se comprobó por última vez y si se leyó todo. Si la comprobación es vieja, lo dice en rojo.
"""
from __future__ import annotations

import time
import tkinter.font as tkfont
from datetime import datetime

from deskglance.providers.claude_usage import format_tokens
from deskglance.i18n import dec, pct, t
from deskglance.ui.card import FONT, Card

MAX_ROWS = 5
MAX_ROWS_EXPANDED = 10


def _ago(ts: float) -> str:
    s = max(0, time.time() - ts)
    if s < 90:
        return t("ahora")
    if s < 3600:
        return t("hace {n} min", n=round(s / 60))
    return t("hace {n} h", n=f"{s / 3600:.0f}")


class ChatsCard(Card):
    key = "claude_chats"
    expandable = True

    def __init__(self, app) -> None:
        self._m: dict = {}
        super().__init__(app)

    def on_click(self, e) -> None:
        self.toggle_expanded()

    def view_key(self) -> object:
        self._m = self.app.metrics("claude_usage", stale_ok=True)  # el pie avisa si está viejo
        chats = self._m.get("chats", [])
        return (int(time.time() // 15), self._m.get("checked_at"), self._m.get("complete"),
                tuple((c["title"], c["tokens"], c["active"], c.get("ctx"), c.get("compacts")) for c in chats))

    def _fit(self, text: str, font, max_w: int) -> str:
        f = tkfont.Font(family=font[0], size=font[1])
        if f.measure(text) <= max_w:
            return text
        while text and f.measure(text + "…") > max_w:
            text = text[:-1]
        return text.rstrip() + "…"

    def draw(self) -> None:
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        exp = self.expanded
        w, h, _ = self.card_size(4 if exp else 2)
        c.config(width=w, height=h)
        pad = px(18)
        mode = m.get("chats_mode")
        sub = t("más gastan en 5 h") if mode == "window" else t("últimos usados")
        self.draw_header(t("Chats de Claude"), sub)
        if not m:
            c.create_text(w / 2, h / 2, text=t("Leyendo conversaciones…"), fill=pal.sub, font=(FONT, 10))
            return
        chats = m.get("chats", [])[:MAX_ROWS_EXPANDED if exp else MAX_ROWS]
        if not chats:
            c.create_text(w / 2, h / 2, text=t("Sin chats esta semana"), fill=pal.sub, font=(FONT, 10))
        font = (FONT, 10)
        col_pct = w - pad                 # % de la semana, alineado a la derecha
        col_tok = w - pad - px(52)        # tokens
        for i, ch in enumerate(chats):
            y = px(56) + i * px(40 if exp else 28)
            tag = f"chat{i}"
            dot = pal.green if ch["active"] else pal.track
            c.create_oval(pad, y - px(4), pad + px(8), y + px(4), fill=dot, outline="", tags=tag)
            title = self._fit(ch["title"], font, int(col_tok - px(46) - (pad + px(16))))
            c.create_text(pad + px(16), y, text=title, anchor="w", fill=pal.txt, font=font, tags=tag)
            c.create_text(col_tok, y, text=format_tokens(ch["tokens"]), anchor="e", fill=pal.txt,
                          font=(FONT + " Semibold", 10), tags=tag)
            share = ch["pct_week"]
            c.create_text(col_pct, y, text=pct(dec(f"{share:.1f}")) if share < 10 else pct(f"{share:.0f}"),
                          anchor="e", fill=pal.sub, font=(FONT, 9), tags=tag)
            if exp:
                self._draw_context(ch, pad, y + px(17), tag)
            self.bind_hover(tag, lambda ch=ch: self.hover_text(ch), w / 2)
        # Pie: la comprobación de que el dato está al día.
        checked = m.get("checked_at") or 0
        age = time.time() - checked
        fresh = age < 3 * 30 and m.get("complete", False)
        if fresh:
            text, color = t("✓ al día · comprobado {hms}", hms=f"{datetime.fromtimestamp(checked):%H:%M:%S}"), pal.green
        else:
            text, color = t("⚠ sin actualizar desde {hm}", hm=f"{datetime.fromtimestamp(checked):%H:%M}"), pal.red
        c.create_text(pad, h - px(26), text=text, anchor="w", fill=color, font=("Segoe UI Symbol", 9), tags="foot")
        c.create_text(w - pad, h - px(26), text=t("% de la semana"), anchor="e", fill=pal.sub, font=(FONT, 9))
        self.bind_hover("foot", self.foot_text, w / 2)

    def light_color(self, light: str) -> str:
        pal = self.pal
        return {"red": pal.red, "amber": pal.yellow}.get(light, pal.green)

    def _draw_context(self, ch: dict, x: int, y: int, tag: str) -> None:
        """Segunda línea: punto de semáforo (relevo) + contexto, compactaciones y última actividad.

        Antes era una barra sobre 1 M, pero con 44 px apenas cambiaba de tamaño: lo que se lee es el color.
        """
        c, px, pal = self.canvas, self.px, self.pal
        x0 = x + px(16)
        d = px(7)
        color = self.light_color(ch.get("light", "green"))
        ctx = ch.get("ctx")
        c.create_oval(x0, y - d / 2, x0 + d, y + d / 2, fill=color if ctx else pal.track, outline="", tags=tag)
        bw = d - px(2)  # el texto empieza a 8 px del punto
        parts = [t("contexto {n}", n=format_tokens(ctx)) if ctx else t("contexto —")]
        if ch.get("compacts"):
            parts.append(t("{n} compact.", n=ch["compacts"]))
        parts.append(t("en proceso") if ch["active"] else _ago(ch["last"]))
        c.create_text(x0 + bw + px(8), y, text=" · ".join(parts), anchor="w", fill=color if ch.get("light") != "green"
                      else pal.sub, font=(FONT, 8), tags=tag)

    def hover_text(self, ch: dict) -> str:
        state = t("en proceso") if ch["active"] else t("última respuesta {ago}", ago=_ago(ch["last"]))
        return f"{ch['title']} · {ch['project']} · {state}"

    def foot_text(self) -> str:
        m = self._m
        newest = m.get("newest")
        last = datetime.fromtimestamp(newest).strftime("%H:%M:%S") if newest else "—"
        return t("{n} conversaciones leídas hasta el final · última respuesta registrada {last} · se comprueba cada 30 s",
                 n=m.get("files", 0), last=last)
