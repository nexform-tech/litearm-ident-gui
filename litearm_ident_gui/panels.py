"""Widget construction for the LiteArm identification main window.

Kept separate from the state machine so each file stays focused.
"""

from __future__ import annotations

import os

from . import config
from .qt_compat import ALIGN_CENTER, NO_INSERT, QtWidgets

DEVICE_COLORS = {
    "idle": "#5f6368",
    "hint": "#1a73e8",
    "busy": "#e8710a",
    "ok": "#137333",
    "error": "#c5221f",
}


class PanelsMixin:
    # ------------------------------------------------------------------ UI
    def _group(self, title: str):
        box = QtWidgets.QGroupBox(title)
        grid = QtWidgets.QGridLayout(box)
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        return box, grid

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        title = QtWidgets.QLabel("LiteArm 动力学辨识")
        title_font = title.font()
        title_font.setPointSize(title_font.pointSize() + 6)
        title_font.setBold(True)
        title.setFont(title_font)
        root.addWidget(title)

        subtitle = QtWidgets.QLabel(
            "基于 litearm-cpp · 傅里叶激励 · 辨识结果导出为控制器 SN 格式 YAML"
        )
        subtitle.setStyleSheet("color:#5f6368;")
        root.addWidget(subtitle)

        root.addWidget(self._build_connection_group())
        root.addWidget(self._build_settings_group())
        root.addWidget(self._build_run_group())
        root.addWidget(self._build_log_group(), 1)

        self.setCentralWidget(central)

    def _build_connection_group(self) -> QtWidgets.QGroupBox:
        box, grid = self._group("① 串口与设备")

        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.setInsertPolicy(NO_INSERT)
        self.port_combo.setMinimumWidth(420)
        self.port_combo.setToolTip("选择串口，或直接输入 /dev/ttyACM0、COM3 等")
        self.port_combo.currentTextChanged.connect(self._on_port_changed)

        self.refresh_button = QtWidgets.QPushButton("刷新")
        self.refresh_button.clicked.connect(self.refresh_ports)
        self.detect_button = QtWidgets.QPushButton("检测设备")
        self.detect_button.clicked.connect(self._on_detect)

        grid.addWidget(QtWidgets.QLabel("串口"), 0, 0)
        grid.addWidget(self.port_combo, 0, 1)
        grid.addWidget(self.refresh_button, 0, 2)
        grid.addWidget(self.detect_button, 0, 3)

        grid.addWidget(QtWidgets.QLabel("设备状态"), 1, 0)
        self.device_status = QtWidgets.QLabel("未检测")
        self.device_status.setStyleSheet(f"color:{DEVICE_COLORS['idle']};")
        grid.addWidget(self.device_status, 1, 1, 1, 3)

        grid.addWidget(QtWidgets.QLabel("工具目录"), 2, 0)
        self.tool_edit = QtWidgets.QLineEdit()
        self.tool_edit.setPlaceholderText("litearm-cpp 的 build 目录（含 10_identify 与 litearm-cpp）")
        self.tool_edit.editingFinished.connect(self._on_tool_text_changed)
        self.tool_browse_button = QtWidgets.QPushButton("浏览…")
        self.tool_browse_button.clicked.connect(self._on_browse_tool_dir)
        self.tool_detect_button = QtWidgets.QPushButton("自动检测")
        self.tool_detect_button.clicked.connect(self._on_auto_detect_tools)
        self.build_button = QtWidgets.QPushButton("构建工具")
        self.build_button.setToolTip("用 CMake 构建内置的 sdk/litearm-cpp")
        self.build_button.clicked.connect(self._on_build_sdk)
        grid.addWidget(self.tool_edit, 2, 1)
        grid.addWidget(self.tool_browse_button, 2, 2)
        grid.addWidget(self.tool_detect_button, 2, 3)
        grid.addWidget(self.build_button, 2, 4)

        self.tool_status = QtWidgets.QLabel("")
        self.tool_status.setStyleSheet(f"color:{DEVICE_COLORS['idle']};")
        self.tool_status.setWordWrap(True)
        grid.addWidget(self.tool_status, 3, 1, 1, 4)
        return box

    def _build_settings_group(self) -> QtWidgets.QGroupBox:
        box, grid = self._group("② 辨识设置")

        self.cycles_spin = QtWidgets.QSpinBox()
        self.cycles_spin.setRange(config.MIN_CYCLES, config.MAX_CYCLES)
        self.cycles_spin.setValue(config.DEFAULT_CYCLES)
        self.cycles_spin.setSuffix(" 轮")
        self.cycles_spin.setMaximumWidth(120)
        self.cycles_spin.setToolTip(
            f"每段傅里叶激励的循环次数；最少 {config.MIN_CYCLES} 轮。"
            f"默认激励文件含 2 段，每段都会重复该轮数（默认 {config.DEFAULT_CYCLES} 轮）"
        )
        self.cycles_spin.valueChanged.connect(self._save_config)
        self.cycles_spin.editingFinished.connect(self._normalize_cycles)
        self.cycles_hint = QtWidgets.QLabel(
            f"最少 {config.MIN_CYCLES} 轮（默认 {config.DEFAULT_CYCLES} 轮）"
        )
        self.cycles_hint.setStyleSheet("color:#5f6368;")
        grid.addWidget(QtWidgets.QLabel("每段辨识轮次"), 0, 0)
        grid.addWidget(self.cycles_spin, 0, 1)
        grid.addWidget(self.cycles_hint, 0, 2, 1, 2)

        self.sn_edit = QtWidgets.QLineEdit()
        self.sn_edit.setPlaceholderText("留空则自动使用 litearm-cpp 的 examples/SN.yaml")
        self.sn_edit.setMinimumWidth(320)
        self.sn_edit.editingFinished.connect(self._save_config)
        self.sn_browse_button = QtWidgets.QPushButton("浏览…")
        self.sn_browse_button.clicked.connect(self._on_browse_sn_template)
        grid.addWidget(QtWidgets.QLabel("SN 模板（可选）"), 1, 0)
        grid.addWidget(self.sn_edit, 1, 1)
        grid.addWidget(self.sn_browse_button, 1, 2)

        self.output_edit = QtWidgets.QLineEdit()
        self.output_edit.setPlaceholderText("留空则导出到 ./ident_result/SN_<时间戳>.yaml")
        self.output_edit.setMinimumWidth(320)
        self.output_edit.editingFinished.connect(self._save_config)
        self.output_browse_button = QtWidgets.QPushButton("浏览…")
        self.output_browse_button.clicked.connect(self._on_browse_output)
        grid.addWidget(QtWidgets.QLabel("输出 YAML"), 2, 0)
        grid.addWidget(self.output_edit, 2, 1)
        grid.addWidget(self.output_browse_button, 2, 2)

        self.home_first_check = QtWidgets.QCheckBox(
            "开始前回零（--home-first，最长约 60 s）"
        )
        self.home_first_check.setToolTip(
            "机械臂折叠顶着限位、或提示 current pose is outside the soft limits 时勾选"
        )
        self.home_first_check.toggled.connect(self._save_config)
        grid.addWidget(self.home_first_check, 3, 1, 1, 2)

        self.full_inertia_check = QtWidgets.QCheckBox(
            "完整惯量辨识（--full-inertia）"
        )
        self.full_inertia_check.setChecked(True)
        self.full_inertia_check.setToolTip(
            "求解全部 96 个参数（含惯量），而不是固定惯量只解摩擦/电枢"
        )
        self.full_inertia_check.toggled.connect(self._save_config)
        grid.addWidget(self.full_inertia_check, 4, 1, 1, 2)

        self.mount_combo = QtWidgets.QComboBox()
        for value, label in config.MOUNT_OPTIONS:
            self.mount_combo.addItem(label, value)
        self.mount_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToContents
        )
        self.mount_combo.setToolTip(
            "安装方向决定 base 系重力（m/s²，与 litearm-studio 的安装姿态一致）。\n"
            "正装是 CLI 默认，不传参（等同 --gravity 0,0,-9.81）；\n"
            "其他装法会追加 --gravity X,Y,Z，并下发到固件。\n"
            "⚠ 必须与实物一致：选错会把错误的重力向量写进固件，"
            "机械臂可能到不了位。"
        )
        self.mount_combo.currentIndexChanged.connect(self._save_config)
        grid.addWidget(QtWidgets.QLabel("安装方式"), 5, 0)
        grid.addWidget(self.mount_combo, 5, 1)
        return box

    def _build_run_group(self) -> QtWidgets.QGroupBox:
        box, grid = self._group("③ 运行")
        grid.setColumnStretch(0, 1)

        self.state_label = QtWidgets.QLabel("空闲")
        self.state_label.setAlignment(ALIGN_CENTER)
        self.state_label.setMinimumHeight(52)
        grid.addWidget(self.state_label, 0, 0, 1, 4)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        grid.addWidget(self.progress, 1, 0, 1, 4)

        self.start_button = QtWidgets.QPushButton("开始辨识")
        self.start_button.setMinimumHeight(36)
        self.start_button.setStyleSheet(
            "QPushButton{background:#1a73e8;color:white;font-weight:600;"
            "border-radius:6px;padding:6px 18px;}"
            "QPushButton:disabled{background:#c6dafc;color:#eef3fe;}"
        )
        self.start_button.clicked.connect(self._on_start)
        self.stop_button = QtWidgets.QPushButton("停止")
        self.stop_button.setMinimumHeight(36)
        self.stop_button.clicked.connect(self._on_stop)
        self.save_as_button = QtWidgets.QPushButton("导出 YAML…")
        self.save_as_button.setMinimumHeight(36)
        self.save_as_button.clicked.connect(self._on_save_as)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.save_as_button)
        buttons.addStretch(1)
        grid.addLayout(buttons, 2, 0, 1, 4)
        return box

    def _build_log_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("运行日志")
        layout = QtWidgets.QVBoxLayout(box)
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.document().setMaximumBlockCount(6000)
        font = self.log_view.font()
        font.setFamily("Consolas" if os.name == "nt" else "Monospace")
        font.setPointSize(9)
        self.log_view.setFont(font)
        layout.addWidget(self.log_view)
        return box

