"""Async QProcess wrappers for device probing and identification runs."""

from __future__ import annotations

import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import device, output
from .qt_compat import (
    FAILED_TO_START,
    MERGED_CHANNELS,
    NORMAL_EXIT,
    QObject,
    QProcess,
    QTimer,
    SEPARATE_CHANNELS,
    make_stream_decoder,
    pyqtSignal,
)

PROBE_TIMEOUT_MS = 12_000
ENABLE_TIMEOUT_MS = 20_000
TERMINATE_GRACE_MS = 3_000
MAX_LOG_CHARS = 500_000


@dataclass(frozen=True)
class ProbeOutcome:
    result: device.ProbeResult
    timed_out: bool = False
    log_text: str = ""


@dataclass(frozen=True)
class IdentifyOutcome:
    success: bool
    cancelled: bool
    exit_code: Optional[int]
    yaml_path: Optional[Path]
    message: str
    elapsed_s: float
    output_dir: Path
    log_text: str


class ProbeWorker(QObject):
    """Runs ``litearm-cpp --port PORT fw`` and interprets the handshake."""

    log = pyqtSignal(str)
    finished = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._stdout: list[str] = []
        self._stderr: list[str] = []
        self._out_decoder = make_stream_decoder()
        self._err_decoder = make_stream_decoder()
        self._timed_out = False
        self._done = False

    @property
    def running(self) -> bool:
        return self._proc is not None

    def start(self, cli: Path, port: str) -> None:
        if self._proc is not None:
            return
        self._stdout = []
        self._stderr = []
        self._out_decoder = make_stream_decoder()
        self._err_decoder = make_stream_decoder()
        self._timed_out = False
        self._done = False

        proc = QProcess(self)
        proc.setProcessChannelMode(SEPARATE_CHANNELS)
        proc.readyReadStandardOutput.connect(self._read_stdout)
        proc.readyReadStandardError.connect(self._read_stderr)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        self._proc = proc

        proc.setWorkingDirectory(str(cli.parent))
        proc.setProgram(str(cli))
        proc.setArguments(device.build_probe_arguments(port))
        self.log.emit(f"$ {cli} --port {port} fw\n")
        proc.start()
        self._timer.start(PROBE_TIMEOUT_MS)

    def cancel(self) -> None:
        self._timer.stop()
        if self._proc is not None:
            self._proc.kill()

    def shutdown(self, timeout_ms: int = 3000) -> None:
        """Synchronously stop the handshake child while closing the window."""
        self._timer.stop()
        proc = self._proc
        if proc is None:
            return
        proc.kill()
        proc.waitForFinished(timeout_ms)
        if self._proc is proc:
            self._proc = None
            proc.deleteLater()

    def _read_stdout(self) -> None:
        if self._proc is None:
            return
        text = self._out_decoder.decode(bytes(self._proc.readAllStandardOutput()))
        if text:
            self._stdout.append(text)
            self.log.emit(text)

    def _read_stderr(self) -> None:
        if self._proc is None:
            return
        text = self._err_decoder.decode(bytes(self._proc.readAllStandardError()))
        if text:
            self._stderr.append(text)
            self.log.emit(text)

    def _on_timeout(self) -> None:
        if self._proc is None:
            return
        self._timed_out = True
        self.log.emit("\n[检测超时] 终止握手进程\n")
        self._proc.kill()

    def _on_error(self, error) -> None:
        if error != FAILED_TO_START or self._done:
            return
        self._done = True
        self._timer.stop()
        proc = self._proc
        self._proc = None
        if proc is not None:
            proc.deleteLater()
        result = device.ProbeResult(
            False, "", None, "无法启动 litearm-cpp（请检查工具目录）"
        )
        self.finished.emit(ProbeOutcome(result, False, ""))

    def _on_finished(self, exit_code: int, exit_status) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        proc = self._proc
        self._proc = None

        if proc is not None:
            remaining_out = bytes(proc.readAllStandardOutput())
            remaining_err = bytes(proc.readAllStandardError())
            if remaining_out:
                self._stdout.append(self._out_decoder.decode(remaining_out))
            if remaining_err:
                self._stderr.append(self._err_decoder.decode(remaining_err))

        tail_out = self._out_decoder.decode(b"", final=True)
        tail_err = self._err_decoder.decode(b"", final=True)
        if tail_out:
            self._stdout.append(tail_out)
            self.log.emit(tail_out)
        if tail_err:
            self._stderr.append(tail_err)
            self.log.emit(tail_err)

        stdout = "".join(self._stdout)
        stderr = "".join(self._stderr)
        if self._timed_out:
            result = device.ProbeResult(False, "", None, "检测超时（设备无响应）")
        else:
            code = exit_code if exit_status == NORMAL_EXIT else -1
            result = device.parse_probe_output(stdout, code, stderr)

        if proc is not None:
            proc.deleteLater()
        self.finished.emit(ProbeOutcome(result, self._timed_out, stdout + stderr))


