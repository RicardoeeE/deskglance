"""Tarjeta de Claude (2 bloques): la ventana de 5 h, cuánto llevas en ella y con qué modelos.

- Aro morado: cuánto ha pasado ya de la ventana de 5 h; dentro, la hora a la que se reinicia.
  Es tiempo, no el límite del plan (ese dato no está en el portátil).
- A la derecha: tokens y mensajes desde que se abrió la ventana.
- Abajo: la mezcla de modelos en la ventana, para ver de un vistazo la norma de modelos.
- Pasar el ratón por el aro: inicio y fin de la ventana.
- Clic: se despliega (4 bloques) con el gasto por origen y modelo, y qué agentes han gastado en estas 5 h.
"""
from __future__ import annotations

import time
import tkinter.font as tkfont
from datetime import datetime

from deskglance.providers.claude_usage import format_tokens
from deskglance.ring import ring_image
from deskglance.i18n import pct, t
from deskglance.ui.card import FONT, Card

# Colores de origen distintos de los de modelo, para no confundir las dos barras.
ORIGIN_COLORS = {"Chats": "#0a84ff", "Agentes": "#ff9f0a", "Auditorías": "#ff453a", "Council": "#ff375f"}


def _hm(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


class ClaudeCard(Card):
    key = "claude"
    expandable = True

    def __init__(self, app) -> None:
        self._m: dict = {}
        super().__init__(app)

    def model_color(self, fam: str) -> str:
        pal = self.pal
        return {"Opus": pal.purple, "Sonnet": pal.cyan, "Fable": pal.yellow, "Haiku": pal.green}.get(fam, pal.sub)

    def view_key(self) -> object:
        self._m = self.app.metrics("claude_usage", stale_ok=True)
        w = self._m.get("window")
        minute = int(time.time() // 60)  # el aro avanza con el reloj aunque no haya mensajes nuevos
        if not w:
            return (None, self._m.get("today_tokens"), bool(self._m))
        return (minute, w["start"], w["tokens"], w["messages"], tuple(w["models"]), tuple(w.get("origins", [])),
                tuple((a["label"], a["tokens"]) for a in w.get("agents", [])))

    def origin_color(self, origin: str) -> str:
        pal = self.pal
        return ORIGIN_COLORS.get(origin, pal.sub)

    def draw(self) -> None:
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        w, h, _ = self.card_size(4 if self.expanded else 2)
        c.config(width=w, height=h)
        pad = px(18)
        self.draw_header("Claude", t("ventana de 5 h del plan"))
        if not m:
            c.create_text(w / 2, h / 2, text=t("Leyendo conversaciones…"), fill=pal.sub, font=(FONT, 10))
            return
        win = m.get("window")
        ring, thick = px(84), px(7)
        cx, cy = pad + ring / 2, px(92)
        if win:
            now = time.time()
            done = max(0, min(100, round(100 * (now - win["start"]) / (win["end"] - win["start"]))))
            img = ring_image(self, ring, thick, done, pal.purple, pal.track, pal.card)
            center, under = _hm(win["end"]), t("límite: reinicio") if win.get("limit") else t("reinicio")
            big = [(format_tokens(win["tokens"]), t("tokens gastados desde las {hm}", hm=_hm(win["start"]))),
                   (str(win["messages"]), t("respuestas de Claude"))]
        else:
            img = ring_image(self, ring, thick, 0, pal.purple, pal.track, pal.card)
            center, under = "—", t("sin ventana")
            big = [(format_tokens(m.get("today_tokens", 0)), t("tokens gastados hoy")),
                   ("0", t("respuestas en 5 h"))]
        self._images.append(img)
        c.create_image(cx, cy, image=img, tags="ring")
        c.create_text(cx, cy - px(7), text=center, fill=pal.txt, font=(FONT + " Semibold", 13), tags="ring")
        c.create_text(cx, cy + px(14), text=under, fill=pal.sub, font=(FONT, 8), tags="ring")
        self.bind_hover("ring", self.hover_text, cx)
        tx = pad + ring + px(20)
        for i, (value, label) in enumerate(big):
            y = px(66) + i * px(46)
            c.create_text(tx, y, text=value, anchor="w", fill=pal.txt, font=(FONT + " Semibold", 15))
            c.create_text(tx, y + px(20), text=label, anchor="w", fill=pal.sub, font=(FONT, 9))
        # Dos barras partidas: con qué modelos y desde dónde (chat, agente, auditoría).
        win = win or {}
        self._split_bar(win.get("models") or [], self.model_color, px(150), w, pad, "models")
        self._split_bar(win.get("origins") or [], self.origin_color, px(196), w, pad, "origins")
        self.bind_hover("models", lambda: t("Modelos en la ventana de 5 h"), w / 2)
        self.bind_hover("origins", lambda: t("Origen: chats, subagentes y auditorías"), w / 2)
        if self.expanded:
            self._draw_expanded(w, pad)

    def _draw_expanded(self, w: int, pad: int) -> None:
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        win = m.get("window") or {}
        c.create_line(pad, px(240), w - pad, px(240), fill=pal.track)
        week = sum(n for _, n in m.get("week", []))
        y = px(262)
        c.create_text(pad, y, text=t("Por origen y modelo"), anchor="w", fill=pal.txt, font=(FONT + " Semibold", 9))
        c.create_text(w - pad, y, text=t("hoy {a} · 7 días {b}", a=format_tokens(m.get("today_tokens", 0)), b=format_tokens(week)),
                      anchor="e", fill=pal.sub, font=(FONT, 9))
        matrix = win.get("matrix") or {}
        y += px(26)
        if not matrix:
            c.create_text(pad, y, text=t("Sin respuestas en la ventana"), anchor="w", fill=pal.sub, font=(FONT, 9))
            y += px(24)
        for origin, fams in list(matrix.items())[:4]:
            c.create_oval(pad, y - px(4), pad + px(8), y + px(4), fill=self.origin_color(origin), outline="")
            label = c.create_text(pad + px(14), y, text=t(origin), anchor="w", fill=pal.txt, font=(FONT, 9))
            detail = " · ".join(f"{t(f)} {format_tokens(n)}" for f, n in fams)
            detail = self._fit(detail, (FONT, 9), w - pad - c.bbox(label)[2] - px(12))
            c.create_text(w - pad, y, text=detail, anchor="e", fill=pal.txt, font=(FONT, 9))
            y += px(24)
        y = max(y, px(372)) + px(18)
        c.create_text(pad, y, text=t("Agentes en estas 5 h"), anchor="w", fill=pal.txt, font=(FONT + " Semibold", 9))
        y += px(26)
        agents = win.get("agents") or []
        if not agents:
            c.create_text(pad, y, text=t("Ninguno: todo el gasto es de los chats"), anchor="w", fill=pal.sub,
                          font=(FONT, 9))
        right_w = px(92)
        for a in agents[:3]:
            label = self._fit(a["label"], (FONT, 9), w - 2 * pad - right_w - px(14))
            c.create_oval(pad, y - px(4), pad + px(8), y + px(4), fill=self.origin_color(a["origin"]), outline="")
            c.create_text(pad + px(14), y, text=label, anchor="w", fill=pal.txt, font=(FONT, 9))
            c.create_text(w - pad, y, text=f"{a['model']} · {format_tokens(a['tokens'])}", anchor="e",
                          fill=pal.sub, font=(FONT, 9))
            y += px(24)

    def _fit(self, text: str, font, max_w: int) -> str:
        f = tkfont.Font(family=font[0], size=font[1])
        if f.measure(text) <= max_w:
            return text
        while text and f.measure(text + "…") > max_w:
            text = text[:-1]
        return text.rstrip() + "…"

    def _split_bar(self, parts, color_fn, by: float, w: int, pad: int, tag: str) -> None:
        c, px, pal = self.canvas, self.px, self.pal
        total = sum(n for _, n in parts)
        bx0, bx1 = pad, w - pad
        c.create_rectangle(bx0, by, bx1, by + px(6), fill=pal.track, outline="", tags=tag)
        x = bx0
        for name, n in parts:
            if total and n:
                x2 = x + (bx1 - bx0) * n / total
                c.create_rectangle(x, by, x2, by + px(6), fill=color_fn(name), outline="", tags=tag)
                x = x2
        lx, ly = bx0, by + px(20)
        if not parts:
            c.create_text(lx, ly, text=t("Sin respuestas en la ventana"), anchor="w", fill=pal.sub, font=(FONT, 9))
        limit = w - pad
        font = tkfont.Font(family=FONT, size=9)
        for name, n in parts[:4]:
            share = 100 * n / total if total else 0
            text = f"{t(name)} {pct(f'{share:.0f}') if share >= 1 else pct('<1')}"
            if lx + px(12) + font.measure(text) > limit:
                break  # no cabe: mejor una leyenda más corta que salirse de la tarjeta
            c.create_oval(lx, ly - px(4), lx + px(8), ly + px(4), fill=color_fn(name), outline="", tags=tag)
            item = c.create_text(lx + px(12), ly, text=text, anchor="w", fill=pal.txt, font=(FONT, 9), tags=tag)
            lx = c.bbox(item)[2] + px(14)

    def hover_text(self) -> str:
        win = self._m.get("window")
        if not win:
            return t("No hay ninguna ventana de 5 h abierta: empieza con el próximo mensaje")
        left = max(0, win["end"] - time.time())
        return t("Ventana {a}–{b} · quedan {h} h {m} min", a=_hm(win["start"]), b=_hm(win["end"]),
                 h=int(left // 3600), m=int(left % 3600 // 60))

    def on_click(self, e) -> None:
        self.toggle_expanded()
