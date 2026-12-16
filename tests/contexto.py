"""Permite importar el paquete desde las pruebas sin instalar nada: python -m unittest discover tests"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