class IdentifyWorker(QObject):
    """Runs ``10_identify --go`` and locates the produced SN YAML."""

    log = pyqtSignal(str)
    finished = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._started = 0.0
        self._cancelled = False
        self._done = False
        self._log_parts: list[str] = []
        self._log_len = 0
        self._decoder = make_stream_decoder()
        self._output_dir = Path(".")
        self._kill_timer = QTimer(self)
        self._kill_timer.setSingleShot(True)
        self._kill_timer.timeout.connect(self._force_kill)

    @property
    def running(self) -> bool:
        return self._proc is not None

    def start(
        self, identify_bin: Path, arguments: list[str], output_dir: Path
    ) -> None:
        if self._proc is not None:
            return
        self._started = time.monotonic()
        self._cancelled = False
        self._done = False
        self._log_parts = []
        self._log_len = 0
        self._decoder = make_stream_decoder()
        self._output_dir = output_dir

        program = str(identify_bin)
        args = list(arguments)
        # Force line buffering so progress reaches the GUI while running.
        stdbuf = shutil.which("stdbuf") if os.name != "nt" else None
        if stdbuf:
            args = ["-oL", "-eL", program, *args]
            program = stdbuf

        proc = QProcess(self)
        proc.setProcessChannelMode(MERGED_CHANNELS)
        proc.readyReadStandardOutput.connect(self._read_output)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        self._proc = proc

        proc.setWorkingDirectory(str(identify_bin.parent))
        proc.setProgram(program)
        proc.setArguments(args)
        self._append_log(f"$ {identify_bin} {' '.join(arguments)}\n")
        proc.start()

    def cancel(self) -> None:
        if self._proc is None:
            return
        self._cancelled = True
        self._append_log("\n[已请求停止] 正在终止辨识进程…\n")
        self._proc.terminate()
        self._kill_timer.start(TERMINATE_GRACE_MS)

    def shutdown(self, timeout_ms: int = TERMINATE_GRACE_MS) -> None:
        """Stop the child synchronously; used from ``closeEvent``."""
        self._kill_timer.stop()
        proc = self._proc
        if proc is None:
            return
        self._cancelled = True
        proc.terminate()
        if not proc.waitForFinished(timeout_ms):
            proc.kill()
            proc.waitForFinished(timeout_ms)
        if self._proc is proc:
            self._proc = None
            proc.deleteLater()

    def _force_kill(self) -> None:
        if self._proc is not None:
            self._proc.kill()

    def _read_output(self) -> None:
        if self._proc is None:
            return
        text = self._decoder.decode(bytes(self._proc.readAllStandardOutput()))
        if text:
            self._append_log(text)

    def _append_log(self, text: str) -> None:
        self._log_parts.append(text)
        self._log_len += len(text)
        if self._log_len > MAX_LOG_CHARS:
            joined = "".join(self._log_parts)[-MAX_LOG_CHARS:]
            self._log_parts = [joined]
            self._log_len = len(joined)
        self.log.emit(text)

    def _on_error(self, error) -> None:
        if error != FAILED_TO_START or self._done:
            return
        self._done = True
        proc = self._proc
        self._proc = None
        if proc is not None:
            proc.deleteLater()
        self._emit_outcome(
            success=False,
            exit_code=None,
            yaml_path=None,
            message="无法启动 10_identify（请检查工具目录与执行权限）",
        )

    def _on_finished(self, exit_code: int, exit_status) -> None:
        if self._done:
            return
        self._done = True
        self._kill_timer.stop()
        proc = self._proc
        self._proc = None

        if proc is not None:
            remaining = bytes(proc.readAllStandardOutput())
            if remaining:
                self._append_log(self._decoder.decode(remaining))

        tail = self._decoder.decode(b"", final=True)
        if tail:
            self._append_log(tail)

        code = exit_code if exit_status == NORMAL_EXIT else None
        yaml_path = output.find_result_yaml(self._output_dir) if code == 0 else None

        if self._cancelled:
            success, message = False, "已取消"
        elif code is None:
            success, message = False, "辨识进程异常退出"
        elif code in (126, 127):
            success, message = False, (
                f"无法执行 10_identify（退出码 {code}）：请检查文件是否可执行、"
                "工具目录是否正确"
            )
        elif code != 0:
            success, message = False, f"辨识失败（退出码 {code}）"
        elif yaml_path is None:
            success, message = False, "辨识结束但未找到 SN_*.yaml 输出"
        else:
            success, message = True, f"辨识完成：{yaml_path.name}"

        if proc is not None:
            proc.deleteLater()
        self._emit_outcome(success, code, yaml_path, message)

    def _emit_outcome(
        self,
        success: bool,
        exit_code: Optional[int],
        yaml_path: Optional[Path],
        message: str,
    ) -> None:
        outcome = IdentifyOutcome(
            success=success,
            cancelled=self._cancelled,
            exit_code=exit_code,
            yaml_path=yaml_path,
            message=message,
            elapsed_s=time.monotonic() - self._started,
            output_dir=self._output_dir,
            log_text="".join(self._log_parts),
        )
        self.finished.emit(outcome)


