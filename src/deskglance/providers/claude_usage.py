"""Uso de Claude Code, leído de las conversaciones que Claude ya guarda en el portátil.

De dónde sale el dato
---------------------
Claude Code guarda cada conversación en `~/.claude/projects/<carpeta>/<sesión>.jsonl` (y las de los
subagentes en `.../subagents/*.jsonl`): un JSON por línea. Cada respuesta del modelo es una línea
`"type":"assistant"` con `message.model`, `message.usage` (tokens) y `timestamp` (UTC).
No se conecta a nada: solo lee ficheros locales.

Qué se cuenta
-------------
- **Tokens** = entrada + salida + escritura de caché. Las *lecturas* de caché no se cuentan: son
  baratísimas y, si se sumaran, inflarían la cifra decenas de veces.
- **Una respuesta puede escribirse en varias líneas** (una por bloque mientras se genera), todas con el
  mismo `message.id`: se cuenta una vez (la última, que lleva el `usage` final).
- **Ventana de 5 h:** la sesión de uso del plan empieza con el primer mensaje (redondeado hacia abajo a la
  hora en punto) y dura 5 h; el primer mensaje después de que acabe abre otra. Es la misma regla que usan
  las herramientas tipo ccusage. Es una estimación: lo gastado fuera del portátil (claude.ai, el móvil, la
  nube) no se ve. Cuando se llega al límite, la app apunta la hora real de reinicio y se usa esa
  (`_plan_reset`). El % del límite del plan NO está en local: no se inventa.

Chats
-----
Cada fichero es un chat (los de `subagents/` cuentan para el chat que los lanzó). Su nombre es la última
línea `"type":"custom-title"` del fichero, el título que se ve en la barra lateral de la app.
- **En proceso:** algún fichero del chat se ha escrito en los últimos 2 min (respuesta o herramienta en curso).
- Con una ventana de 5 h abierta, los chats que más han gastado en ella; si no, los últimos usados.
- **% de la semana:** tokens del chat en ese periodo / tokens de los últimos 7 días, para ver en qué se va.

Origen: chat, agente o auditoría
--------------------------------
- **Chats:** el fichero principal de cada conversación (pestaña Code de la app; aquí todo entra por
  `"entrypoint":"claude-desktop"`). Los chats normales de claude.ai NO se guardan en el portátil: no se ven.
- **Agentes:** los subagentes (`subagents/agent-*.jsonl`). Su `*.meta.json` dice el tipo, el modelo y una
  descripción; si la descripción habla de auditoría o de council, se cuentan aparte.

Contexto de cada chat
---------------------
Lo que ocupa la conversación ahora mismo = entrada + escritura + lectura de caché de su última respuesta
(aquí la lectura de caché SÍ cuenta: es lo que el modelo tiene delante). Tras una compactación vuelve a
"desconocido" hasta la siguiente respuesta. Colores y umbrales: rojo desde 500 k o 3 compactaciones, ámbar desde 350 k o 2.

Comprobación de que el dato está al día
---------------------------------------
Cada vuelta apunta cuándo se hizo (`checked_at`) y si todos los ficheros quedaron leídos hasta el final
(`complete`: solo puede faltar la línea que se está escribiendo en ese instante). La tarjeta lo enseña y
avisa si la última comprobación es vieja.

Por qué es rápido aunque haya GB de conversaciones
--------------------------------------------------
- Solo mira los ficheros modificados en los últimos 7 días.
- **Lectura incremental:** recuerda hasta qué byte leyó cada fichero y, en la siguiente vuelta, solo lee lo
  nuevo. La primera lectura cuesta unos segundos (en su propio hilo: no congela nada); las siguientes, ms.
- No convierte cada línea a JSON: busca los campos con expresiones regulares, y solo en las líneas de
  respuestas del modelo (las demás, como los resultados de herramientas, son las más grandes).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from deskglance.i18n import dec
from deskglance.model import ProviderResult

log = logging.getLogger(__name__)

WINDOW_S = 5 * 3600
KEEP_S = 7 * 86400
CHUNK = 8 * 2**20

_RE_TS = re.compile(rb'"timestamp":"([0-9T:.\-]+)Z?"')
_RE_MODEL = re.compile(rb'"model":"([^"]+)"')
_RE_ID = re.compile(rb'"id":"(msg_[^"]+)"')
_RE_CACHE_READ = re.compile(rb'"cache_read_input_tokens":(\d+)')
RED_CTX, AMBER_CTX, RED_COMP, AMBER_COMP = 500_000, 350_000, 3, 2
MAX_CHATS = 10
_RE_TITLE = re.compile(rb'"customTitle":"((?:[^"\\]|\\.)*)"')
_RE_CWD = re.compile(rb'"cwd":"((?:[^"\\]|\\.)*)"')
_RE_USAGE = {k: re.compile(rb'"' + k.encode() + rb'":(\d+)')
             for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens")}


def projects_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"


_RE_PLAN = re.compile(rb'"planLimit":\{"limit":"(\w+)","resetsAt":(\d+)\}')


def app_sessions_dirs() -> list[Path]:
    """Carpetas donde la app de Claude guarda los datos de cada chat de la pestaña Code."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Claude-Data"
    return sorted(base.glob("*/claude-code-sessions")) if base.is_dir() else []


