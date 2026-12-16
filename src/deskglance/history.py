"""Historial de batería en CSV local y estimación del tiempo que le queda a cada dispositivo.

Cómo funciona
-------------
1. **Guardar:** cada lectura buena se apunta en %APPDATA%\\deskglance\\historial.csv, pero sin
   llenar el disco: solo si han pasado 10 min desde la anterior, si cambia el estado de carga o si
   el % se mueve 5 puntos o más (el % por voltaje de los Logitech baila ±3 de una lectura a otra).
2. **Tramo de descarga:** para estimar, se coge el tramo desde la última carga: se recorre el
   historial hacia atrás hasta encontrar una lectura "cargando" o un salto hacia arriba (señal de
   que se cargó entre medias).
3. **Recta de mínimos cuadrados:** sobre ese tramo se ajusta % = a + b·t. La pendiente b (negativa)
   es la velocidad de descarga en %/s, y el tiempo restante es % actual / |b|. Un ajuste por
   mínimos cuadrados reparte el ruido de las lecturas en vez de fiarse de solo dos puntos.
4. **Prudencia:** sin al menos 3 lecturas, 2 h de tramo y 3 puntos de caída, no se estima nada.

El CSV sirve además como dato de ingeniería: curvas de descarga reales de cada aparato.
Ojo con la columna `cargando`: desde el 2026-12-14 vale 1 también con el portátil enchufado sin cargar (límite
del 80 %), porque tampoco es descarga (ADR-0009). Las filas anteriores solo marcaban la carga.
"""
from __future__ import annotations

import csv
import logging
import time
from datetime import datetime
from pathlib import Path

from deskglance.i18n import t
from deskglance.model import DeviceBattery

log = logging.getLogger(__name__)

FIELDS = ["fecha", "epoch", "device_id", "nombre", "fuente", "porcentaje", "cargando"]
MIN_INTERVAL_S = 10 * 60
MIN_JUMP = 5
KEEP_DAYS = 7          # lo que se carga en memoria para estimar
WINDOW_S = 72 * 3600   # tramo máximo que se usa para la recta
MAX_BYTES = 2_000_000  # al pasar de aquí, el CSV se rota a historial.1.csv


class History:
    def __init__(self, path: Path):
        self.path = path
        self.samples: dict[str, list[tuple[float, int, bool]]] = {}
        self._last: dict[str, tuple[float, int, bool]] = {}
        self._load()

    def _load(self) -> None:
        # También el fichero rotado: si no, tras rotar y reiniciar se perderían días de muestras.
        cutoff = time.time() - KEEP_DAYS * 86400
        bad = 0
        for path in (self.path.with_name("historial.1.csv"), self.path):
            if not path.exists():
                continue
            try:
                with path.open(newline="", encoding="utf-8", errors="replace") as f:
                    for row in csv.DictReader(f):
                        try:  # una fila rota (p. ej. apagón a mitad de escribir) no tira las demás
                            t = float(row["epoch"])
                            s = (t, int(row["porcentaje"]), row["cargando"] == "1")
                            dev = row["device_id"]
                        except (ValueError, KeyError, TypeError):
                            bad += 1
                            continue
                        if t < cutoff:
                            continue
                        self.samples.setdefault(dev, []).append(s)
                        self._last[dev] = s
            except OSError:
                log.exception("%s ilegible", path.name)
        if bad:
            log.warning("historial: %d filas rotas ignoradas", bad)
        for series in self.samples.values():
            series.sort()

    def record(self, d: DeviceBattery, now: float | None = None) -> bool:
        """Apunta la lectura si aporta algo. Devuelve True si se escribió."""
        if d.percent is None:
            return False
        now = time.time() if now is None else now
        # Enchufado sin cargar (límite del 80 %) tampoco es descarga: corta el tramo igual que cargar.
        charging = bool(d.charging or d.plugged)
        last = self._last.get(d.device_id)
        if last and now - last[0] < MIN_INTERVAL_S and last[2] == charging and abs(last[1] - d.percent) < MIN_JUMP:
            return False
        sample = (now, d.percent, charging)
        self._last[d.device_id] = sample
        series = self.samples.setdefault(d.device_id, [])
        series.append(sample)
        cutoff = now - KEEP_DAYS * 86400
        while series and series[0][0] < cutoff:
            series.pop(0)
        self._append_row(d, sample)
        return True

    def _append_row(self, d: DeviceBattery, sample: tuple[float, int, bool]) -> None:
        try:
            if self.path.exists() and self.path.stat().st_size > MAX_BYTES:
                self.path.replace(self.path.with_name("historial.1.csv"))
            new = not self.path.exists()
            with self.path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(FIELDS)
                t, pct, charging = sample
                w.writerow([datetime.fromtimestamp(t).isoformat(timespec="seconds"), f"{t:.0f}",
                            d.device_id, d.name, d.source, pct, int(charging)])
        except Exception:
            log.exception("no se pudo escribir historial.csv")

    def estimate_remaining_s(self, device_id: str, now: float | None = None) -> float | None:
        now = time.time() if now is None else now
        series = [s for s in self.samples.get(device_id, []) if now - s[0] <= WINDOW_S]
        segment: list[tuple[float, int]] = []
        for t, pct, charging in reversed(series):
            if charging:
                break
            if segment and pct < segment[-1][1] - MIN_JUMP:  # antes había menos: se cargó entre medias
                break
            segment.append((t, pct))
        segment.reverse()
        if len(segment) < 3 or segment[-1][0] - segment[0][0] < 2 * 3600:
            return None
        if segment[0][1] - segment[-1][1] < 3:
            return None
        slope = _slope(segment)
        if slope >= 0:
            return None
        return segment[-1][1] / -slope


def _slope(points: list[tuple[float, int]]) -> float:
    """Pendiente de la recta de mínimos cuadrados: b = Σ(t−t̄)(p−p̄) / Σ(t−t̄)²."""
    n = len(points)
    mt = sum(t for t, _ in points) / n
    mp = sum(p for _, p in points) / n
    num = sum((t - mt) * (p - mp) for t, p in points)
    den = sum((t - mt) ** 2 for t, _ in points)
    return num / den if den else 0.0


def format_duration(seconds: float) -> str:
    if seconds < 3600:
        return t("{n} min", n=max(1, round(seconds / 60)))
    if seconds < 48 * 3600:
        return t("{n} h", n=round(seconds / 3600))
    return t("{n} días", n=round(seconds / 86400))