@dataclass(frozen=True)
class EnableOutcome:
    success: bool
    cancelled: bool
    exit_code: Optional[int]
    message: str
    log_text: str
    timed_out: bool = False
    action: str = "enable"


class EnableWorker(QObject):
    """Runs ``litearm-cpp --port PORT {reset|enable}`` during preparation."""

    log = pyqtSignal(str)
    finished = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._parts: list[str] = []
        self._log_len = 0
        self._decoder = make_stream_decoder()
        self._cancelled = False
        self._timed_out = False
        self._done = False
        self._action = "enable"

    @property
    def running(self) -> bool:
        return self._proc is not None

    def start(self, cli: Path, port: str, action: str = "enable") -> None:
        if self._proc is not None:
            return
        self._parts = []
        self._log_len = 0
        self._decoder = make_stream_decoder()
        self._cancelled = False
        self._timed_out = False
        self._done = False
        self._action = action

        proc = QProcess(self)
        proc.setProcessChannelMode(MERGED_CHANNELS)
        proc.readyReadStandardOutput.connect(self._read_output)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        self._proc = proc

        proc.setWorkingDirectory(str(cli.parent))
        proc.setProgram(str(cli))
        proc.setArguments(["--port", port, action])
        self._append_log(f"$ {cli} --port {port} {action}\n")
        proc.start()
        self._timer.start(ENABLE_TIMEOUT_MS)

    def cancel(self) -> None:
        self._timer.stop()
        if self._proc is not None:
            self._cancelled = True
            label = "复位" if self._action == "reset" else "使能"
            self._append_log(f"\n[已请求停止] 正在终止{label}…\n")
            self._proc.kill()

    def shutdown(self, timeout_ms: int = TERMINATE_GRACE_MS) -> None:
        self._timer.stop()
        proc = self._proc
        if proc is None:
            return
        self._cancelled = True
        proc.kill()
        proc.waitForFinished(timeout_ms)
        if self._proc is proc:
            self._proc = None
            proc.deleteLater()

    def _read_output(self) -> None:
        if self._proc is None:
            return
        text = self._decoder.decode(bytes(self._proc.readAllStandardOutput()))
        if text:
            self._append_log(text)

    def _append_log(self, text: str) -> None:
        self._parts.append(text)
        self._log_len += len(text)
        if self._log_len > MAX_LOG_CHARS:
            joined = "".join(self._parts)[-MAX_LOG_CHARS:]
            self._parts = [joined]
            self._log_len = len(joined)
        self.log.emit(text)

    def _on_timeout(self) -> None:
        if self._proc is None:
            return
        self._timed_out = True
        label = "复位" if self._action == "reset" else "使能"
        self._append_log(f"\n[{label}超时] 终止子进程\n")
        self._proc.kill()

    def _on_error(self, error) -> None:
        if error != FAILED_TO_START or self._done:
            return
        self._done = True
        self._timer.stop()
        proc = self._proc
        self._proc = None
        if proc is not None:
            proc.deleteLater()
        self._emit(False, None, "无法启动 litearm-cpp（请检查工具目录）")

    def _on_finished(self, exit_code: int, exit_status) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        proc = self._proc
        self._proc = None

        if proc is not None:
            remaining = bytes(proc.readAllStandardOutput())
            if remaining:
                self._append_log(self._decoder.decode(remaining))
        tail = self._decoder.decode(b"", final=True)
        if tail:
            self._append_log(tail)

        code = exit_code if exit_status == NORMAL_EXIT else None
        label = "复位" if self._action == "reset" else "使能"
        if self._cancelled:
            success, message = False, f"{label}已取消"
        elif self._timed_out:
            success, message = False, f"{label}超时（设备无响应）"
        elif code == 0:
            success = True
            message = "复位完成" if self._action == "reset" else "机械臂已使能"
        elif code is None:
            success, message = False, f"{label}进程异常退出"
        else:
            success, message = False, f"{label}失败（退出码 {code}）"

        if proc is not None:
            proc.deleteLater()
        self._emit(success, code, message)

    def _emit(self, success: bool, exit_code: Optional[int], message: str) -> None:
        self.finished.emit(
            EnableOutcome(
                success=success,
                cancelled=self._cancelled,
                exit_code=exit_code,
                message=message,
                log_text="".join(self._parts),
                timed_out=self._timed_out,
                action=self._action,
            )
        )


