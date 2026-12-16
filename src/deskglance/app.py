"""deskglance: widgets fijos en el escritorio de Windows (baterías, sistema, Claude y Segundo cerebro), estilo iPad.

Cómo está montado
-----------------
- **App** (esta clase) es la ventana raíz de tkinter, pero invisible: coordina. Las tarjetas que se
  ven (`ui/battery_card.py`, `ui/system_card.py`, `ui/claude_card.py`, `ui/chats_card.py`, `ui/cerebro_card.py`) son ventanas
  hijas, cada una anclada al escritorio.
- **Hilos:** cada provider se sondea en su propio hilo a su ritmo y deja el resultado en una cola.
  La interfaz solo vive en el hilo principal: cada 500 ms vacía la cola y avisa a las tarjetas,
  que repintan solo si cambia algo visible. Un provider lento nunca congela nada.
- **Solo lo conectado:** un % de algo desconectado es el último dato guardado, no el real.
  Excepción: los Logitech se duermen solos; se muestran atenuados con su último dato durante
  `SLEEP_GRACE_S` y luego se ocultan.
- **Datos caducados:** si un provider falla, su último dato bueno vale 3 intervalos; luego se retira.
- **Historial y avisos:** cada lectura de batería pasa por `history.py` (CSV local y tiempo
  restante) y por los avisos de batería baja (`notify.py`, 20 % y 10 %, una vez por umbral).
- **Tema:** cada 30 s mira si Windows está en claro u oscuro (`theme.py`) y repinta si cambió.
- **Tarjetas opcionales:** las de Claude y la del Segundo cerebro no salen hasta que hay datos suyos (`OPTIONAL`): quien no
  los use no ve tarjetas vacías. Desde la primera vez quedan visibles, y en el menú se pueden poner o quitar.
- **Colocación:** la app coloca todas las tarjetas con una rejilla común (`LAYOUTS`): mismo ancho,
  alto en bloques, 12 px entre ellas y 24 px de margen. Si se mueve una a mano, pasa a "libre".
"""
from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from deskglance import autostart, config, desktop, i18n, notify, theme
from deskglance.history import History, format_duration
from deskglance.i18n import pct, t
from deskglance.model import DeviceBattery, ProviderResult
from deskglance.providers.bt_pnp import BtPnpProvider
from deskglance.providers.cerebro import CerebroProvider
from deskglance.providers.claude_usage import ClaudeUsageProvider
from deskglance.providers.logitech_hidpp import LogitechHidppProvider
from deskglance.providers.system_power import SystemPowerProvider
from deskglance.providers.system_stats import SystemStatsProvider
from deskglance.ui.battery_card import BatteryCard
from deskglance.ui.card import GAP, MARGIN
from deskglance.ui.cerebro_card import CerebroCard
from deskglance.ui.chats_card import ChatsCard
from deskglance.ui.claude_card import ClaudeCard
from deskglance.ui.system_card import SystemCard

log = logging.getLogger("deskglance")

SLEEP_GRACE_S = 10 * 60
SLEEPY_SOURCES = {"logitech_hidpp"}  # fuentes cuyos dispositivos se duermen solos
STALE_INTERVALS = 3
BATTERY_PROVIDERS = {"system_power", "bt_pnp", "logitech_hidpp"}
ALERT_THRESHOLDS = (20, 10)
THEME_CHECK_MS = 30_000

# Colocación: (nombre, lado, alineación, columnas). La columna 0 va pegada al borde; cada una se lista
# de arriba abajo. Las tarjetas que no existen u ocultas se saltan sin dejar hueco.
ORDER = ["baterias", "sistema", "claude", "claude_chats", "cerebro", "estudio", "casa"]
LAYOUTS = {
    "derecha": ("Columna derecha", "right", "top", [ORDER]),
    "abajo_der": ("Esquina inferior derecha", "right", "bottom",
                  [["casa", "baterias", "sistema"], ["claude", "claude_chats", "cerebro", "estudio"]]),
    "abajo_izq": ("Esquina inferior izquierda", "left", "bottom",
                  [["casa", "baterias", "sistema"], ["claude", "claude_chats", "cerebro", "estudio"]]),
}
CARD_LABELS = {"baterias": "Widget de baterías", "sistema": "Widget de sistema", "claude": "Widget de Claude",
               "claude_chats": "Widget de chats de Claude", "cerebro": "Widget del Segundo cerebro"}


OPTIONAL = {"claude": "claude_usage", "claude_chats": "claude_usage", "cerebro": "cerebro"}  # tarjeta -> su provider