def model_family(model: str) -> str:
    m = model.lower()
    for fam in ("opus", "sonnet", "haiku", "fable"):
        if fam in m:
            return fam.capitalize()
    return "Otro"


def project_name(cwd: str) -> str:
    """Nombre corto del proyecto: la carpeta dentro de Dev\\, «Universidad», o la última carpeta."""
    parts = [p for p in re.split(r"[\\/]+", cwd) if p]
    low = [p.lower() for p in parts]
    if "universidad" in low:
        return "Universidad"
    if "dev" in low:
        i = low.index("dev")
        if i + 1 < len(parts):
            # Dev\_pruebas\mi-proyecto: la carpeta de servicio no es el proyecto.
            j = i + 2 if parts[i + 1].startswith("_") and i + 2 < len(parts) else i + 1
            return parts[j]
    return parts[-1] if parts else "?"


def _parse_ts(raw: bytes) -> float:
    s = raw.decode()
    return datetime.fromisoformat(s[:19]).replace(tzinfo=timezone.utc).timestamp()


class _FileState:
    __slots__ = ("offset", "cwd", "session", "mtime", "size", "origin", "label", "ctx", "compacts")

    def __init__(self, session: str, origin: str = "Chats", label: str = "") -> None:
        self.origin = origin
        self.label = label        # subagentes: su descripción
        self.ctx: int | None = None
        self.compacts = 0
        self.offset = 0
        self.cwd = ""
        self.session = session
        self.mtime = 0.0
        self.size = 0


ACTIVE_S = 120  # un chat con escritura en los últimos 2 min está "en proceso"


