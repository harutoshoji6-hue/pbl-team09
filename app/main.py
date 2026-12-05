"""app/main.py — フェイスバスター（Face Buster）起動エントリポイント（DES-008）。"""

from __future__ import annotations

from pathlib import Path
import sys

if __package__ is None or __package__ == "":
    _repo_root = str(Path(__file__).resolve().parent.parent)
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

from PyQt5.QtWidgets import QApplication

from app.gui_window import MainWindow


def main() -> None:
    """QApplication と MainWindow を初期化してアプリケーションを起動する。"""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    window = MainWindow()
    window.show()
    app.exec_()


if __name__ == "__main__":
    main()
