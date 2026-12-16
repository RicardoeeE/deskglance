"""Segundo cerebro: lo que haces ahora, lo que viene y cómo va el día, leído del contrato del Cerebro.

Solo lectura (ADR-0010, ADR-0011). Lee `GET http://127.0.0.1:8771/widget.json`, la vista ya calculada que sirve
el Cerebro (`vista_widget.py`); contrato en `docs/CONTRATO_WIDGET.md`. El Cerebro es la única fuente: aquí no se
repite ninguna regla suya. Lo único que se calcula es lo que depende del reloj (cuánto llevas, cuánto falta,
lo sin apuntar) para traducirlo a lo que pinta la tarjeta (capa 2 del contrato).

- Solo 127.0.0.1, sin proxies, con la librería estándar (`urllib`).
- Escribe solo dos cosas (ADR-0012): abrir y cerrar un bloque, con `POST /evento` del Cerebro (`enviar`). El servidor
  es el único que escribe la bandeja; aquí no se toca ningún fichero del Cerebro.
- Si el Cerebro no responde, devuelve un error y la app mantiene el último dato bueno.
- URL: `HALO_CEREBRO_URL` para pruebas (siempre en 127.0.0.1).
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from halo_desk.model import ProviderResult

log = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8771/widget.json"
CONTRACT_VERSION = 1
# Colores por categoría: los mismos que el Cerebro móvil (movil.html, `COL`).
COLORS = {
    "Estudio": "#A99CFF", "Aprender": "#C6BDFF", "Trabajo": "#F2B657", "Proyecto": "#B8D86B",
    "Sistema": "#5AA9F0", "Gestiones": "#5AA9F0", "Salud": "#4FD1B5", "Descanso": "#4FD1B5",
    "Ocio": "#F5A3D0", "Leer": "#F5A3D0", "Casa": "#8E90A0", "Uni": "#C4C5CF", "Dormir": "#6C70C9",
    "Desplazamiento": "#FF8A7A", "Procrastinar": "#6E6F7B",
}
DEFAULT_COLOR = "#8E90A0"
INK_ON_COLOR = "#17142E"  # texto sobre una banda de color, como en el móvil


def color_of(group: str | None) -> str:
    return COLORS.get(group or "", DEFAULT_COLOR)


def cerebro_url(url: str | None = None) -> str:
    url = url or os.environ.get("HALO_CEREBRO_URL") or DEFAULT_URL
    if urlsplit(url).hostname != "127.0.0.1":  # ADR-0011: solo este PC
        raise ValueError(f"URL del Cerebro fuera de 127.0.0.1: {url}")
    return url


def _dt(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso).astimezone() if iso else None
    except (ValueError, TypeError):
        return None


def from_contract(v: dict, now: datetime) -> dict:
    """Capa 1 (/widget.json) -> capa 2 (lo que pinta la tarjeta). Pura: se prueba sin red ni reloj."""
    now = now.astimezone()
    m: dict = {"generado": v.get("generado")}

    ab = v.get("abierto") or {}
    desde = _dt(ab.get("desde"))
    if desde:
        m["abierto"] = {"que": ab.get("que") or "Bloque", "grupo": ab.get("grupo") or "", "desde": f"{desde:%H:%M}",
                        "min": max(0, int((now - desde).total_seconds() // 60)), "tarea": ab.get("tarea"),
                        "previsto": ab.get("previstoMin")}

    s = v.get("siguiente") or {}
    ini = _dt(s.get("inicio"))
    if ini:
        m["siguiente"] = {"titulo": s.get("titulo") or "", "hora": f"{ini:%H:%M}",
                          "en_min": max(0, int((ini - now).total_seconds() // 60)),
                          "manana": ini.date() != now.date()}
    m["queda_hoy"] = [{"hora": f"{t:%H:%M}", "titulo": e.get("titulo") or ""}
                      for e in v.get("quedaHoy", []) if (t := _dt(e.get("inicio"))) and t >= now]

    m["tareas"] = {g["grupo"]: [{**t, "grupo": g["grupo"]} for t in g.get("items", [])]
                   for g in v.get("tareas", []) if g.get("items")}
    m["proyectos"] = v.get("proyectos") or {"total": 0, "pausados": 0}

    hoy = v.get("hoy") or {}
    m["hoy"] = list((hoy.get("min") or {}).items())
    m["sin_apuntar"] = max(0, now.hour * 60 + now.minute - (hoy.get("apuntadoMin") or 0))
    sem = v.get("semana") or {}
    m["semana"] = list((sem.get("min") or {}).items())
    m["semana_dias"] = sem.get("dias") or 0
    return m


def enviar(tipo: str, url: str | None = None, **campos) -> tuple[bool, str]:
    """`abro` (nombre, grupo, clave opcional) o `cierro` al Cerebro. Devuelve (ok, mensaje). Bloquea: llamar en un hilo."""
    base = cerebro_url(url)
    destino = base.rsplit("/", 1)[0] + "/evento"
    ev = {"uuid": uuid.uuid4().hex[:20], "tipo": tipo,
          "hora_movil": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **campos}
    pet = urllib.request.Request(destino, data=json.dumps(ev).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "X-Cerebro-Local": "1"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for intento in range(2):  # un corte de red reintenta con el mismo uuid: el servidor no lo duplica
        try:
            with opener.open(pet, timeout=10) as r:
                return True, json.loads(r.read(4096)).get("msg", "guardado")
        except urllib.error.HTTPError as exc:
            try:
                msg = json.loads(exc.read(4096)).get("msg", str(exc.code))
            except ValueError:
                msg = str(exc.code)
            return False, msg
        except OSError:
            if intento:
                return False, "el Cerebro no responde"
    return False, "el Cerebro no responde"


class CerebroProvider:
    name = "cerebro"
    interval_s = 30.0

    def __init__(self, url: str | None = None) -> None:
        self.url = url
        # Sin proxies: 127.0.0.1 nunca debe salir por uno aunque Windows lo tenga configurado.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def poll(self) -> ProviderResult:
        try:
            url = cerebro_url(self.url)
            with self._opener.open(url, timeout=10) as r:
                v = json.loads(r.read(256 * 1024))
            if v.get("version") != CONTRACT_VERSION:
                return ProviderResult(self.name, error=f"contrato del Cerebro v{v.get('version')}, espero v{CONTRACT_VERSION}")
            metrics = from_contract(v, datetime.now())
            metrics["leido"] = time.time()
            return ProviderResult(self.name, metrics=metrics)
        except OSError as exc:  # servidor parado, puerto cerrado, tiempo agotado
            return ProviderResult(self.name, error=f"el Cerebro no responde ({type(exc).__name__})")
        except Exception as exc:  # un provider nunca tumba el panel
            log.exception("cerebro falló")
            return ProviderResult(self.name, error=f"{type(exc).__name__}: {exc}")


def hmm(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    t = time.perf_counter()
    res = CerebroProvider().poll()
    ms = (time.perf_counter() - t) * 1000
    if res.error:
        print("Error:", res.error)
        raise SystemExit(1)
    m = res.metrics
    print(f"Cerebro generado {m['generado']} · leído en {ms:.1f} ms")
    ab = m.get("abierto")
    print("En marcha:", f"{ab['que']} ({ab['grupo']}) desde {ab['desde']}, {hmm(ab['min'])}" if ab else "nada")
    s = m.get("siguiente")
    print("Siguiente:", f"{s['hora']} {s['titulo']} (en {s['en_min']} min)" if s else "nada")
    print("Queda hoy:", ", ".join(f"{e['hora']} {e['titulo']}" for e in m["queda_hoy"]) or "nada")
    pr = m["proyectos"]
    print(f"Proyectos: {pr['total']} ({pr['pausados']} en pausa)")
    for g, ts in m["tareas"].items():
        print(f"  [{g}]", "; ".join(f"{t['proyecto']}: {t['texto'][:40]} ({t['h']} h)" for t in ts))
    print("Hoy:", ", ".join(f"{g} {hmm(v)}" for g, v in m["hoy"]), f"· sin apuntar {hmm(m['sin_apuntar'])}")
    print(f"Semana ({m['semana_dias']} días):", ", ".join(f"{g} {hmm(v)}" for g, v in m["semana"]))
