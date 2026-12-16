"""halo-desk con datos inventados: para enseñarlo sin hardware y sin datos de nadie.

    python scripts/demo.py

Es la aplicación de verdad (misma rejilla, mismas tarjetas, mismo hilo por provider): solo se cambian los
providers por otros que fabrican datos. No toca nada tuyo:
- configuración, historial y log van a una carpeta temporal, no a %APPDATA%\\halo-desk;
- empezar o parar un bloque cambia una variable de aquí, no llama al Segundo cerebro;
- «Iniciar con Windows» no escribe en el registro.
Puede convivir con el halo-desk normal. Se cierra con clic derecho → Cerrar halo-desk.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="halo-desk-demo-")  # antes de importar: aquí vive config.json

from halo_desk import app as app_mod  # noqa: E402
from halo_desk.model import DeviceBattery, ProviderResult  # noqa: E402
from halo_desk.providers.cerebro import from_contract  # noqa: E402
from halo_desk.ui import cerebro_card  # noqa: E402

T0 = time.time()
running: dict = {}  # el bloque en marcha de la demo: {que, grupo, desde}


class Fake:
    """Un provider es solo esto: un nombre, un intervalo y un poll() que nunca lanza."""

    def __init__(self, name: str, interval_s: float, fn) -> None:
        self.name, self.interval_s, self._fn = name, interval_s, fn

    def poll(self) -> ProviderResult:
        return self._fn(self.name)


def laptop(name):
    return ProviderResult(name, [DeviceBattery("Portátil", 76, True, "portatil", name, "demo:pc",
                                               charging=False, plugged=False, remaining_s=3.4 * 3600)])


def bluetooth(name):
    return ProviderResult(name, [DeviceBattery("Auriculares", 58, True, "audio", name, "demo:bt")])


def logitech(name):
    return ProviderResult(name, [DeviceBattery("Ratón", 34, True, "raton", name, "demo:1"),
                                 DeviceBattery("Teclado", 91, True, "teclado", name, "demo:2", charging=True)])


def system(name):
    t = time.time() - T0
    cpu = round(24 + 14 * math.sin(t / 3) + 8 * math.sin(t * 1.3))
    return ProviderResult(name, metrics={
        "cpu": max(3, cpu), "ram": 57 + round(2 * math.sin(t / 5)), "ram_used_gb": 9.1, "ram_total_gb": 16.0,
        "disk": 63, "disk_free_gb": 352, "disk_total_gb": 952, "disk_name": "C:", "net_name": "Wi-Fi",
        "net_kind": "wifi", "net_down": 1.4e6 * (1.2 + math.sin(t / 2)), "net_up": 9e4 * (1.3 + math.sin(t / 4))})


def claude(name):
    now = time.time()
    start = now - 2.1 * 3600
    k = 1000
    tokens = 1_840 * k + int(now - T0) * 900
    chats = [("API de reservas · errores 500", "reservas", 620 * k, 7.9, True, 212 * k, 0, "green"),
             ("Simulador de vigas", "vigas", 410 * k, 5.2, False, 388 * k, 1, "amber"),
             ("Web del club", "club-web", 260 * k, 3.3, False, 96 * k, 0, "green"),
             ("Apuntes de Python", "apuntes", 120 * k, 1.5, False, 540 * k, 3, "red")]
    return ProviderResult(name, metrics={
        "window": {"start": start, "end": start + 5 * 3600, "messages": 143, "tokens": tokens,
                   "models": [("Opus", 1_010 * k), ("Sonnet", 620 * k), ("Haiku", 210 * k)],
                   "origins": [("Chats", 1_410 * k), ("Agentes", 300 * k), ("Auditorías", 130 * k)],
                   "matrix": {"Chats": [("Opus", 900 * k), ("Sonnet", 510 * k)],
                              "Agentes": [("Haiku", 210 * k), ("Sonnet", 90 * k)],
                              "Auditorías": [("Opus", 110 * k), ("Sonnet", 20 * k)]},
                   "agents": [{"label": "Buscar usos de la API antigua", "model": "Haiku", "origin": "Agentes",
                               "tokens": 210 * k},
                              {"label": "Auditoría de seguridad", "model": "Opus", "origin": "Auditorías",
                               "tokens": 110 * k}]},
        "today_tokens": 2_300 * k, "today_projects": [("reservas", 1_200 * k)],
        "week": [("d1", 3_100 * k), ("d2", 2_450 * k), ("d3", 2_300 * k)], "chats_mode": "window",
        "chats": [{"title": t, "project": p, "tokens": n, "last": now - 60 * 14 * i, "pct_week": w, "active": a,
                   "ctx": c, "compacts": comp, "light": li} for i, (t, p, n, w, a, c, comp, li) in enumerate(chats)],
        "checked_at": now, "complete": True, "files": 12, "newest": now - 8})


def cerebro(name):
    now = datetime.now().astimezone()
    iso = lambda d: d.isoformat(timespec="minutes")  # noqa: E731
    nxt = now + timedelta(minutes=72)
    tasks = [("vigas", "Comprobar la flecha máxima con el caso de los apuntes", 1.5),
             ("club-web", "Página de horarios", 1.0), ("robot", "Calibrar los sensores de línea", 2.0)]
    v = {"generado": f"{now:%Y-%m-%d %H:%M}",
         "abierto": {**running, "desde": iso(running["desde"])} if running else None,
         "siguiente": {"titulo": "Entreno", "inicio": iso(nxt), "fin": iso(nxt + timedelta(hours=1))},
         "quedaHoy": [],
         "tareas": [{"grupo": "Proyecto", "items": [{"proyecto": p, "texto": t, "h": h, "prio": 1, "vence": None}
                                                    for p, t, h in tasks]}],
         "proyectos": {"total": 6, "pausados": 2},
         "hoy": {"min": {"Estudio": 130, "Proyecto": 65, "Salud": 45, "Casa": 30}, "apuntadoMin": 270},
         "semana": {"dias": 7, "min": {"Estudio": 840, "Proyecto": 410, "Salud": 260, "Ocio": 320, "Casa": 190}}}
    return ProviderResult(name, metrics={**from_contract(v, now), "leido": time.time()})


def fake_enviar(tipo: str, url: str | None = None, **campos) -> tuple[bool, str]:
    running.clear()
    if tipo == "abro":
        running.update(que=campos["nombre"], grupo=campos["grupo"], desde=datetime.now().astimezone())
    return True, "guardado (demo)"


def make_providers() -> list:
    return [Fake("system_power", 30, laptop), Fake("bt_pnp", 15, bluetooth), Fake("logitech_hidpp", 60, logitech),
            Fake("system_stats", 1, system), Fake("claude_usage", 2, claude), Fake("cerebro", 30, cerebro)]


def make_app() -> "app_mod.App":
    app_mod.make_providers = make_providers
    cerebro_card.enviar = fake_enviar
    app_mod.autostart.is_enabled = lambda: False
    app_mod.autostart.set_enabled = lambda enabled: None
    return app_mod.App()


if __name__ == "__main__":
    app_mod.ctypes.windll.shcore.SetProcessDpiAwareness(2)
    make_app().mainloop()
