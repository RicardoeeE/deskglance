"""Lanzador sin consola: doble clic, `pythonw scripts\\deskglance.pyw` o el inicio de Windows.

Con pythonw no hay consola, así que un error al arrancar desaparecería sin dejar rastro. Por eso:
- cualquier fallo (incluso al importar) se apunta en %APPDATA%\\deskglance\\arranque-error.log;
- si falla, espera 15 s y lo reintenta hasta 3 veces: al iniciar sesión, Windows lanza los
  programas de inicio cuando el escritorio aún se está montando, y un arranque demasiado pronto
  puede fallar aunque un minuto después funcione.
"""
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

ATTEMPTS = 3
WAIT_S = 15


def _log_failure(attempt: int) -> None:
    folder = Path(os.environ.get("APPDATA", Path.home())) / "deskglance"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "arranque-error.log").open("a", encoding="utf-8") as f:
        f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} · intento {attempt} de {ATTEMPTS}\n")
        f.write(traceback.format_exc())


for attempt in range(1, ATTEMPTS + 1):
    try:
        from deskglance.app import main

        main()
        break  # se cerró con normalidad (menú «Cerrar DeskGlance», o ya había otra copia)
    except Exception:
        _log_failure(attempt)
        if attempt < ATTEMPTS:
            time.sleep(WAIT_S)