@dataclass(frozen=True)
class BuildOutcome:
    success: bool
    cancelled: bool
    exit_code: Optional[int]
    message: str
    elapsed_s: float
    log_text: str


class BuildWorker(QObject):
    """Runs ``scripts/build_sdk.py`` with the GUI's Python interpreter."""

    log = pyqtSignal(str)
    finished = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._started = 0.0
        self._cancelled = False
        self._done = False
        self._log_parts: list[str] = []
        self._log_len = 0
        self._decoder = make_stream_decoder()
        self._kill_timer = QTimer(self)
        self._kill_timer.setSingleShot(True)
        self._kill_timer.timeout.connect(self._force_kill)

    @property
    def running(self) -> bool:
        return self._proc is not None

    def start(self, script: Path, work_dir: Path) -> None:
        if self._proc is not None:
            return
        self._started = time.monotonic()
        self._cancelled = False
        self._done = False
        self._log_parts = []
        self._log_len = 0
        self._decoder = make_stream_decoder()

        proc = QProcess(self)
        proc.setProcessChannelMode(MERGED_CHANNELS)
        proc.readyReadStandardOutput.connect(self._read_output)
        proc.errorOccurred.connect(self._on_error)
        proc.finished.connect(self._on_finished)
        self._proc = proc

        proc.setWorkingDirectory(str(work_dir))
        proc.setProgram(sys.executable)
        proc.setArguments(["-u", str(script)])
        self._append_log(f"$ {sys.executable} -u {script}\n")
        proc.start()

    def cancel(self) -> None:
        if self._proc is None:
            return
        self._cancelled = True
        self._append_log("\n[已请求停止] 正在终止构建…\n")
        self._proc.terminate()
        self._kill_timer.start(TERMINATE_GRACE_MS)

    def shutdown(self, timeout_ms: int = TERMINATE_GRACE_MS) -> None:
        self._kill_timer.stop()
        proc = self._proc
        if proc is None:
            return
        self._cancelled = True
        proc.terminate()
        if not proc.waitForFinished(timeout_ms):
            proc.kill()
            proc.waitForFinished(timeout_ms)
        if self._proc is proc:
            self._proc = None
            proc.deleteLater()

    def _force_kill(self) -> None:
        if self._proc is not None:
            self._proc.kill()

    def _read_output(self) -> None:
        if self._proc is None:
            return
        text = self._decoder.decode(bytes(self._proc.readAllStandardOutput()))
        if text:
            self._append_log(text)

    def _append_log(self, text: str) -> None:
        self._log_parts.append(text)
        self._log_len += len(text)
        if self._log_len > MAX_LOG_CHARS:
            joined = "".join(self._log_parts)[-MAX_LOG_CHARS:]
            self._log_parts = [joined]
            self._log_len = len(joined)
        self.log.emit(text)

    def _on_error(self, error) -> None:
        if error != FAILED_TO_START or self._done:
            return
        self._done = True
        proc = self._proc
        self._proc = None
        if proc is not None:
            proc.deleteLater()
        self._emit_outcome(False, None, "无法启动构建脚本")

    def _on_finished(self, exit_code: int, exit_status) -> None:
        if self._done:
            return
        self._done = True
        self._kill_timer.stop()
        proc = self._proc
        self._proc = None

        if proc is not None:
            remaining = bytes(proc.readAllStandardOutput())
            if remaining:
                self._append_log(self._decoder.decode(remaining))

        tail = self._decoder.decode(b"", final=True)
        if tail:
            self._append_log(tail)

        code = exit_code if exit_status == NORMAL_EXIT else None
        if self._cancelled:
            success, message = False, "构建已取消"
        elif code == 0:
            success, message = True, "构建完成"
        elif code is None:
            success, message = False, "构建进程异常退出"
        else:
            success, message = False, f"构建失败（退出码 {code}）"

        if proc is not None:
            proc.deleteLater()
        self._emit_outcome(success, code, message)

    def _emit_outcome(
        self, success: bool, exit_code: Optional[int], message: str
    ) -> None:
        self.finished.emit(
            BuildOutcome(
                success=success,
                cancelled=self._cancelled,
                exit_code=exit_code,
                message=message,
                elapsed_s=time.monotonic() - self._started,
                log_text="".join(self._log_parts),
            )
        )
