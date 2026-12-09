"""Main window: port selection, device handshake, identification, YAML export."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Optional

from . import config, device, diagnostics, output
from .commands import build_identify_arguments
from .qt_compat import (
    TEXT_END,
    TOOLTIP_ROLE,
    YES,
    NO,
    QtWidgets,
)
from .panels import DEVICE_COLORS, PanelsMixin
from .runner import (
    BuildOutcome,
    BuildWorker,
    EnableOutcome,
    EnableWorker,
    IdentifyOutcome,
    IdentifyWorker,
    ProbeOutcome,
    ProbeWorker,
)

YAML_FILTER = "YAML 文件 (*.yaml *.yml);;所有文件 (*)"

STATE_TEXT = {
    "idle": "空闲",
    "ready": "就绪",
    "probing": "检测中…",
    "building": "构建工具中…",
    "resetting": "复位中…",
    "enabling": "使能中…",
    "running": "辨识中…",
    "stopping": "正在停止…",
    "done": "辨识完成",
    "failed": "辨识失败",
    "cancelled": "已取消",
}

STATE_STYLE = {
    "idle": "background:#f1f3f4; color:#5f6368;",
    "ready": "background:#e8f0fe; color:#1a73e8;",
    "probing": "background:#fff3e0; color:#e8710a;",
    "building": "background:#fff3e0; color:#e8710a;",
    "resetting": "background:#fff3e0; color:#e8710a;",
    "enabling": "background:#fff3e0; color:#e8710a;",
    "running": "background:#fff3e0; color:#e8710a;",
    "stopping": "background:#fff3e0; color:#e8710a;",
    "done": "background:#e6f4ea; color:#137333;",
    "failed": "background:#fce8e6; color:#c5221f;",
    "cancelled": "background:#f1f3f4; color:#5f6368;",
}

class MainWindow(PanelsMixin, QtWidgets.QMainWindow):
    def __init__(
        self,
        app_config: Optional[config.AppConfig] = None,
        config_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self._config = app_config or config.AppConfig.load()
        self._config_path = config_path
        self._tools = config.discover_tools(self._config.bin_dir or None)
        self._probe_worker: Optional[ProbeWorker] = None
        self._prepare_worker: Optional[EnableWorker] = None
        self._prepare_stage = ""
        self._prepare_port = ""
        self._identify_worker: Optional[IdentifyWorker] = None
        self._build_worker: Optional[BuildWorker] = None
        self._pending_identify: Optional[tuple[list[str], Path]] = None
        self._last_result: Optional[Path] = None
        self._last_output_dir: Optional[Path] = None
        self._pending_destination: Optional[Path] = None
        self._device_verified = False
        self._verified_port = ""
        self._state = "idle"
        self._output_was_user = False
        self._output_auto_filled = False
        self._tool_dir_explicit = bool(self._config.bin_dir)

        self.setWindowTitle("LiteArm 动力学辨识上位机")
        self.resize(960, 900)
        # Loading settings must not trigger valueChanged -> _save_config while
        # the other fields are still empty.
        self._loading = True
        self._build_ui()
        # Honour the layout's real minimum: an explicit smaller minimum would
        # let the grid compress its rows and overlap the labels.
        self.setMinimumSize(self.minimumSizeHint())
        self.output_edit.textEdited.connect(self._on_output_edited)
        self._apply_config()
        self._loading = False
        self._refresh_tools_status()
        self.refresh_ports()
        self._set_state("idle")
        self._update_controls()

    # ------------------------------------------------------------- config
    def _apply_config(self) -> None:
        self.cycles_spin.setValue(config.clamp_cycles(self._config.cycles))
        self.sn_edit.setText(self._config.sn_template)
        self.output_edit.setText(self._config.last_output)
        self.home_first_check.setChecked(self._config.home_first)
        self.full_inertia_check.setChecked(self._config.full_inertia)
        mount = config.normalize_mount(self._config.mount)
        mount_index = self.mount_combo.findData(mount)
        if mount_index >= 0:
            self.mount_combo.setCurrentIndex(mount_index)
        if self._config.bin_dir:
            self.tool_edit.setText(self._config.bin_dir)

    def _normalize_cycles(self) -> None:
        """Clamp text typed into the spin box back to the allowed range."""
        self.cycles_spin.interpretText()
        if self.cycles_spin.value() < config.MIN_CYCLES:
            self.cycles_spin.setValue(config.MIN_CYCLES)
        self._save_config()

    def _on_output_edited(self, _text: str) -> None:
        """The user typed a destination; it is no longer an auto-filled path."""
        self._output_auto_filled = False

    def _save_config(self) -> None:
        if self._loading or not hasattr(self, "cycles_spin"):
            return
        self._config.cycles = self.cycles_spin.value()
        port = self._current_port()
        self._config.last_port = port.device if port is not None else ""
        self._config.last_output = self.output_edit.text().strip()
        self._config.sn_template = self.sn_edit.text().strip()
        self._config.home_first = self.home_first_check.isChecked()
        self._config.full_inertia = self.full_inertia_check.isChecked()
        self._config.mount = (
            self.mount_combo.currentData() or config.MOUNT_UPRIGHT
        )
        self._config.bin_dir = self._tool_dir_for_config()
        if self._config_path is not None:
            self._config.save(self._config_path)
        else:
            self._config.save()

    def _tool_dir_for_config(self) -> str:
        """Persist only an explicit tool dir, preferably relative to this folder.

        Auto-detected directories are re-found on every start; storing them
        would hard-code a machine path in config.json.
        """
        if not self._tool_dir_explicit:
            return ""
        text = self.tool_edit.text().strip()
        if not text:
            return ""
        path = Path(text).expanduser()
        try:
            return os.path.relpath(path.resolve(), config.APP_DIR)
        except (OSError, ValueError):
            return str(path)

    def _refresh_tools_status(self) -> None:
        if self._tools.usable:
            if self._tools.bin_dir is not None:
                self.tool_edit.setText(str(self._tools.bin_dir))
            if self._tools.can_probe:
                text = f"已找到辨识工具：{self._tools.identify}"
                color = DEVICE_COLORS["ok"]
            else:
                text = (
                    f"已找到 {self._tools.identify}，但缺少 litearm-cpp；"
                    "无法做设备握手检测"
                )
                color = DEVICE_COLORS["hint"]
        else:
            missing = self._tools.missing_summary() or config.exe_name(config.IDENTIFY_EXE)
            text = (
                f"未找到 {missing}。可点击“构建工具”构建内置 SDK，"
                "或手动选择 build 目录"
            )
            color = DEVICE_COLORS["error"]
        self.tool_status.setText(text)
        self.tool_status.setStyleSheet(f"color:{color};")

    # --------------------------------------------------------------- ports
    def _port_tooltip(self, port: device.SerialPort) -> str:
        parts = [port.description, port.manufacturer, port.hwid]
        if port.vid is not None and port.pid is not None:
            parts.append(f"VID:PID {port.vid:04x}:{port.pid:04x}")
        return "\n".join(part for part in parts if part)

    def refresh_ports(self) -> None:
        current_port = self._current_port()
        current = current_port.device if current_port is not None else ""
        scan = device.list_serial_ports()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for port in scan.ports:
            self.port_combo.addItem(port.label(), port)
            index = self.port_combo.count() - 1
            self.port_combo.setItemData(index, self._port_tooltip(port), TOOLTIP_ROLE)
        self.port_combo.blockSignals(False)

        target = current or self._config.last_port
        by_device = {}
        for index in range(self.port_combo.count()):
            data = self.port_combo.itemData(index)
            if isinstance(data, device.SerialPort):
                by_device[data.device] = index
        hint_index = next(
            (i for i, port in enumerate(scan.ports) if port.is_litearm_hint), None
        )
        if target and target in by_device:
            self.port_combo.setCurrentIndex(by_device[target])
        elif hint_index is not None:
            self.port_combo.setCurrentIndex(hint_index)
        elif target:
            # Keep a saved/manual port even when it is not enumerated yet
            # (e.g. the USB device is not attached right now).
            self.port_combo.setEditText(target)
        elif scan.ports:
            self.port_combo.setCurrentIndex(0)

        if scan.note:
            self._log_line(scan.note)
        if not scan.ports:
            self._log_line("未发现串口；可手动输入设备路径后点击“检测设备”。")
        self._on_port_changed(self.port_combo.currentText())

    def _current_port(self) -> Optional[device.SerialPort]:
        data = self.port_combo.currentData()
        index = self.port_combo.currentIndex()
        if (
            isinstance(data, device.SerialPort)
            and index >= 0
            and self.port_combo.currentText() == self.port_combo.itemText(index)
        ):
            return data
        text = self.port_combo.currentText().strip()
        if not text:
            return None
        # The user typed a device path manually; the combo still shows a label.
        return device.SerialPort(device=text)

    def _on_port_changed(self, _text: str) -> None:
        port = self._current_port()
        device_path = port.device if port is not None else ""
        if device_path != self._verified_port:
            self._device_verified = False
            if self._state in {"ready", "done", "failed", "cancelled"}:
                self._set_state("idle")
        if self._device_verified:
            self._set_device_status(f"已识别 litearm-stm32（{device_path}）", "ok")
        elif port is not None and port.is_litearm_hint:
            self._set_device_status(
                "检测到 LiteArm CDC 端口（VID:PID 1d50:606f，未握手验证）", "hint"
            )
        else:
            self._set_device_status("未检测", "idle")
        self._update_controls()

    def _set_device_status(self, text: str, kind: str) -> None:
        self.device_status.setText(text)
        self.device_status.setStyleSheet(f"color:{DEVICE_COLORS.get(kind, '#5f6368')};")

    # --------------------------------------------------------------- tools
    def _apply_tools(self, new_tools: config.Toolchain) -> None:
        """Adopt a new toolchain, resetting the device check only if it changed."""
        changed = (self._tools.identify, self._tools.cli) != (
            new_tools.identify,
            new_tools.cli,
        )
        self._tools = new_tools
        if changed:
            # A different litearm-cpp invalidates the earlier firmware handshake.
            self._reset_verification()
        self._refresh_tools_status()
        self._save_config()
        self._update_controls()

    def _on_tool_text_changed(self) -> None:
        self._tool_dir_explicit = True
        directory = self.tool_edit.text().strip()
        self._apply_tools(config.discover_tools(directory or None))

    def _on_browse_tool_dir(self) -> None:
        start = self.tool_edit.text().strip() or str(Path.home())
        directory = QtWidgets.QFileDialog.getExistingDirectory(
            self, "选择 litearm-cpp 的 build 目录", start
        )
        if directory:
            self.tool_edit.setText(directory)
            self._on_tool_text_changed()

    def _on_auto_detect_tools(self) -> None:
        self._tool_dir_explicit = False
        self.tool_edit.setText("")
        self._apply_tools(config.discover_tools(None))

    def _on_build_sdk(self) -> None:
        if self._state in {"probing", "building", "running", "stopping"}:
            return
        script = config.APP_DIR / "scripts" / "build_sdk.py"
        sdk = config.APP_DIR / "sdk" / "litearm-cpp"
        if not script.is_file():
            QtWidgets.QMessageBox.critical(
                self, "构建工具", f"未找到构建脚本：\n{script}"
            )
            return
        if not (sdk / "CMakeLists.txt").is_file():
            QtWidgets.QMessageBox.critical(
                self, "构建工具", f"未找到内置 SDK：\n{sdk}"
            )
            return

        answer = QtWidgets.QMessageBox.question(
            self,
            "构建 C++ 工具",
            (
                "将用 CMake 构建内置 SDK：\n"
                f"{sdk}\n\n"
                "需要 CMake 和 C++ 编译器（Windows: Visual Studio Build Tools；"
                "Linux: g++/clang++），可能需要几分钟。\n\n是否开始？"
            ),
            YES | NO,
            NO,
        )
        if answer != YES:
            return

        self._log_line("-" * 62)
        self._log_line(f"开始构建 SDK：{sdk}")
        self._set_state("building")
        self._set_progress(indeterminate=True)
        worker = BuildWorker(self)
        worker.log.connect(self._append_stream)
        worker.finished.connect(self._on_build_finished)
        self._build_worker = worker
        worker.start(script, config.APP_DIR)
        self._update_controls()

    def _on_build_finished(self, outcome: BuildOutcome) -> None:
        worker = self._build_worker
        self._build_worker = None
        if worker is not None:
            worker.deleteLater()

        self._set_progress(indeterminate=False, value=0)
        if outcome.success:
            self._log_line(f"SDK 构建完成，用时 {outcome.elapsed_s:.1f} s")
            self._set_state("idle")
            self._on_auto_detect_tools()
            QtWidgets.QMessageBox.information(
                self, "构建完成", "C++ SDK 已构建完成，已自动检测工具目录。"
            )
        elif outcome.cancelled:
            self._set_state("idle")
            self._log_line("SDK 构建已取消")
        else:
            self._set_state("idle")
            self._log_line(outcome.message)
            lines = [
                line for line in outcome.log_text.splitlines() if line.strip()
            ]
            tail = "\n".join(lines[-12:])
            QtWidgets.QMessageBox.critical(
                self,
                "构建失败",
                f"{outcome.message}\n\n{tail}\n\n完整输出见运行日志。",
            )
        self._update_controls()

    def _reset_verification(self) -> None:
        self._device_verified = False
        self._verified_port = ""
        self._set_device_status("未检测", "idle")
        self._set_state("idle")

    # -------------------------------------------------------------- detect
    def _on_detect(self) -> None:
        if self._state in {"probing", "running", "stopping"}:
            return
        port = self._current_port()
        if port is None:
            QtWidgets.QMessageBox.warning(self, "检测设备", "请先选择或输入串口。")
            return
        if not self._tools.can_probe:
            if port.is_litearm_hint:
                detail = (
                    "该端口的 VID:PID 与 litearm-stm32 匹配，"
                    "但缺少 litearm-cpp，无法完成握手验证。"
                )
                self._set_device_status(detail, "hint")
            else:
                detail = "缺少 litearm-cpp，无法验证设备身份。"
                self._set_device_status(detail, "error")
            QtWidgets.QMessageBox.warning(self, "检测设备", detail)
            return

        self._set_state("probing")
        self._set_progress(indeterminate=True)
        self._set_device_status("检测中…（等待固件握手）", "busy")
        self._log_line("开始设备握手检测")
        worker = ProbeWorker(self)
        worker.log.connect(self._append_stream)
        worker.finished.connect(self._on_probe_finished)
        self._probe_worker = worker
        worker.start(self._tools.cli, port.device)
        self._update_controls()

    def _on_probe_finished(self, outcome: ProbeOutcome) -> None:
        worker = self._probe_worker
        self._probe_worker = None
        if worker is not None:
            worker.deleteLater()

        result = outcome.result
        port = self._current_port()
        port_text = port.device if port is not None else ""
        variant = device.parse_firmware_version(result.firmware)
        supported = (
            result.is_litearm
            and result.joints == 7
            and variant is not None
            and variant[3] == "7J"
        )
        if result.is_litearm and not supported:
            self._device_verified = False
            self._verified_port = ""
            self._set_device_status(
                f"已识别 litearm-stm32，但 10_identify 仅支持 7J：{result.detail}",
                "error",
            )
            self._set_state("idle")
            self._log_line(f"设备不受支持：{result.detail}")
            self._set_progress(indeterminate=False, value=0)
            QtWidgets.QMessageBox.warning(
                self,
                "检测设备",
                f"设备是 litearm-stm32，但辨识工具需要 7J 机械臂。\n\n{result.detail}",
            )
        elif result.is_litearm:
            self._device_verified = True
            self._verified_port = port_text
            self._set_device_status(f"已识别 litearm-stm32：{result.detail}", "ok")
            self._set_state("ready")
            self._log_line(f"设备握手成功：{result.detail}")
            self._set_progress(indeterminate=False, value=0)
        else:
            self._device_verified = False
            self._verified_port = ""
            self._set_device_status(f"检测失败：{result.detail}", "error")
            self._set_state("idle")
            self._log_line(f"设备检测失败：{result.detail}")
            self._set_progress(indeterminate=False, value=0)
            QtWidgets.QMessageBox.warning(
                self, "检测设备", f"设备检测失败。\n\n{result.detail}"
            )
        self._update_controls()

    # ------------------------------------------------------------ identify
    def _output_destination(self) -> Path:
        text = self.output_edit.text().strip()
        if not text:
            return output.default_output_path(config.APP_DIR)
        path = Path(text).expanduser()
        if path.is_dir():
            return path / f"SN_{output.timestamp_suffix()}.yaml"
        return path

    def _on_start(self) -> None:
        if self._state in {
            "probing",
            "building",
            "resetting",
            "enabling",
            "running",
            "stopping",
        }:
            return
        port = self._current_port()
        if port is None:
            QtWidgets.QMessageBox.warning(self, "开始辨识", "请先选择或输入串口。")
            return
        if not self._tools.usable:
            QtWidgets.QMessageBox.critical(
                self, "开始辨识", "未找到 10_identify，请先选择正确的工具目录。"
            )
            return
        if not self._tools.can_probe:
            QtWidgets.QMessageBox.critical(
                self,
                "开始辨识",
                "缺少 litearm-cpp，无法在开始前自动使能机械臂。",
            )
            return
        if not self._device_verified:
            QtWidgets.QMessageBox.warning(
                self, "开始辨识", "请先点击“检测设备”，确认连接的是 litearm-stm32。"
            )
            return

        try:
            sn_template = self._sn_template_path()
            sn_warnings: list[str] = []
            if sn_template is not None:
                sn_warnings = output.validate_sn_template(sn_template)
        except ValueError as exc:
            QtWidgets.QMessageBox.critical(self, "开始辨识", str(exc))
            return
        coeffs = config.find_repo_asset(
            self._tools.bin_dir, "examples/fourier_coeffs_default.txt"
        )
        self._normalize_cycles()
        cycles = self.cycles_spin.value()
        home_first = self.home_first_check.isChecked()
        full_inertia = self.full_inertia_check.isChecked()
        mount = self.mount_combo.currentData() or config.MOUNT_UPRIGHT
        mount_label = dict(config.MOUNT_OPTIONS).get(mount, mount)

        self._output_was_user = bool(self.output_edit.text().strip()) and not (
            self._output_auto_filled
        )
        if self._output_was_user:
            destination = self._output_destination()
            self._pending_destination = destination
            display_destination = str(destination)
        else:
            self._pending_destination = None
            display_destination = (
                str(output.default_output_path(config.APP_DIR))
                + "（自动命名，避免覆盖已有文件）"
            )

        answer = QtWidgets.QMessageBox.warning(
            self,
            "确认开始辨识",
            (
                f"串口：{port.device}\n"
                f"每段辨识轮次：{cycles}（默认激励 2 段）\n"
                f"完整惯量辨识：{'是（--full-inertia）' if full_inertia else '否'}\n"
                f"安装方式：{mount_label}（会写入固件重力向量，必须与实物一致）\n"
                f"开始前回零：{'是' if home_first else '否'}\n"
                f"输出 YAML：{display_destination}\n\n"
                "机械臂将先复位（reset）再使能，并按傅里叶轨迹运动。\n"
                "安装方式选错会让重力补偿方向相反，机械臂可能到不了位。\n"
                "reset 可能短暂失去保持力矩，请托住机械臂。\n"
                "请确认工作区无人、机械臂已固定、急停按钮可用。\n\n"
                "是否开始？"
            ),
            YES | NO,
            NO,
        )
        if answer != YES:
            self._pending_destination = None
            return

        if self._output_was_user and destination.exists():
            overwrite = QtWidgets.QMessageBox.question(
                self,
                "覆盖文件",
                f"输出文件已存在：\n{destination}\n\n是否覆盖？",
                YES | NO,
                NO,
            )
            if overwrite != YES:
                self._pending_destination = None
                return

        target_dir = (
            destination.parent
            if self._output_was_user
            else config.APP_DIR / output.DEFAULT_OUTPUT_DIRNAME
        )
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._pending_destination = None
            QtWidgets.QMessageBox.critical(
                self, "开始辨识", f"输出目录不可写：\n{target_dir}\n\n{exc}"
            )
            return

        self._last_result = None
        self._cleanup_output_dir()
        try:
            output_dir = Path(tempfile.mkdtemp(prefix="litearm_ident_"))
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "开始辨识", f"无法创建临时目录：{exc}")
            return
        self._last_output_dir = output_dir

        try:
            arguments = build_identify_arguments(
                port=port.device,
                cycles=cycles,
                output_dir=output_dir,
                sn_template=sn_template,
                coeffs=coeffs,
                home_first=home_first,
                full_inertia=full_inertia,
                mount=mount,
            )
        except ValueError as exc:
            shutil.rmtree(output_dir, ignore_errors=True)
            self._last_output_dir = None
            QtWidgets.QMessageBox.critical(self, "开始辨识", str(exc))
            return

        if sn_template is None:
            self._log_line(
                "未找到 examples/SN.yaml，将使用 10_identify 的内置默认模板"
            )
        if coeffs is None:
            self._log_line(
                "未找到 examples/fourier_coeffs_default.txt，将使用工具内置默认系数"
            )
        for warning in sn_warnings:
            self._log_line(f"SN 模板警告：{warning}")
        self._log_line("-" * 62)
        self._log_line(
            f"开始辨识：串口 {port.device}，{cycles} 轮/段，临时输出 {output_dir}"
        )
        self._pending_identify = (arguments, output_dir)
        self._prepare_port = port.device
        self._start_prepare("reset")

    def _start_prepare(self, stage: str) -> None:
        self._prepare_stage = stage
        label = "复位" if stage == "reset" else "使能"
        self._set_state("resetting" if stage == "reset" else "enabling")
        self._set_progress(indeterminate=True)
        self._log_line(f"正在{label}机械臂（{self._prepare_port}）…")
        worker = EnableWorker(self)
        worker.log.connect(self._append_stream)
        worker.finished.connect(self._on_prepare_finished)
        self._prepare_worker = worker
        worker.start(self._tools.cli, self._prepare_port, action=stage)
        self._update_controls()

    def _begin_identify(self) -> None:
        pending = self._pending_identify
        self._pending_identify = None
        if pending is None:
            return
        arguments, output_dir = pending
        self._set_state("running")
        self._set_progress(indeterminate=True)
        worker = IdentifyWorker(self)
        worker.log.connect(self._append_stream)
        worker.finished.connect(self._on_identify_finished)
        self._identify_worker = worker
        worker.start(self._tools.identify, arguments, output_dir)
        self._update_controls()

    def _on_prepare_finished(self, outcome: EnableOutcome) -> None:
        worker = self._prepare_worker
        self._prepare_worker = None
        if worker is not None:
            worker.deleteLater()

        if outcome.success and outcome.action == "reset":
            self._log_line("复位完成，正在使能机械臂…")
            self._start_prepare("enable")
            return
        if outcome.success:
            self._log_line("机械臂已使能，开始辨识")
            self._prepare_stage = ""
            self._begin_identify()
            return

        self._pending_identify = None
        self._prepare_stage = ""
        self._set_state("idle")
        self._set_progress(indeterminate=False, value=0)
        self._cleanup_output_dir()
        if outcome.cancelled:
            self._log_line(outcome.message)
        else:
            label = "复位" if outcome.action == "reset" else "使能"
            diagnosis = diagnostics.diagnose_prepare_failure(
                outcome.log_text,
                action=outcome.action,
                message=outcome.message,
                exit_code=outcome.exit_code,
            )
            self._log_line(f"{outcome.message}：{diagnosis.title}")
            QtWidgets.QMessageBox.critical(
                self,
                f"{label}失败：{diagnosis.title}",
                diagnosis.render(),
            )
        self._update_controls()

    def _sn_template_path(self) -> Optional[Path]:
        text = self.sn_edit.text().strip()
        if text:
            path = Path(text).expanduser()
            if not path.is_file():
                raise ValueError(f"SN 模板不存在：\n{path}")
            return path.resolve()
        return config.find_repo_asset(self._tools.bin_dir, "examples/SN.yaml")

    def _on_identify_finished(self, outcome: IdentifyOutcome) -> None:
        worker = self._identify_worker
        self._identify_worker = None
        if worker is not None:
            worker.deleteLater()

        if outcome.success and outcome.yaml_path is not None:
            self._finish_success(outcome)
        elif outcome.cancelled:
            self._set_state("cancelled")
            self._set_progress(indeterminate=False, value=0)
            self._log_line("辨识已取消")
            self._cleanup_output_dir()
        else:
            self._set_state("failed")
            self._set_progress(indeterminate=False, value=0)
            self._cleanup_output_dir()
            diagnosis = diagnostics.diagnose_identify_failure(
                outcome.log_text,
                exit_code=outcome.exit_code,
                message=outcome.message,
            )
            log_path = output.write_run_log(config.APP_DIR, outcome.log_text)
            self._log_line(f"{outcome.message}：{diagnosis.title}")
            note = f"本次完整日志：{log_path}" if log_path is not None else ""
            QtWidgets.QMessageBox.critical(
                self,
                f"辨识失败：{diagnosis.title}",
                diagnosis.render(note),
            )
        self._update_controls()

    def _finish_success(self, outcome: IdentifyOutcome) -> None:
        if self._output_was_user and self._pending_destination is not None:
            destination = self._pending_destination
        else:
            # Use the completion-time SN name and never replace an old run.
            base = (
                output.default_output_path(config.APP_DIR).parent
                / outcome.yaml_path.name
            )
            destination = output.unique_path(base)
            if destination != base:
                self._log_line(
                    f"目标已存在，改用不冲突的文件名：{destination.name}"
                )
        self._pending_destination = None
        try:
            final = output.export_yaml(outcome.yaml_path, destination)
        except OSError as exc:
            self._last_result = outcome.yaml_path
            self._set_state("failed")
            self._set_progress(indeterminate=False, value=0)
            self._log_line(f"辨识完成，但导出 YAML 失败：{exc}")
            QtWidgets.QMessageBox.critical(
                self,
                "导出失败",
                f"辨识已完成，但无法写入：\n{destination}\n\n{exc}\n\n"
                "可点击“导出 YAML…”另选位置。",
            )
            return

        self._last_result = final
        self._output_auto_filled = not self._output_was_user
        self.output_edit.setText(str(final))
        self._config.last_output = str(final)
        self._save_config()
        self._set_state("done")
        self._set_progress(indeterminate=False, value=100)
        self._log_line(f"辨识完成，用时 {outcome.elapsed_s:.1f} s")
        self._log_line(f"已导出 YAML：{final}")
        self._cleanup_output_dir()
        QtWidgets.QMessageBox.information(
            self, "辨识完成", f"辨识完成。\n\nYAML 已导出到：\n{final}"
        )

    def _cleanup_output_dir(self) -> None:
        directory = self._last_output_dir
        if directory is None:
            return
        # An export failure keeps the only copy in the temp dir; never delete
        # the file "导出 YAML…" would need.
        if self._last_result is not None:
            try:
                if self._last_result.resolve().is_relative_to(directory.resolve()):
                    return
            except (OSError, ValueError):
                pass
        shutil.rmtree(directory, ignore_errors=True)
        self._last_output_dir = None

    def _on_stop(self) -> None:
        if self._state in {"resetting", "enabling"}:
            if self._prepare_worker is None or not self._prepare_worker.running:
                return
            label = "复位" if self._state == "resetting" else "使能"
            answer = QtWidgets.QMessageBox.question(
                self,
                f"停止{label}",
                f"确定停止{label}吗？",
                YES | NO,
                NO,
            )
            if answer != YES:
                return
            self._set_state("stopping")
            self._prepare_worker.cancel()
            self._update_controls()
            return
        if self._state == "building":
            if self._build_worker is None or not self._build_worker.running:
                return
            answer = QtWidgets.QMessageBox.question(
                self,
                "停止构建",
                "确定停止 C++ SDK 构建吗？",
                YES | NO,
                NO,
            )
            if answer != YES:
                return
            self._set_state("stopping")
            self._build_worker.cancel()
            self._update_controls()
            return
        if self._identify_worker is None or not self._identify_worker.running:
            return
        answer = QtWidgets.QMessageBox.question(
            self,
            "停止辨识",
            "确定停止辨识并终止机械臂激励吗？",
            YES | NO,
            NO,
        )
        if answer != YES:
            return
        self._set_state("stopping")
        self._identify_worker.cancel()
        self._update_controls()

    # -------------------------------------------------------------- export
    def _on_save_as(self) -> None:
        if self._last_result is None or not self._last_result.is_file():
            QtWidgets.QMessageBox.warning(self, "导出 YAML", "当前没有可导出的辨识结果。")
            return
        default = self.output_edit.text().strip() or str(
            output.default_output_path(config.APP_DIR)
        )
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出辨识结果 YAML", default, YAML_FILTER
        )
        if not filename:
            return
        try:
            final = output.export_yaml(self._last_result, Path(filename))
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "导出 YAML", f"写入失败：{exc}")
            return
        self._output_auto_filled = False
        self.output_edit.setText(str(final))
        self._config.last_output = str(final)
        self._save_config()
        self._log_line(f"已导出 YAML：{final}")
        QtWidgets.QMessageBox.information(self, "导出 YAML", f"已保存到：\n{final}")

    def _on_browse_output(self) -> None:
        default = self.output_edit.text().strip() or str(
            output.default_output_path(config.APP_DIR)
        )
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "选择 YAML 输出位置", default, YAML_FILTER
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix == "":
            path = path.with_suffix(".yaml")
        self._output_auto_filled = False
        self.output_edit.setText(str(path))
        self._save_config()

    def _on_browse_sn_template(self) -> None:
        start = self.sn_edit.text().strip() or str(config.APP_DIR)
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "选择 SN 模板", start, YAML_FILTER
        )
        if filename:
            self.sn_edit.setText(filename)
            self._save_config()

    # -------------------------------------------------------------- status
    def _set_state(self, state: str) -> None:
        self._state = state
        self.state_label.setText(STATE_TEXT.get(state, state))
        self.state_label.setStyleSheet(
            "QLabel {"
            f"{STATE_STYLE.get(state, '')}"
            "border-radius:8px;padding:12px;font-size:17px;font-weight:600;"
            "}"
        )

    def _set_progress(self, indeterminate: bool, value: int = 0) -> None:
        if indeterminate:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(value)

    def _update_controls(self) -> None:
        busy = self._state in {
            "probing",
            "building",
            "resetting",
            "enabling",
            "running",
            "stopping",
        }
        has_port = self._current_port() is not None
        self.port_combo.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        self.detect_button.setEnabled(not busy and has_port)
        self.tool_edit.setEnabled(not busy)
        self.tool_browse_button.setEnabled(not busy)
        self.tool_detect_button.setEnabled(not busy)
        self.build_button.setEnabled(not busy)
        self.cycles_spin.setEnabled(not busy)
        self.sn_edit.setEnabled(not busy)
        self.sn_browse_button.setEnabled(not busy)
        self.output_edit.setEnabled(not busy)
        self.output_browse_button.setEnabled(not busy)
        self.start_button.setEnabled(
            not busy
            and has_port
            and self._tools.usable
            and self._device_verified
        )
        self.stop_button.setEnabled(
            self._state in {"running", "building", "resetting", "enabling"}
        )
        self.save_as_button.setEnabled(
            not busy and self._last_result is not None and self._last_result.is_file()
        )

    # ----------------------------------------------------------------- log
    def _append_stream(self, text: str) -> None:
        if not text:
            return
        scrollbar = self.log_view.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 4
        cursor = self.log_view.textCursor()
        cursor.movePosition(TEXT_END)
        cursor.insertText(text)
        if at_bottom:
            scrollbar.setValue(scrollbar.maximum())

    def _log_line(self, message: str) -> None:
        self.log_view.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {message}")
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # --------------------------------------------------------------- close
    def closeEvent(self, event) -> None:
        if self._build_worker is not None and self._build_worker.running:
            answer = QtWidgets.QMessageBox.question(
                self,
                "退出",
                "SDK 构建正在进行，退出会终止构建。确定退出吗？",
                YES | NO,
                NO,
            )
            if answer != YES:
                event.ignore()
                return
            self._build_worker.shutdown()
        if self._prepare_worker is not None and self._prepare_worker.running:
            label = "复位" if self._state == "resetting" else "使能"
            answer = QtWidgets.QMessageBox.question(
                self,
                "退出",
                f"正在{label}机械臂，退出会终止{label}。确定退出吗？",
                YES | NO,
                NO,
            )
            if answer != YES:
                event.ignore()
                return
            self._prepare_worker.shutdown()
        if self._identify_worker is not None and self._identify_worker.running:
            answer = QtWidgets.QMessageBox.question(
                self,
                "退出",
                "辨识正在进行，退出会终止机械臂激励。确定退出吗？",
                YES | NO,
                NO,
            )
            if answer != YES:
                event.ignore()
                return
            # Block briefly here: the event loop is about to end, so the
            # worker's kill timer would never fire.
            self._identify_worker.shutdown()
        if self._probe_worker is not None and self._probe_worker.running:
            self._probe_worker.shutdown()
        self._save_config()
        event.accept()
