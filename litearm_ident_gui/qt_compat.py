"""PyQt6-first Qt binding shim with a PyQt5 fallback.

Only the handful of enums/classes the GUI uses are normalised here, so the
rest of the code stays binding-agnostic.
"""

from __future__ import annotations

import codecs
import locale
import os

try:  # Preferred modern binding.
    from PyQt6 import QtCore, QtGui, QtWidgets
    from PyQt6.QtCore import QObject, QProcess, QTimer, Qt, pyqtSignal

    QT6 = True
    BINDING = "PyQt6"
except ImportError as pyqt6_error:  # pragma: no cover - PyQt5-only installs.
    try:
        from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: F401 - re-export
        from PyQt5.QtCore import (  # noqa: F401 - re-exported namespace
            QObject,
            QProcess,
            QTimer,
            Qt,
            pyqtSignal,
        )

        QT6 = False
        BINDING = "PyQt5"
    except ImportError as pyqt5_error:  # pragma: no cover
        raise ImportError(
            "无法加载 Qt 绑定。\n\n"
            f"PyQt6: {pyqt6_error}\n"
            f"PyQt5: {pyqt5_error}\n\n"
            "如果已经安装 PyQt6，但仍提示 libglib-2.0.so.0 / libGL.so.1 / "
            "libxkbcommon.so.0 等缺失，请运行 scripts/build_qt_runtime.sh，"
            "然后用 ./run.sh 启动（或设置 LITEARM_QT_RUNTIME 指向运行库目录）。"
        ) from pyqt5_error

if QT6:
    ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
    ALIGN_LEFT_VCENTER = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    ALIGN_RIGHT_VCENTER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    EXPANDING = QtWidgets.QSizePolicy.Policy.Expanding
    PREFERRED = QtWidgets.QSizePolicy.Policy.Preferred
    STYLED_PANEL = QtWidgets.QFrame.Shape.StyledPanel
    TEXT_SELECTABLE = Qt.TextInteractionFlag.TextSelectableByMouse
    USER_ROLE = Qt.ItemDataRole.UserRole
    TOOLTIP_ROLE = Qt.ItemDataRole.ToolTipRole
    NO_INSERT = QtWidgets.QComboBox.InsertPolicy.NoInsert
    TEXT_END = QtGui.QTextCursor.MoveOperation.End
    BOLD = QtGui.QFont.Weight.Bold
    YES = QtWidgets.QMessageBox.StandardButton.Yes
    NO = QtWidgets.QMessageBox.StandardButton.No
    OK = QtWidgets.QMessageBox.StandardButton.Ok
    MERGED_CHANNELS = QProcess.ProcessChannelMode.MergedChannels
    SEPARATE_CHANNELS = QProcess.ProcessChannelMode.SeparateChannels
    NORMAL_EXIT = QProcess.ExitStatus.NormalExit
    FAILED_TO_START = QProcess.ProcessError.FailedToStart
else:  # pragma: no cover
    ALIGN_CENTER = Qt.AlignCenter
    ALIGN_LEFT_VCENTER = Qt.AlignLeft | Qt.AlignVCenter
    ALIGN_RIGHT_VCENTER = Qt.AlignRight | Qt.AlignVCenter
    EXPANDING = QtWidgets.QSizePolicy.Expanding
    PREFERRED = QtWidgets.QSizePolicy.Preferred
    STYLED_PANEL = QtWidgets.QFrame.StyledPanel
    TEXT_SELECTABLE = Qt.TextSelectableByMouse
    USER_ROLE = Qt.UserRole
    TOOLTIP_ROLE = Qt.ToolTipRole
    NO_INSERT = QtWidgets.QComboBox.NoInsert
    TEXT_END = QtGui.QTextCursor.End
    BOLD = QtGui.QFont.Bold
    YES = QtWidgets.QMessageBox.Yes
    NO = QtWidgets.QMessageBox.No
    OK = QtWidgets.QMessageBox.Ok
    MERGED_CHANNELS = QProcess.MergedChannels
    SEPARATE_CHANNELS = QProcess.SeparateChannels
    NORMAL_EXIT = QProcess.NormalExit
    FAILED_TO_START = QProcess.FailedToStart


def enable_high_dpi() -> None:
    """Qt5 needs explicit high-DPI opt-in; Qt6 always scales."""
    if QT6:
        return
    QtWidgets.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)


def stream_encoding() -> str:
    """Console encoding used by the child process when stdout is a pipe."""
    if os.name == "nt":
        return locale.getpreferredencoding(False) or "utf-8"
    return "utf-8"


def make_stream_decoder():
    """Incremental decoder so multi-byte characters split across chunks survive."""
    return codecs.getincrementaldecoder(stream_encoding())(errors="replace")
