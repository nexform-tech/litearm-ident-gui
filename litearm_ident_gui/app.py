"""Application bootstrap: QApplication, font and light theme."""

from __future__ import annotations

import os
import sys
from typing import Optional, Sequence

from .qt_compat import BINDING, QTimer, QtWidgets, enable_high_dpi

APP_STYLESHEET = """
QMainWindow { background: #f8f9fa; }
QWidget { color: #202124; }
QGroupBox {
    font-weight: 600;
    border: 1px solid #dadce0;
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: #3c4043;
}
QPushButton {
    padding: 6px 12px;
    border: 1px solid #dadce0;
    border-radius: 6px;
    background: #ffffff;
}
QPushButton:hover { background: #f1f3f4; }
QPushButton:pressed { background: #e8eaed; }
QLineEdit, QComboBox, QSpinBox {
    padding: 6px;
    border: 1px solid #dadce0;
    border-radius: 6px;
    background: #ffffff;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background: #f1f3f4;
    color: #80868b;
}
QPlainTextEdit {
    background: #202124;
    color: #e8eaed;
    border-radius: 6px;
    border: 1px solid #3c4043;
}
QProgressBar {
    border: 1px solid #dadce0;
    border-radius: 6px;
    background: #ffffff;
    height: 10px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk { background: #1a73e8; border-radius: 5px; }
"""


def run(argv: Optional[Sequence[str]] = None) -> int:
    """Start the GUI and return the Qt exit code."""
    enable_high_dpi()
    app = QtWidgets.QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("LiteArm 动力学辨识")
    app.setApplicationDisplayName("LiteArm 动力学辨识")
    app.setStyle("Fusion")

    # Use the platform's default UI font.  CJK glyphs fall back through Qt /
    # fontconfig to the system font (or the bundled font on minimal WSL).
    font = app.font()
    font.setPointSize(max(font.pointSize(), 10))
    app.setFont(font)
    app.setStyleSheet(APP_STYLESHEET)

    from .main_window import MainWindow

    window = MainWindow()
    window.show()

    # CI/WSL smoke test: auto-quit after N ms without touching the UI.
    smoke_ms = os.environ.get("LITEARM_GUI_SMOKE_MS", "").strip()
    if smoke_ms:
        try:
            delay = int(smoke_ms)
        except ValueError:
            delay = 0
        if delay > 0:
            QTimer.singleShot(delay, app.quit)

    exec_fn = getattr(app, "exec", None) or app.exec_
    return int(exec_fn())


def binding_name() -> str:
    """Which Qt binding is in use (shown in the README/tests)."""
    return BINDING
