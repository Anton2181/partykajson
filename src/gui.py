#!/usr/bin/env python3
"""Launch the desktop app from the source tree."""

from pathlib import Path
import sys

# Support both `python src/gui.py` and `python -m src.gui`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QApplication

from src.ui.main_window import PartykaSolverApp


def main():
    app = QApplication(sys.argv)
    window = PartykaSolverApp()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
