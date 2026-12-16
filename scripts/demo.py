"""Abre deskglance con datos inventados, sin tocar tu configuración: python scripts/demo.py [--lang es|en]

Lo que hace está en `src/deskglance/demo.py`. Se cierra con clic derecho → Cerrar DeskGlance.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from deskglance import demo  # noqa: E402

if __name__ == "__main__":
    demo.run()
