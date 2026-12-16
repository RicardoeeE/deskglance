"""Configuración del panel en %APPDATA%\\deskglance\\config.json (posición, bloqueado...).

JSON y no TOML porque Python solo trae lector de TOML (tomllib), no escritor, y no queremos
dependencias. Si el fichero falta o está roto, se usan los valores por defecto.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

# layout: "derecha", "abajo_der", "abajo_izq" o "libre" (ver app.LAYOUTS); cards: {clave: {x, y, visible}}
DEFAULTS = {"locked": True, "alerts": True, "layout": "derecha", "language": "auto", "cards": {}}


def config_dir() -> Path:
    d = Path(os.environ.get("APPDATA", Path.home())) / "deskglance"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load() -> dict:
    try:
        data = json.loads((config_dir() / "config.json").read_text(encoding="utf-8"))
        return _migrate({**DEFAULTS, **data})
    except FileNotFoundError:
        return _migrate(dict(DEFAULTS))
    except Exception:
        log.exception("config.json ilegible; uso valores por defecto")
        return _migrate(dict(DEFAULTS))


def _migrate(cfg: dict) -> dict:
    """Versión anterior: una sola tarjeta con x/y en la raíz. Pasa a cards["baterias"]."""
    cards = cfg.get("cards")
    # Cada tarjeta debe ser un dict: un valor raro haría fallar el arranque una y otra vez.
    cfg["cards"] = {k: v for k, v in cards.items() if isinstance(v, dict)} if isinstance(cards, dict) else {}
    if "x" in cfg and "baterias" not in cfg["cards"]:
        cfg["cards"]["baterias"] = {"x": cfg["x"], "y": cfg["y"]}
    for old in ("x", "y", "topmost"):
        cfg.pop(old, None)
    return cfg


def save(cfg: dict) -> None:
    try:
        # Atómico: se escribe aparte y se sustituye. Un apagón a mitad no deja el JSON roto.
        tmp = config_dir() / "config.json.tmp"
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        os.replace(tmp, config_dir() / "config.json")
    except Exception:
        log.exception("no se pudo guardar config.json")