def make_providers() -> list:
    bt = BtPnpProvider()
    bt.interval_s = 15.0  # leerlo cuesta ~30 ms: nos enteramos antes de (des)conexiones
    return [SystemPowerProvider(), bt, LogitechHidppProvider(), SystemStatsProvider(), ClaudeUsageProvider(),
            CerebroProvider()]


def _poll_loop(provider, out: queue.Queue, wake: threading.Event) -> None:
    while True:
        out.put(provider.poll())
        wake.wait(provider.interval_s)  # espera el intervalo, o menos si piden "actualizar ya"
        wake.clear()


class LowBatteryAlerts:
    """Avisa una vez al cruzar cada umbral. Se rearma al cargar o al subir 5 puntos por encima."""

    def __init__(self, app: "App") -> None:
        self.app = app
        self.sent: dict[str, set[int]] = {}

    def check(self, devs: list[DeviceBattery]) -> None:
        if not self.app.cfg["alerts"]:
            return
        for d in devs:
            if d.device_id in self.app.asleep or d.percent is None:
                continue
            sent = self.sent.setdefault(d.device_id, set())
            if d.charging or d.plugged:
                sent.clear()
                continue
            sent -= {lim for lim in ALERT_THRESHOLDS if d.percent > lim + 5}
            due = [lim for lim in ALERT_THRESHOLDS if d.percent <= lim and lim not in sent]
            if not due:
                continue
            sent.update(due)
            rem = self.app.remaining_s(d)
            extra = t(" Le queda ≈ {rem}.", rem=format_duration(rem)) if rem else ""
            log.info("aviso de batería baja: %s %s %%", d.name, d.percent)
            notify.show(self.app.hwnd(), t("Batería baja"), t("{name}: {pct}.", name=t(d.name), pct=pct(d.percent)) + extra)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.withdraw()  # la raíz no se ve: solo coordina
        self.title("deskglance")
        self.cfg = config.load()
        i18n.set_language(self.cfg["language"])
        self.s = self.winfo_fpixels("1i") / 96  # escala del monitor (1.0 = 100 %)
        self.icon_font = "Segoe Fluent Icons" if "Segoe Fluent Icons" in tkfont.families() else "Segoe MDL2 Assets"
        self.palette = theme.current()
        self.history = History(config.config_dir() / "historial.csv")
        self.alerts = LowBatteryAlerts(self)
        self.providers = make_providers()
        self.intervals = {p.name: p.interval_s for p in self.providers}
        self.results: dict[str, ProviderResult] = {}
        self.queue: queue.Queue = queue.Queue()
        self.wakers: list[threading.Event] = []
        self.asleep: set[str] = set()
        self._errors: dict[str, str] = {}  # último error de cada provider: si se repite igual, no se vuelve a apuntar
        self._last_seen: dict[str, tuple[DeviceBattery, float, float]] = {}  # id -> (dato, monotónico, epoch)

        self.cards: dict = {}
        self.cards["baterias"] = BatteryCard(self)
        self.cards["sistema"] = SystemCard(self)
        self.cards["claude"] = ClaudeCard(self)
        self.cards["claude_chats"] = ChatsCard(self)
        self.cards["cerebro"] = CerebroCard(self)
        for key, card in self.cards.items():
            if not self.card_visible(key):
                card.set_visible(False)

        for p in self.providers:
            ev = threading.Event()
            self.wakers.append(ev)
            threading.Thread(target=_poll_loop, args=(p, self.queue, ev), daemon=True, name=p.name).start()
        self.after(200, self._drain)
        self.after(THEME_CHECK_MS, self._check_theme)

    # --- utilidades ----------------------------------------------------------------------------
    def report_callback_exception(self, exc, val, tb) -> None:
        """Con pythonw no hay consola: un fallo dentro de un evento se perdería. Va al log."""
        log.error("fallo en la interfaz", exc_info=(exc, val, tb))

    def px(self, v: float) -> int:
        return round(v * self.s)

    def hwnd(self) -> int:
        return int(self.wm_frame(), 16)

    def destroy(self) -> None:
        notify.remove_all()
        super().destroy()

    # --- datos ---------------------------------------------------------------------------------
    def _drain(self) -> None:
        changed: set[str] = set()
        while not self.queue.empty():
            res: ProviderResult = self.queue.get_nowait()
            if res.error:
                if self._errors.get(res.provider) != res.error:
                    log.warning("%s: %s (no se repetirá mientras siga igual)", res.provider, res.error)
                    self._errors[res.provider] = res.error
                if res.provider in self.results:
                    continue  # error puntual: mantenemos el último dato bueno (hasta que caduque)
            if not res.error and self._errors.pop(res.provider, None):
                log.info("%s: vuelve a funcionar", res.provider)
            self.results[res.provider] = res
            changed.add(res.provider)
            if not res.error:
                self._reveal(res)
            if res.provider in BATTERY_PROVIDERS:
                for d in res.items:
                    if d.connected is True and d.percent is not None:
                        self.history.record(d)
        if changed & BATTERY_PROVIDERS:
            self.alerts.check(self.battery_devices())
        # Las tarjetas repintan solo si cambia lo que muestran; también caducan datos viejos.
        for card in self.cards.values():
            if card.winfo_viewable():
                card.render()
        self.after(500, self._drain)

    def _reveal(self, res: ProviderResult) -> None:
        """Primer dato bueno de una tarjeta opcional que nunca se ha puesto ni quitado: se enseña y queda puesta."""
        if res.provider == "claude_usage" and not res.metrics.get("chats"):
            return  # sin conversaciones de Claude Code
        for key, provider in OPTIONAL.items():
            if provider == res.provider and "visible" not in self.cfg["cards"].get(key, {}):
                self._set_card(key, True)

    def _fresh(self, r: ProviderResult, now: float) -> bool:
        return now - r.timestamp <= STALE_INTERVALS * self.intervals[r.provider]

    def battery_devices(self) -> list[DeviceBattery]:
        now, mono = time.time(), time.monotonic()
        live = [d for name, r in self.results.items() if name in BATTERY_PROVIDERS and self._fresh(r, now)
                for d in r.items if d.connected is True and d.percent is not None]
        for d in live:
            r_time = self.results[d.source].timestamp
            self._last_seen[d.device_id] = (d, mono, r_time)
        live_ids = {d.device_id for d in live}
        self.asleep = {
            dev_id for dev_id, (d, seen, _) in self._last_seen.items()
            if dev_id not in live_ids and d.source in SLEEPY_SOURCES and mono - seen < SLEEP_GRACE_S
        }
        devs = live + [self._last_seen[i][0] for i in self.asleep]
        return sorted(devs, key=lambda d: (d.kind != "portatil", d.name.lower()))

    def last_read(self, device_id: str) -> float | None:
        entry = self._last_seen.get(device_id)
        return entry[2] if entry else None

    def remaining_s(self, d: DeviceBattery) -> float | None:
        if d.charging or d.plugged:  # enchufado no gasta batería: no hay "tiempo restante"
            return None
        if d.remaining_s:  # el portátil: lo calcula Windows
            return d.remaining_s
        return self.history.estimate_remaining_s(d.device_id)

    def metrics(self, provider: str, stale_ok: bool = False) -> dict:
        """Últimas métricas del provider. Caducadas = {} salvo con `stale_ok` (la tarjeta avisa ella)."""
        r = self.results.get(provider)
        if not r:
            return {}
        return r.metrics if stale_ok or self._fresh(r, time.time()) else {}

    # --- colocación ----------------------------------------------------------------------------
    def card_visible(self, key: str) -> bool:
        return bool(self.cfg["cards"].get(key, {}).get("visible", key not in OPTIONAL))

    def _compute_layout(self) -> dict[str, tuple[int, int]]:
        _, side, align, spec = LAYOUTS.get(self.cfg["layout"], LAYOUTS["derecha"])
        left, top, right, bottom = desktop.work_area()
        m, g = self.px(MARGIN), self.px(GAP)
        shown = [k for k in self.cards if self.card_visible(k)]
        size = {k: (int(self.cards[k].canvas.cget("width")), int(self.cards[k].canvas.cget("height")))
                for k in shown}
        if not size:
            return {}
        width = max(w for w, _ in size.values())
        cols = [[k for k in col if k in size] for col in spec]
        cols[-1] += [k for k in shown if not any(k in col for col in cols)]  # tarjetas futuras
        if align == "top":  # una columna que, si no cabe, sigue en otra hacia dentro
            cols = [[k for col in cols for k in col]]
        # Cualquier columna que no quepa en el alto útil se parte en otra hacia dentro.
        avail = bottom - top - 2 * m
        split: list[list[str]] = []
        for col in cols:
            cur, used = [], 0
            for k in col:
                h = size[k][1]
                if cur and used + h > avail:
                    split.append(cur)
                    cur, used = [], 0
                cur.append(k)
                used += h + g
            split.append(cur)
        cols = split
        pos: dict[str, tuple[int, int]] = {}
        for i, col in enumerate(c for c in cols if c):
            x = right - m - width - i * (width + g) if side == "right" else left + m + i * (width + g)
            if align == "top":
                y = top + m
                for k in col:
                    pos[k] = (x, y)
                    y += size[k][1] + g
            else:
                y = bottom - m
                for k in reversed(col):
                    y -= size[k][1]
                    pos[k] = (x, y)
                    y -= g
        return pos

    def layout_position(self, card) -> tuple[int, int]:
        return self._compute_layout().get(card.key) or card.default_position(1, 1)

    def _libre_layout(self) -> dict[str, tuple[int, int]]:
        """Colocación libre: cada tarjeta en su sitio guardado, salvo que la de encima haya crecido (p. ej. al
        desplegarse): entonces baja lo justo para no quedar tapada. El sitio guardado no se toca, así que al
        recogerse la de arriba vuelve a donde estaba."""
        g, m = self.px(GAP), self.px(MARGIN)
        left, top, right, bottom = desktop.work_area()
        cards = [(k, c) for k, c in self.cards.items()
                 if c._placed and self.card_visible(k) and c.pos_cfg.get("x") is not None]
        cards.sort(key=lambda kc: (kc[1].pos_cfg.get("y", 0), kc[1].pos_cfg["x"]))  # de arriba abajo
        pos: dict[str, tuple[int, int]] = {}
        placed: list[tuple[int, int, int, int]] = []  # x, y, ancho, alto de las ya colocadas
        for k, c in cards:
            x, y = c.pos_cfg["x"], c.pos_cfg.get("y", 0)
            w, h = int(c.canvas.cget("width")), int(c.canvas.cget("height"))
            for _ in range(20):
                hit = next(((px_, py, pw, ph) for px_, py, pw, ph in placed
                            if x < px_ + pw + g and px_ < x + w + g and y < py + ph + g and py < y + h + g), None)
                if hit is None:
                    break
                y = hit[1] + hit[3] + g  # justo debajo de la que la tapa
                if y + h > bottom - m and x - w - g >= left:  # no cabe: a la columna de al lado, hacia dentro
                    x, y = (x - w - g if x + w / 2 > (left + right) / 2 else x + w + g), top + m
            placed.append((x, y, w, h))
            pos[k] = (x, y)
        return pos

    def relayout(self) -> None:
        if self.cfg["layout"] == "libre":
            for key, (x, y) in self._libre_layout().items():
                card = self.cards[key]
                if card.winfo_viewable() and (card.winfo_x(), card.winfo_y()) != (x, y):
                    card.geometry(f"+{x}+{y}")
                    card.keep_at_bottom()
            return
        for key, (x, y) in self._compute_layout().items():
            card = self.cards[key]
            if card._placed and card.winfo_viewable():
                card.geometry(f"+{x}+{y}")
                card.keep_at_bottom()

    def freeze_layout(self) -> None:
        """Al mover una tarjeta a mano: todas pasan a colocación libre, desde donde están."""
        if self.cfg["layout"] == "libre":
            return
        for key, card in self.cards.items():
            if card._placed:  # también las ocultas: si luego se muestran, vuelven a su sitio
                card.pos_cfg.update(x=card.winfo_x(), y=card.winfo_y())
        self._set_cfg("layout", "libre")

    def _set_layout(self, mode: str) -> None:
        self._set_cfg("layout", mode)
        self.relayout()

    # --- tema ----------------------------------------------------------------------------------
    def _check_theme(self) -> None:
        # Cambió la pantalla (otro monitor, escala o barra de tareas): se recoloca todo.
        area = desktop.work_area()
        if area != getattr(self, "_area", area):
            log.info("el área útil de la pantalla cambió: recoloco")
            self.relayout()
        self._area = area
        pal = theme.current()
        if pal.name != self.palette.name:
            log.info("tema de Windows: %s", pal.name)
            self.palette = pal
            for card in self.cards.values():
                card.retheme()
        self.after(THEME_CHECK_MS, self._check_theme)

    # --- menú ----------------------------------------------------------------------------------
    def show_menu(self, e) -> None:
        m = tk.Menu(self, tearoff=0)
        m.add_command(label=t("Actualizar ahora"), command=lambda: [w.set() for w in self.wakers])
        m.add_command(label=t("Mover widgets") if self.cfg["locked"] else t("Fijar aquí"), command=self._toggle_lock)
        m.add_separator()
        self._menu_vars = []  # tkinter necesita que las variables sigan vivas mientras el menú existe
        place = tk.Menu(m, tearoff=0)
        lay = tk.StringVar(value=self.cfg["layout"])
        self._menu_vars.append(lay)
        for mode, (label, *_rest) in LAYOUTS.items():
            place.add_radiobutton(label=t(label), value=mode, variable=lay, command=lambda v=mode: self._set_layout(v))
        place.add_radiobutton(label=t("Libre (donde los muevas)"), value="libre", variable=lay,
                              command=self.freeze_layout)
        m.add_cascade(label=t("Colocación"), menu=place)
        m.add_separator()
        for key, label in CARD_LABELS.items():
            var = tk.BooleanVar(value=self.cards[key].winfo_viewable())
            self._menu_vars.append(var)
            m.add_checkbutton(label=t(label), variable=var, command=lambda k=key, v=var: self._set_card(k, v.get()))
        m.add_separator()
        auto = tk.BooleanVar(value=autostart.is_enabled())
        alerts = tk.BooleanVar(value=bool(self.cfg["alerts"]))
        self._menu_vars += [auto, alerts]
        m.add_checkbutton(label=t("Iniciar con Windows"), variable=auto,
                          command=lambda: self._set_autostart(auto.get()))
        m.add_checkbutton(label=t("Avisos de batería baja"), variable=alerts,
                          command=lambda: self._set_cfg("alerts", alerts.get()))
        langs = tk.Menu(m, tearoff=0)
        lang = tk.StringVar(value=self.cfg["language"])
        self._menu_vars.append(lang)
        for code, label in i18n.LANGUAGES.items():
            langs.add_radiobutton(label=t(label), value=code, variable=lang, command=lambda c=code: self._set_language(c))
        # En los dos idiomas: quien lo tenga en el que no entiende tiene que poder encontrarlo.
        m.add_cascade(label=t("Idioma") if i18n.language() == "en" else "Idioma (Language)", menu=langs)
        m.add_separator()
        m.add_command(label=t("Cerrar DeskGlance"), command=self.destroy)
        m.tk_popup(e.x_root, e.y_root)

    def _set_language(self, code: str) -> None:
        self._set_cfg("language", code)
        i18n.set_language(code)
        for card in self.cards.values():
            card.hide_popups()
            card.render(force=True)

    def _toggle_lock(self) -> None:
        self._set_cfg("locked", not self.cfg["locked"])
        for card in self.cards.values():
            card.render(force=True)

    def _set_card(self, key: str, visible: bool) -> None:
        others = [k for k, c in self.cards.items() if k != key and c.winfo_viewable()]
        if not visible and not others:
            log.info("no se oculta la última tarjeta: sin ella no habría dónde hacer clic derecho")
            return
        self.cfg["cards"].setdefault(key, {})["visible"] = visible
        config.save(self.cfg)
        self.cards[key].set_visible(visible)
        self.after(150, self.relayout)  # las demás se recolocan sin dejar hueco

    def _set_autostart(self, enabled: bool) -> None:
        try:
            autostart.set_enabled(enabled)
        except OSError:
            log.exception("no se pudo cambiar el arranque con Windows")

    def _set_cfg(self, key: str, value) -> None:
        self.cfg[key] = value
        config.save(self.cfg)


