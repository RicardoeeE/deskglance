"""Tarjeta del Segundo cerebro: un widget que cambia según el momento (ADR-0010) y en el que el ahora manda (ADR-0013).

Arriba, siempre en el mismo sitio y con el mismo tamaño, el bloque «Ahora»:
- **En marcha** (hay bloque abierto): fondo del color del grupo, qué haces en dos líneas y cuánto llevas en grande.
  Debajo, lo siguiente de la agenda.
- **Empezando** (bloque abierto hace < 5 min y el Cerebro da `previstoMin`): igual, pero si lo previsto no cabe antes de
  lo siguiente, un aviso ámbar en lugar de «Después».
- **Libre** (nada en marcha): fondo gris, «Nada en marcha» y, en grande, el hueco hasta lo siguiente. Debajo, las tareas.
Clic: se despliega (4 bloques) con «Hoy» y «La semana» por grupo, como el Cerebro móvil, y en libre con una pestaña por
grupo de tareas. Los colores por categoría son los del móvil.

Acciones (ADR-0012): «■ Parar» en la banda cierra el bloque, aunque se abriera en el móvil, y «▶» en una tarea abre un
bloque con ella. Hacen falta dos toques en 4 s, para no hacerlo sin querer. Escribe el servidor del Cerebro.
Cambiar de actividad: fichas rápidas como las del
móvil (Descanso, Comer…, dos toques) y «✎ Otro…», una ventanita con qué haces y el modo (grupo). Un «abro» con un bloque
abierto cierra el anterior (regla del Cerebro), así que es «cierra esto y empieza».
"""
from __future__ import annotations

import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime

from deskglance.providers.cerebro import INK_ON_COLOR, color_of, enviar, hmm
from deskglance.i18n import dec, t
from deskglance.ui.card import FONT, Card

START_WINDOW_MIN = 5   # minutos en los que un bloque recién abierto se ve como «empezando»
STALE_H = 3            # horas sin que el Cerebro cargue: el pie avisa
ROWS_LIBRE = 3
BAND = 112             # alto del bloque «Ahora», igual en los tres modos
CONFIRM_S = 4          # segundos para el segundo toque de una acción
# Fichas rápidas: las del móvil (RAPIDOS de movil.html) menos «Ordenar», para que quepan en una fila; sin tope.
RAPIDOS = [("Descanso", "Descanso"), ("Comer", "Casa"), ("Cocinar", "Casa"), ("Pausa", "Descanso")]
# Modos (grupos) que se pueden elegir en «✎ Otro…»: los del móvil (GRQ) y los que faltan del Cerebro.
MODOS = ["Estudio", "Proyecto", "Trabajo", "Casa", "Descanso", "Gestiones", "Salud", "Ocio", "Sistema", "Aprender",
         "Leer", "Uni", "Desplazamiento", "Procrastinar"]


def guess_group(text: str) -> str:
    """El grupo que propone el móvil para un texto libre (guessG de movil.html)."""
    low = text.lower()
    rules = [(r"dormir|siesta", "Dormir"),
             (r"repaso|examen|estudi|apuntes|ejercicio", "Estudio"),
             (r"reunión|turno|cliente", "Trabajo"), (r"^ir |salir de casa|trayecto", "Desplazamiento"),
             (r"gym|estira|correr|entreno", "Salud"), (r"comida|cena|desayuno|casa|limpi|lavar|ordenar|aspirar", "Casa"),
             (r"descanso", "Descanso"), (r"copia|auditor", "Sistema")]
    import re
    return next((g for pat, g in rules if re.search(pat, low)), "Proyecto")


def _fit(text: str, font: tuple, max_w: int) -> str:
    f = tkfont.Font(family=font[0], size=font[1])
    if f.measure(text) <= max_w:
        return text
    while text and f.measure(text + "…") > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def _fit_lines(text: str, font: tuple, max_w: int, lines: int = 2) -> str:
    """Parte el texto por palabras en `lines` líneas como mucho; la última acaba en «…» si no cabe todo."""
    f = tkfont.Font(family=font[0], size=font[1])
    words, out = text.split(), []
    while words and len(out) < lines - 1:
        n = len(words)
        while n > 1 and f.measure(" ".join(words[:n])) > max_w:
            n -= 1
        out.append(_fit(" ".join(words[:n]), font, max_w))
        words = words[n:]
    if words:
        out.append(_fit(" ".join(words), font, max_w))
    return "\n".join(out)