def origin_of(path: Path) -> tuple[str, str]:
    """(origen, etiqueta): Chats, Agentes, Auditorías o Council, según dónde está y su meta.json.

    Un subagente está en `<chat>/subagents/agent-*.jsonl` o, si lo lanzó un Workflow, más abajo:
    `<chat>/subagents/workflows/wf_*/agent-*.jsonl`. Su meta.json va siempre al lado.
    """
    if "subagents" not in path.parts:
        return "Chats", ""
    try:
        meta = json.loads(path.with_name(path.stem + ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "Agentes", "subagente"
    label = meta.get("description") or meta.get("agentType") or "subagente"
    text = f"{meta.get('agentType', '')} {label}".lower()
    if "audit" in text:
        return "Auditorías", label
    if "council" in text or "consejo" in text:
        return "Council", label
    return "Agentes", label


def session_of(path: Path) -> str:
    """Id del chat: el nombre del fichero o, si es de un subagente, la carpeta de justo antes de `subagents`."""
    parts = path.parts
    if "subagents" in parts:
        return parts[parts.index("subagents") - 1]
    return path.stem


DISCOVER_S = 300  # cada 5 min se buscan ficheros nuevos; entre medias, solo se mira si crecieron los conocidos


class ClaudeUsageProvider:
    name = "claude_usage"
    interval_s = 30.0

    def __init__(self, root: Path | None = None, app_dirs: list[Path] | None = None) -> None:
        self.root = root or projects_dir()
        # Con una carpeta de prueba no se mira la app real, salvo que se indique.
        self.app_dirs = app_dirs if app_dirs is not None else ([] if root else app_sessions_dirs())
        self._plan_seen: dict[Path, tuple[float, tuple[str, float] | None]] = {}
        self._last_plan_window: tuple[float, float] | None = None
        self._files: dict[Path, _FileState] = {}
        # id de mensaje -> (epoch, familia, proyecto, tokens, chat, origen, etiqueta del subagente).
        # Un dict deduplica sin esfuerzo.
        self._msgs: dict[bytes, tuple[float, str, str, int, str, str, str]] = {}
        self._titles: dict[str, str] = {}
        self._complete = True
        self._discovered_at = 0.0

    # --- lectura -------------------------------------------------------------------------------
    def _scan_file(self, path: Path, st: _FileState, size: int) -> None:
        if size == st.offset:
            return
        with open(path, "rb") as f:
            f.seek(st.offset)
            # A trozos de 8 MB: hay conversaciones de cientos de MB y no queremos picos de RAM.
            while st.offset < size:
                data = f.read(min(CHUNK, size - st.offset))
                end = data.rfind(b"\n")
                if end < 0:
                    if len(data) < CHUNK:
                        return  # la última línea aún se está escribiendo
                    data += f.readline()  # una línea más larga que el trozo: se completa
                    end = len(data) - 1 if data.endswith(b"\n") else -1
                    if end < 0:
                        return
                f.seek(st.offset + end + 1)
                st.offset += end + 1
                self._parse(data[:end], st)

    def _parse(self, data: bytes, st: _FileState) -> None:
        for line in data.split(b"\n"):
            try:  # una línea rara no debe hacer perder el resto del trozo (el offset ya avanzó)
                self._parse_line(line, st)
            except (ValueError, UnicodeDecodeError) as e:
                log.debug("línea ignorada en %s: %s", st.session, e)

    def _parse_line(self, line: bytes, st: _FileState) -> None:
        if b'"type":"custom-title"' in line and (t := _RE_TITLE.search(line)):
            self._titles[st.session] = json.loads(b'"' + t.group(1) + b'"')
        if not st.cwd and (m := _RE_CWD.search(line)):
            st.cwd = m.group(1).decode("utf-8", "replace").replace("\\\\", "\\")
        if b'"compact_boundary"' in line and b'"type":"system"' in line:
            st.compacts += 1
            st.ctx = None  # tras compactar, desconocido hasta la siguiente respuesta
            return
        if b'"type":"assistant"' not in line or b'"usage"' not in line:
            return
        # "timestamp" de la línea va al final, fuera de "message": se busca el último.
        ts = _RE_TS.search(line, max(0, line.rfind(b'"timestamp":"')))
        mid, model = _RE_ID.search(line), _RE_MODEL.search(line)
        if not (mid and ts and model):
            return
        # El bloque "usage" está al final de "message": buscar desde ahí evita confundirlo con
        # números del contenido (p. ej. un JSON citado en la respuesta).
        u = line.rfind(b'"usage"')
        tokens = 0
        for rx in _RE_USAGE.values():
            if m := rx.search(line, u):
                tokens += int(m.group(1))
        if model.group(1) == b"<synthetic>":
            return  # mensajes que fabrica la propia app (errores, avisos): no son del modelo
        if m := _RE_CACHE_READ.search(line, u):
            st.ctx = tokens + int(m.group(1))  # lo que el chat tiene delante ahora
        prev = self._msgs.get(mid.group(1))
        if prev and prev[4] != st.session:
            return  # mensaje copiado a otro chat (fork o continuación): se queda en el primero
        self._msgs[mid.group(1)] = (_parse_ts(ts.group(1)), model_family(model.group(1).decode()),
                                    project_name(st.cwd), tokens, st.session, st.origin,
                                    st.label)

    def _candidates(self, now: float) -> list[Path]:
        """Ficheros a mirar: los conocidos y, cada 5 min, una búsqueda completa de nuevos.

        Solo dos patrones (chats y subagentes, con workflows): `**/*.jsonl` recorría también miles de
        ficheros de resultados de herramientas y costaba ~1 s por vuelta.
        """
        if now - self._discovered_at < DISCOVER_S:
            return list(self._files)
        self._discovered_at = now
        found = set(self.root.glob("*/*.jsonl")) | set(self.root.glob("*/*/subagents/**/*.jsonl"))
        return list(found | set(self._files))

    def _scan(self) -> None:
        now = time.time()
        cutoff = now - KEEP_S
        complete = True
        seen: set[Path] = set()
        for path in self._candidates(now):
            try:
                stat = path.stat()  # un solo stat por fichero y vuelta
            except OSError:
                continue  # borrado: se olvida abajo
            if stat.st_mtime < cutoff:
                continue
            seen.add(path)
            st = self._files.get(path)
            if st is None or stat.st_size < st.offset:
                # Nuevo, o se reescribió más corto: se lee desde cero con el estado limpio
                # (si no, las compactaciones se contarían dos veces).
                st = self._files[path] = _FileState(session_of(path), *origin_of(path))
            st.mtime, st.size = stat.st_mtime, stat.st_size
            try:
                self._scan_file(path, st, stat.st_size)
            except OSError as e:
                log.debug("no puedo leer %s: %s", path, e)
            # Comprobación: leído hasta el final, salvo como mucho una línea a medio escribir.
            complete = complete and st.size - st.offset < CHUNK
        # Se olvidan los ficheros borrados o de más de 7 días: la memoria no crece con el tiempo.
        self._files = {p: st for p, st in self._files.items() if p in seen}
        self._complete = complete
        # Fuera lo que ya no entra en la semana: la memoria no crece con el tiempo.
        self._msgs = {k: v for k, v in self._msgs.items() if v[0] >= cutoff}

    # --- cálculo -------------------------------------------------------------------------------
    def _plan_reset(self, now: float) -> float | None:
        """Hora real de reinicio de la ventana de 5 h, si la app de Claude la ha apuntado.

        Al llegar al límite, la app guarda en el fichero de ese chat `"planLimit":{"limit":"five_hour",
        "resetsAt":<ms>}`. Es la única fuente local de la hora real: lo gastado en claude.ai, el móvil o la
        nube no deja rastro en el portátil, y sin ella la ventana se estima con lo que se ve aquí.
        Devuelve el último reinicio conocido, aunque ya haya pasado: la ventana siguiente no puede empezar
        antes. Solo se leen los ficheros cambiados en las últimas 10 h, y cada uno una vez por cambio.
        """
        best = None
        for d in self.app_dirs:
            for f in d.glob("*/*/local_*.json"):
                try:
                    mtime = f.stat().st_mtime
                    if now - mtime > 2 * WINDOW_S:
                        continue
                    seen = self._plan_seen.get(f)
                    if not seen or seen[0] != mtime:
                        hits = [(k.decode(), int(ms) / 1000) for k, ms in _RE_PLAN.findall(f.read_bytes())]
                        seen = (mtime, hits[-1] if hits else None)
                        self._plan_seen[f] = seen
                except OSError as e:
                    log.debug("no puedo leer %s: %s", f, e)
                    continue
                if seen[1] and seen[1][0] == "five_hour" and now - 2 * WINDOW_S < seen[1][1] <= now + WINDOW_S:
                    best = max(best or 0.0, seen[1][1])
        self._plan_seen = {f: v for f, v in self._plan_seen.items() if now - v[0] <= 2 * WINDOW_S}
        return best

    def _window(self, now: float) -> tuple[float, float] | None:
        """(inicio, fin) de la ventana de 5 h activa, o None si no hay ninguna abierta."""
        reset = self._plan_reset(now)
        self._last_plan_window = (reset - WINDOW_S, reset) if reset and reset > now else None
        if self._last_plan_window:
            return self._last_plan_window
        start = last = None
        for ts in sorted(v[0] for v in self._msgs.values()):
            if reset and ts < reset:
                continue  # eso era de la ventana que ya se reinició
            if start is None or ts - start >= WINDOW_S or ts - last >= WINDOW_S:
                start = max(ts - ts % 3600, reset or 0.0)  # a la hora en punto, nunca antes del reinicio
            last = ts
        if start is None or now - start >= WINDOW_S:
            return None
        return start, start + WINDOW_S

    def _metrics(self, now: float) -> dict:
        msgs = list(self._msgs.values())
        local_midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        m: dict = {"window": None}
        win = self._window(now)
        if win:
            inside = [v for v in msgs if v[0] >= win[0]]
            fams: dict[str, int] = defaultdict(int)
            origins: dict[str, int] = defaultdict(int)
            matrix: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            agents: dict[tuple[str, str, str], int] = defaultdict(int)
            for v in inside:
                fams[v[1]] += v[3]
                origins[v[5]] += v[3]
                matrix[v[5]][v[1]] += v[3]
                if v[5] != "Chats":
                    agents[(v[6], v[1], v[5])] += v[3]
            m["window"] = {
                "start": win[0], "end": win[1], "messages": len(inside),
                # Hora de reinicio dada por la app al llegar al límite (exacta), no estimada.
                "limit": win == self._last_plan_window,
                "tokens": sum(v[3] for v in inside),
                "models": sorted(fams.items(), key=lambda kv: -kv[1]),
                "origins": sorted(origins.items(), key=lambda kv: -kv[1]),
                "matrix": {o: sorted(f.items(), key=lambda kv: -kv[1]) for o, f in matrix.items()},
                "agents": [{"label": k[0], "model": k[1], "origin": k[2], "tokens": t}
                           for k, t in sorted(agents.items(), key=lambda kv: -kv[1])[:8]],
            }
        today: dict[str, int] = defaultdict(int)
        for v in msgs:
            if v[0] >= local_midnight:
                today[v[2]] += v[3]
        m["today_projects"] = sorted(today.items(), key=lambda kv: -kv[1])
        m["today_tokens"] = sum(today.values())
        # Días locales con aritmética (8 medianoches calculadas una vez), no un strftime por mensaje.
        mids = [local_midnight - 86400 * k for k in range(8)]  # hoy, ayer, ...
        keys = [datetime.fromtimestamp(t).strftime("%Y-%m-%d") for t in mids]
        days: dict[str, int] = defaultdict(int)
        for v in msgs:
            for t0, key in zip(mids, keys):
                if v[0] >= t0:
                    days[key] += v[3]
                    break
        m["week"] = sorted(days.items())
        m["chats"], m["chats_mode"] = self._chats(now, win, sum(days.values()))
        m["checked_at"] = now
        m["complete"] = self._complete
        m["files"] = len(self._files)
        m["newest"] = max((v[0] for v in msgs), default=None)
        return m

    def _chats(self, now: float, win, week_total: int) -> tuple[list[dict], str]:
        last_write: dict[str, float] = defaultdict(float)
        main: dict[str, _FileState] = {}
        for st in self._files.values():
            last_write[st.session] = max(last_write[st.session], st.mtime)
            if st.origin == "Chats":
                main[st.session] = st
        per: dict[str, dict] = {}
        for ts, _fam, proj, tok, ses, _orig, _lab in self._msgs.values():
            c = per.setdefault(ses, {"week": 0, "window": 0, "last": 0.0, "project": proj})
            c["week"] += tok
            c["last"] = max(c["last"], ts)
            if win and ts >= win[0]:
                c["window"] += tok
        if win:
            mode, key, chosen = "window", "window", [s for s, c in per.items() if c["window"]]
            chosen.sort(key=lambda s: -per[s]["window"])
        else:
            mode, key, chosen = "recent", "week", sorted(per, key=lambda s: -per[s]["last"])
        out = []
        for s in chosen[:MAX_CHATS]:
            c = per[s]
            st = main.get(s)
            ctx, comp = (st.ctx, st.compacts) if st else (None, 0)
            light = ("red" if (ctx or 0) >= RED_CTX or comp >= RED_COMP else
                     "amber" if (ctx or 0) >= AMBER_CTX or comp >= AMBER_COMP else "green")
            out.append({
                "title": self._titles.get(s) or f"{c['project']} · {s[:8]}",
                "project": c["project"], "tokens": c[key], "last": c["last"],
                "pct_week": 100 * c[key] / week_total if week_total else 0.0,
                "active": now - last_write.get(s, 0) < ACTIVE_S,
                "ctx": ctx, "compacts": comp, "light": light,
            })
        return out, mode

    def poll(self) -> ProviderResult:
        try:
            t0 = time.perf_counter()
            self._scan()
            m = self._metrics(time.time())
            log.debug("claude_usage: %d mensajes, %.0f ms", len(self._msgs), (time.perf_counter() - t0) * 1000)
            return ProviderResult(self.name, [], metrics=m)
        except Exception as e:  # un provider que falla nunca tumba el panel
            log.exception("claude_usage")
            return ProviderResult(self.name, [], error=str(e))


def format_tokens(n: int) -> str:
    if n >= 1_000_000:
        return dec(f"{n / 1_000_000:.1f} M")
    if n >= 1000:
        return f"{n / 1000:.0f} k"
    return str(n)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")  # «●» no existe en cp1252 si la salida va a un fichero
    for attempt in ("primera lectura", "segunda (incremental)"):
        p = ClaudeUsageProvider() if attempt.startswith("primera") else p  # noqa: F821
        t0 = time.perf_counter()
        r = p.poll()
        print(f"{attempt}: {time.perf_counter() - t0:.2f} s, {len(p._msgs)} mensajes, error={r.error}")
    m = r.metrics
    w = m["window"]
    if w:
        hm = lambda t: datetime.fromtimestamp(t).strftime("%H:%M")  # noqa: E731
        print(f"ventana {hm(w['start'])}–{hm(w['end'])}: {format_tokens(w['tokens'])} tokens, "
              f"{w['messages']} mensajes, modelos {w['models']}")
        for o, fams in w["matrix"].items():
            print(f"  {o}: " + ", ".join(f"{f} {format_tokens(t)}" for f, t in fams))
    else:
        print("sin ventana de 5 h abierta")
    print("hoy:", format_tokens(m["today_tokens"]), m["today_projects"][:6])
    print("semana:", [(d, format_tokens(t)) for d, t in m["week"]])
    print(f"chats ({m['chats_mode']}):")
    for c in m["chats"]:
        print(f"  {'●' if c['active'] else '○'} {c['title']}: {format_tokens(c['tokens'])} "
              f"({c['pct_week']:.1f} % de la semana) · contexto {format_tokens(c['ctx'] or 0)} "
              f"· {c['compacts']} compactaciones · {c['light']}")
    if w:
        for a in w["agents"]:
            print(f"  agente: {a['label']} ({a['origin']}, {a['model']}): {format_tokens(a['tokens'])}")
    print(f"comprobado: {datetime.fromtimestamp(m['checked_at']):%H:%M:%S}, completo={m['complete']}, "
          f"{m['files']} ficheros, último mensaje {datetime.fromtimestamp(m['newest']):%H:%M:%S}")