def _setup_logging() -> None:
    root = logging.getLogger()
    # El lanzador reintenta main(): sin esta comprobación, cada intento duplicaría las líneas del log.
    if any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers):
        return
    # Rotativo: como mucho 2 ficheros de 256 KB, para que el log no crezca sin límite.
    handler = logging.handlers.RotatingFileHandler(
        config.config_dir() / "deskglance.log", maxBytes=256_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def main() -> None:
    if "--demo" in sys.argv:  # datos inventados, en una carpeta temporal; convive con el deskglance normal
        from deskglance import demo
        demo.run()
        return
    _setup_logging()
    if not desktop.acquire_single_instance():
        log.info("ya hay un deskglance abierto: salgo")
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # nítido en pantallas escaladas
    except Exception:
        pass
    if "--prueba" in sys.argv:  # arranca, espera a los datos, imprime lo que mostraría y sale
        app = App()
        app.after(5000, lambda: (print([(d.name, d.percent, d.charging) for d in app.battery_devices()]),
                                 print(app.metrics("system_stats")), app.destroy()))
        app.mainloop()
        return
    # Con pythonw no hay consola: el arranque y cualquier fallo grave quedan en el log, para poder
    # saber si Windows lo lanzó al iniciar sesión y por qué no siguió.
    log.info("arranco (pid %s)", os.getpid())
    app = None
    try:
        app = App()
        app.mainloop()
    except Exception:
        log.exception("fallo grave: deskglance se cierra")
        if app is not None:  # que un reintento no herede tarjetas a medio crear de este intento
            try:
                app.destroy()
            except Exception:
                pass
        raise
    log.info("cerrado")


if __name__ == "__main__":
    main()