def _until(s: dict) -> str:
    if s.get("manana"):
        return t("mañana {hm}", hm=s["hora"])
    return t("en {x}", x=_gap(s["en_min"]))


def _gap(n: int) -> str:
    return t("{n} min", n=n) if n < 60 else t("{h} h {m}", h=n // 60, m=f"{n % 60:02d}")


def _hours(h) -> str:
    if not h:
        return ""
    return t("{n} min", n=round(h * 60)) if h < 1 else t("{n} h", n=dec(f"{h:g}"))


class CerebroCard(Card):
    key = "cerebro"
    expandable = True

    def __init__(self, app) -> None:
        self._m: dict = {}
        self._tab: str | None = None
        self._confirm: tuple[str, float] | None = None   # acción a la espera del segundo toque
        self._busy: str | None = None                    # texto mientras se envía o tras un error
        self._failed = False                             # ¿`_busy` es un error?
        self._result: tuple[bool, str] | None = None
        self._otro: tk.Toplevel | None = None
        super().__init__(app)

    # --- datos y estado ------------------------------------------------------------------------
    def view_key(self) -> object:
        self._m = self.app.metrics("cerebro", stale_ok=True)
        conf = self._confirm[0] if self._confirm and time.time() - self._confirm[1] < CONFIRM_S else None
        return (int(time.time() // 30), self._tab, conf, self._busy,
                repr(sorted((k, v) for k, v in self._m.items() if k != "leido")))

    def state(self) -> str:
        ab = self._m.get("abierto")
        if not ab:
            return "libre"
        if ab.get("previsto") and ab["min"] < START_WINDOW_MIN:
            return "empezando"
        return "en_marcha"

    # --- acciones (ADR-0012) -------------------------------------------------------------------
    def _armed(self, key: str) -> bool:
        return bool(self._confirm and self._confirm[0] == key and time.time() - self._confirm[1] < CONFIRM_S)

    def _act(self, key: str) -> None:
        """Primer toque: pide confirmación. Segundo toque en 4 s: envía en un hilo (la UI no se congela)."""
        if self._busy and not self._failed:
            return
        if not self._armed(key):
            self._confirm, self._busy, self._failed = (key, time.time()), None, False
            self.render(force=True)
            self.after(CONFIRM_S * 1000 + 100, lambda: self.render(force=True))
            return
        self._confirm = None
        if key == "parar":
            self._send("cierro", {}, t("Parando…"))
        elif key.startswith("rapido:"):
            nombre, grupo = RAPIDOS[int(key.split(":")[1])]
            self._send("abro", {"nombre": nombre, "grupo": grupo}, t("Empezando…"))
        else:
            tk_ = self._m.get("tareas", {}).get(self._tab, [])[int(key.split(":")[1])]
            grupo = tk_["grupo"] if tk_["grupo"] in ("Estudio", "Trabajo") else "Proyecto"
            self._send("abro", {"nombre": tk_["texto"][:80], "grupo": grupo,
                                "clave": f"{tk_['proyecto']}::{tk_['texto']}"[:300]}, t("Empezando…"))

    def _send(self, tipo: str, campos: dict, busy: str) -> None:
        self._busy, self._result, self._failed = busy, None, False
        threading.Thread(target=lambda: setattr(self, "_result", enviar(tipo, **campos)), daemon=True).start()
        self.render(force=True)
        self.after(200, self._check_result)

    def _check_result(self) -> None:
        if self._result is None:
            self.after(200, self._check_result)
            return
        ok, msg = self._result
        self._busy, self._failed = (None, False) if ok else (t("No se pudo: {msg}", msg=t(msg)), True)
        names = [p.name for p in self.app.providers]
        if ok and "cerebro" in names:
            self.app.wakers[names.index("cerebro")].set()  # vuelve a leer el Cerebro ya
        if not ok:
            self.after(6000, lambda: (setattr(self, "_busy", None), self.render(force=True)))
        self.render(force=True)

    def on_click(self, e) -> None:
        tags = self.canvas.gettags("current")
        act = next((x[4:] for x in tags if x.startswith("act:")), None)
        if act == "otro":
            self._open_otro()
            return
        if act:
            self._act(act)
            return
        tab = next((x[4:] for x in tags if x.startswith("tab:")), None)
        if tab:
            self._tab = tab
            self.render(force=True)
            return
        self.toggle_expanded()

    def _open_otro(self) -> None:
        """Ventanita con foco (la tarjeta no lo coge: WS_EX_NOACTIVATE): qué haces y el modo. Enter empieza, Esc cierra."""
        if self._otro is not None and self._otro.winfo_exists():
            self._otro.lift()
            self._otro.focus_force()
            return
        pal, px = self.pal, self.px
        win = self._otro = tk.Toplevel(self)
        win.title(t("Empezar en el Cerebro"))
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg=pal.card, padx=px(14), pady=px(12))
        ab = self._m.get("abierto")
        tk.Label(win, text=t("Cierra «{what}» y empieza:", what=ab["que"]) if ab else t("¿Qué empiezas?"), bg=pal.card, fg=pal.sub,
                 font=(FONT, 10), anchor="w").pack(fill="x")
        texto = tk.StringVar()
        entry = tk.Entry(win, textvariable=texto, font=(FONT, 12), width=30, bg=pal.pill, fg=pal.txt,
                         insertbackground=pal.txt, relief="flat")
        entry.pack(fill="x", pady=(px(6), px(10)), ipady=px(4))
        tk.Label(win, text=t("Modo"), bg=pal.card, fg=pal.sub, font=(FONT, 10), anchor="w").pack(fill="x")
        grupo = tk.StringVar(value="")
        tocado = {"modo": False}
        rejilla = tk.Frame(win, bg=pal.card)
        rejilla.pack(fill="x", pady=(px(4), px(10)))
        botones = {}

        def pinta() -> None:
            for g, b in botones.items():
                on = g == grupo.get()
                b.configure(bg=color_of(g) if on else pal.pill, fg=INK_ON_COLOR if on else pal.txt,
                            activebackground=color_of(g))

        def elige(g: str) -> None:
            grupo.set(g)
            tocado["modo"] = True
            pinta()

        for i, g in enumerate(MODOS):
            b = tk.Button(rejilla, text=t(g), font=(FONT, 9), relief="flat", bd=0, padx=px(8), pady=px(3),
                          cursor="hand2", command=lambda g=g: elige(g))
            b.grid(row=i // 5, column=i % 5, sticky="ew", padx=px(2), pady=px(2))
            botones[g] = b

        def al_escribir(*_) -> None:
            if not tocado["modo"]:  # mientras no elijas, propone el modo como el móvil
                grupo.set(guess_group(texto.get()) if texto.get().strip() else "")
                pinta()

        texto.trace_add("write", al_escribir)
        aviso = tk.Label(win, text="", bg=pal.card, fg=pal.red, font=(FONT, 9), anchor="w")
        aviso.pack(fill="x")

        def empezar(_=None) -> None:
            que, g = texto.get().strip(), grupo.get()
            if not que:
                aviso.config(text=t("Escribe qué vas a hacer."))
                return
            if g not in MODOS and g != "Dormir":
                aviso.config(text=t("Elige un modo."))
                return
            win.destroy()
            self._send("abro", {"nombre": que[:80], "grupo": g}, t("Empezando…"))

        pie = tk.Frame(win, bg=pal.card)
        pie.pack(fill="x", pady=(px(6), 0))
        tk.Button(pie, text=t("Cancelar"), font=(FONT, 10), relief="flat", bg=pal.pill, fg=pal.txt,
                  command=win.destroy).pack(side="right", padx=(px(6), 0))
        tk.Button(pie, text=t("▶ Empezar"), font=(FONT + " Semibold", 10), relief="flat", bg=pal.txt, fg=pal.card,
                  command=empezar).pack(side="right")
        win.bind("<Return>", empezar)
        win.bind("<Escape>", lambda _: win.destroy())
        pinta()
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_reqwidth()) // 2
        y = max(0, self.winfo_rooty() - win.winfo_reqheight() - px(40))
        win.geometry(f"+{max(0, x)}+{y}")
        win.focus_force()
        entry.focus_set()

    # --- dibujo --------------------------------------------------------------------------------
    def _rrect(self, x1, y1, x2, y2, r, **kw) -> int:
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(pts, smooth=True, **kw)

    def draw(self) -> None:
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        st = self.state()
        blocks = 4 if self.expanded else 2   # en marcha: banda + «Cambiar a»
        w, h, _ = self.card_size(blocks)
        c.config(width=w, height=h)
        if not m:
            self.draw_header(t("Segundo cerebro"), "")
            c.create_text(w / 2, h / 2, text=t("Leyendo el Cerebro…"), fill=pal.sub, font=(FONT, 11))
            return
        y = self._draw_free(w, h) if st == "libre" else self._draw_running(w, h, st == "empezando")
        if self.expanded:
            y = self._draw_groups(t("Hoy"), t("{a} apuntado · {b} sin apuntar", a=hmm(sum(v for _, v in m.get("hoy", []))),
                                             b=hmm(m.get("sin_apuntar", 0))), m.get("hoy", []), y + px(8), w, h)
            days = m.get("semana_dias", 0)
            self._draw_groups(t("La semana"), t("{n} días con datos" if days != 1 else "{n} día con datos", n=days),
                              m.get("semana", []), y + px(10), w, h)
            self._draw_foot(w, h)

    def _draw_next(self, y: int, w: int) -> None:
        """Fila «Después  20:00 Electricidad  [en 11 min]»."""
        c, px, pal = self.canvas, self.px, self.pal
        pad = px(18)
        s = self._m.get("siguiente")
        if not s:
            c.create_text(pad, y, text=t("Nada más en la agenda"), anchor="w", fill=pal.sub, font=(FONT, 10))
            return
        label = c.create_text(pad, y, text=t("Después"), anchor="w", fill=pal.sub, font=(FONT, 10))
        pill = _until(s)
        pf = (FONT + " Semibold", 9)
        pw = tkfont.Font(family=pf[0], size=pf[1]).measure(pill) + px(14)
        soon = not s.get("manana") and s["en_min"] <= 15
        self._rrect(w - pad - pw, y - px(9), w - pad, y + px(9), px(9), fill=pal.pill, outline="")
        c.create_text(w - pad - pw / 2, y, text=pill, fill=pal.red if soon else pal.txt, font=pf)
        x0 = c.bbox(label)[2] + px(8)
        c.create_text(x0, y, anchor="w", fill=pal.txt, font=(FONT, 10),
                      text=_fit(f"{s['hora']} {s['titulo']}", (FONT, 10), int(w - pad - pw - px(8) - x0)))

    def _draw_chips(self, y: int, w: int, title: str) -> int:
        """«Cambiar a» / «Empezar»: fichas rápidas (dos toques) y «✎ Otro…» (abre la ventanita). Devuelve la y siguiente."""
        c, px, pal = self.canvas, self.px, self.pal
        pad = px(18)
        busy = self._busy if self._busy and (self._failed or not self._m.get("abierto")) else None
        c.create_text(pad, y, anchor="w", fill=pal.red if busy and self._failed else pal.sub,
                      font=(FONT, 9), text=_fit(busy or title, (FONT, 9), w - 2 * pad))
        y += px(22)
        cf = (FONT, 9)
        fnt = tkfont.Font(family=cf[0], size=cf[1])
        x = pad
        items = [(f"act:rapido:{i}", t("¿Seguro?") if self._armed(f"rapido:{i}") else t(n), g)
                 for i, (n, g) in enumerate(RAPIDOS)] + [("act:otro", t("✎ Otro…"), None)]
        # Estilo: si caben en una fila, ocupan todo el ancho (el hueco sobrante se reparte como relleno);
        # si no, saltan de línea como antes.
        gap = px(5)
        widths = [fnt.measure(text) for _, text, _ in items]
        spare = (w - 2 * pad) - sum(widths) - gap * (len(items) - 1)
        inner = spare / len(items) if spare >= px(10) * len(items) else px(18)
        for (tag, text, g), tw0 in zip(items, widths):
            tw = tw0 + inner
            if x + tw > w - pad + 1:
                x, y = pad, y + px(24)
            armed = self._armed(tag[4:])
            self._rrect(x, y - px(10), x + tw, y + px(10), px(10),
                        fill=color_of(g) if armed and g else pal.pill, outline="", tags=tag)
            c.create_text(x + tw / 2, y, text=text, fill=INK_ON_COLOR if armed and g else pal.txt, font=cf, tags=tag)
            if g:
                self.bind_hover(tag, lambda n=text, g=g: t("{name} ({group}) · dos toques: cierra lo que tengas y empieza",
                                                          name=n, group=t(g)), w / 2)
            x += tw + gap
        return y + px(14)

    def _draw_now(self, w: int, bg: str, fg: str, sub: str, name: str, big: str, meta: str, on: bool) -> None:
        """El bloque «Ahora» (ADR-0013): mismo sitio y tamaño en los tres modos. Deja libre la esquina de arriba a la derecha."""
        c, px = self.canvas, self.px
        pad = px(18)
        c.create_rectangle(0, 0, w, px(BAND), fill=bg, outline="", tags="band")
        c.create_oval(pad, px(21) - px(4), pad + px(8), px(21) + px(4), fill=fg if on else "", outline=fg, width=px(1.5),
                      tags="band")
        c.create_text(pad + px(14), px(21), anchor="w", fill=fg, font=(FONT + " Semibold", 9), tags="band",
                      text=t("AHORA") + " " + ("▴" if self.expanded else "▾"))
        right = w - pad
        if big:
            # «0:33» va más grande que «40 min» o «1 h 11»: las palabras ocupan más.
            size = 28 if ":" in big else 22
            item = c.create_text(right, px(58), text=big, anchor="e", fill=fg, font=(FONT + " Semibold", size), tags="band")
            right = c.bbox(item)[0] - px(10)
        nf = (FONT + " Semibold", 12)
        c.create_text(pad, px(58), anchor="w", fill=fg, font=nf, tags="band", text=_fit_lines(name, nf, int(right - pad)))
        c.create_text(pad, px(94), anchor="w", fill=sub, font=(FONT + " Semibold", 9), tags="band",
                      text=_fit(meta, (FONT + " Semibold", 9), w - 2 * pad))

    def _draw_running(self, w: int, h: int, starting: bool) -> int:
        """En marcha y empezando: qué haces, cuánto llevas y desde cuándo. Devuelve la y siguiente."""
        c, px, ab = self.canvas, self.px, self._m["abierto"]
        pad, band = px(18), px(BAND)
        col = color_of(ab["grupo"])
        sub = [t(ab["grupo"] or "Sin grupo"), t("desde las {hm}", hm=ab["desde"])]
        prev = ab.get("previsto")
        if prev:
            over = ab["min"] - prev
            sub.append(t("te has pasado {x}", x=hmm(over)) if over > 0 else t("de {x} previstos", x=hmm(prev)))
        self._draw_now(w, col, INK_ON_COLOR, INK_ON_COLOR, ab.get("tarea") or ab["que"], hmm(ab["min"]),
                       " · ".join(sub), on=True)
        # «■ Parar» (ADR-0012): dos toques; mientras envía o si falla, el texto lo dice
        bf = (FONT + " Semibold", 9)
        label = _fit(self._busy or (t("¿Parar? Toca otra vez") if self._armed("parar") else t("■ Parar")), bf,
                     w - 2 * pad - px(90))
        bw = tkfont.Font(family=bf[0], size=bf[1]).measure(label) + px(16)
        self._rrect(w - pad - bw, px(21) - px(11), w - pad, px(21) + px(11), px(11), fill=INK_ON_COLOR,
                    outline="", tags="act:parar")
        c.create_text(w - pad - bw / 2, px(21), text=label, fill=col, font=bf, tags="act:parar")
        self.bind_hover("band", self._source_text, w / 2)

        s = self._m.get("siguiente")
        if starting and s and not s.get("manana") and s["en_min"] < prev - ab["min"]:
            # Ámbar del móvil («Recuerda ahora»): se lee igual con tema claro y oscuro.
            self._rrect(pad, band + px(10), w - pad, band + px(54), px(7), fill="#3A2A12", outline="")
            c.create_text(pad + px(10), band + px(32), anchor="w", fill="#F7D9A6", font=(FONT, 9),
                          width=w - 2 * pad - px(20),
                          text=t("No cabe: a las {hm} tienes {title}. Te quedan {n} min.", hm=s["hora"],
                                 title=_fit(s["titulo"], (FONT, 9), px(170)), n=s["en_min"]))
            y = band + px(74)
        else:
            self._draw_next(band + px(24), w)
            y = band + px(56)
        return self._draw_chips(y if self.expanded else h - px(46), w, t("Cambiar a (cierra esto y empieza)"))

    def _draw_free(self, w: int, h: int) -> int:
        """Libre: «Nada en marcha», el hueco hasta lo siguiente y las tareas para empezar. Devuelve la y siguiente."""
        c, px, pal, m = self.canvas, self.px, self.pal, self._m
        pad, band = px(18), px(BAND)
        s = m.get("siguiente")
        if s and not s.get("manana"):
            big, meta = _gap(s["en_min"]), t("libre hasta las {hm}, {title}", hm=s["hora"], title=s["titulo"])
        elif s:
            big, meta = "", t("Nada más hoy · {when} {title}", when=_until(s), title=s["titulo"])
        else:
            big, meta = "", t("Nada más en la agenda")
        self._draw_now(w, pal.pill, pal.txt, pal.sub, t("Nada en marcha"), big, meta, on=False)
        c.create_text(w - pad, px(21), text=datetime.now().strftime("%H:%M"), anchor="e", fill=pal.sub, font=(FONT, 9),
                      tags="band")
        rest = [e for e in m.get("queda_hoy", []) if not s or e["hora"] != s["hora"] or e["titulo"] != s["titulo"]]
        self.bind_hover("band", lambda: t("Queda hoy: {x}", x=" · ".join(f"{e['hora']} {e['titulo']}" for e in rest))
                        if rest else self._source_text(), w / 2)

        tasks = m.get("tareas", {})
        groups = list(tasks)
        if self._tab not in groups:
            self._tab = groups[0] if groups else None
        y = band + px(16)
        if self.expanded and groups:  # una pestaña por cada grupo que tenga tareas
            x, y = pad, band + px(20)
            tf = (FONT, 9)
            for g in groups:
                on = g == self._tab
                tw = tkfont.Font(family=tf[0], size=tf[1]).measure(t(g)) + px(18)
                self._rrect(x, y - px(10), x + tw, y + px(10), px(10), fill=color_of(g) if on else pal.pill,
                            outline="", tags=f"tab:{g}")
                c.create_text(x + tw / 2, y, text=t(g), fill=INK_ON_COLOR if on else pal.sub,
                              font=(FONT + " Semibold", 9) if on else tf, tags=f"tab:{g}")
                x += tw + px(6)
            y += px(24)
        rows = tasks.get(self._tab, []) if self._tab else []
        for i, task in enumerate(rows[:ROWS_LIBRE]):
            tag = f"act:empezar:{i}"
            armed = self._armed(f"empezar:{i}")
            # El «▶» hace de punto del grupo: un solo icono que dice qué es y que se puede empezar.
            c.create_text(pad + px(3), y, text="▶", fill=color_of(task["grupo"]) if pal.name == "oscuro" else pal.sub,
                          font=("Segoe UI Symbol", 9), tags=tag)
            est = c.create_text(w - pad, y, text=_hours(task["h"]), anchor="e", fill=pal.sub, font=(FONT, 10), tags=tag)
            right = c.bbox(est)[0] - px(8) if task["h"] else w - pad
            txt = (self._busy or t("¿Empezar ya? Toca otra vez")) if armed else \
                f"{task['proyecto'].split('-')[0]} · {task['texto']}"
            c.create_text(pad + px(14), y, anchor="w", fill=pal.txt, tags=tag,
                          font=(FONT + " Semibold", 10) if armed else (FONT, 10),
                          text=_fit(txt, (FONT, 10), int(right - pad - px(14))))
            self.bind_hover(tag, lambda task=task: t("{project}: {task} · dos toques para empezar el cronómetro",
                                                      project=task["proyecto"], task=task["texto"]), w / 2)
            y += px(21)
        if not rows:
            c.create_text(pad, y, anchor="w", fill=pal.sub, font=(FONT, 10), text=t("Sin tareas pendientes"))
            y += px(21)
        return self._draw_chips(y + px(4) if self.expanded else h - px(46), w, t("O empieza otra cosa"))

    def _draw_groups(self, title: str, sub: str, items: list, y: int, w: int, h: int) -> int:
        """Sección del desplegado: título y hasta 8 grupos en dos columnas, con su tiempo; menos si no caben sobre el pie."""
        c, px, pal = self.canvas, self.px, self.pal
        pad = px(18)
        c.create_line(pad, y, w - pad, y, fill=pal.track)
        y += px(16)
        c.create_text(pad, y, text=title, anchor="w", fill=pal.txt, font=(FONT + " Semibold", 10))
        c.create_text(w - pad, y, text=sub, anchor="e", fill=pal.sub, font=(FONT, 9))
        y += px(22)
        if not items:
            c.create_text(pad, y, text=t("Sin tramos"), anchor="w", fill=pal.sub, font=(FONT, 10))
            return y + px(10)
        colw = (w - 2 * pad - px(16)) / 2
        fit_rows = max(1, int((h - px(38) - y) // px(20)) + 1)
        shown = items[:2 * min(4, fit_rows)]
        for i, (g, mins) in enumerate(shown):
            x = pad + (i % 2) * (colw + px(16))
            yy = y + (i // 2) * px(20)
            c.create_oval(x, yy - px(3), x + px(6), yy + px(3), fill=color_of(g), outline="")
            c.create_text(x + px(12), yy, text=t(g), anchor="w", fill=pal.txt, font=(FONT, 10))
            c.create_text(x + colw, yy, text=hmm(mins), anchor="e", fill=pal.sub, font=(FONT, 10))
        return y + ((len(shown) + 1) // 2 - 1) * px(20) + px(10)

    def _draw_foot(self, w: int, h: int) -> None:
        c, px, pal = self.canvas, self.px, self.pal
        gen = self._m.get("generado") or ""
        try:
            age_h = (datetime.now() - datetime.strptime(gen, "%Y-%m-%d %H:%M")).total_seconds() / 3600
        except ValueError:
            age_h = None
        if age_h is not None and age_h < STALE_H:
            text, color = t("Cerebro cargado a las {hm}", hm=gen[11:16]), pal.sub
        else:
            text, color = t("⚠ el Cerebro no carga desde {when}", when=gen[5:16] or "—"), pal.red
        c.create_text(px(18), h - px(20), text=text, anchor="w", fill=color, font=("Segoe UI Symbol", 9))
        c.create_text(w - px(18), h - px(20), text=t("■ ▶ y fichas con dos toques"), anchor="e", fill=pal.sub, font=(FONT, 9))

    def _source_text(self) -> str:
        gen = (self._m.get("generado") or "—")[11:16]
        return t("Dato del Cerebro de las {hm}. Si ya cerraste el bloque, saldrá al recargar.", hm=gen)
