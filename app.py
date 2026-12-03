"""Punto de entrada de la interfaz gráfica:   python app.py [escenario.json]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sodah.gui.ventana import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
