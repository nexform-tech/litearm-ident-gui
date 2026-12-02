"""Serial-port enumeration and LiteArm identity checks.

Qt-free on purpose. ``pyserial`` is used when installed; a small /dev glob
fallback keeps the port list usable on Linux even without it.
"""

from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass
from typing import Optional

# USB CDC identity of the litearm-stm32 firmware (see litearm-cpp transport).
LITEARM_VID = 0x1D50
LITEARM_PID = 0x606F

FIRMWARE_PREFIX = "Litearm"
_FIRMWARE_RE = re.compile(r"firmware:\s*(\S+)")
_JOINTS_RE = re.compile(r"\bn\s*=\s*(\d+)")
# Litearm<major>.<minor>.<patch>-<7J|1J>[-T]
_FIRMWARE_VERSION_RE = re.compile(
    r"^Litearm(\d+)\.(\d+)\.(\d+)-(7J|1J)(?:-T)?$"
)


@dataclass(frozen=True)
class SerialPort:
    """One serial port as reported by the OS (or pyserial)."""

    device: str
    description: str = ""
    hwid: str = ""
    vid: Optional[int] = None
    pid: Optional[int] = None
    manufacturer: str = ""

    @property
    def is_litearm_hint(self) -> bool:
        """VID:PID matches the litearm-stm32 USB CDC interface."""
        return self.vid == LITEARM_VID and self.pid == LITEARM_PID

    def label(self) -> str:
        """Friendly name for the port combo: device description + port path."""
        name = self.description.strip()
        if not name or name.lower() == "n/a":
            return self.device
        if self.device in name or name == os.path.basename(self.device):
            return name
        return f"{name} ({self.device})"


@dataclass(frozen=True)
class ProbeResult:
    """Outcome of an active ``litearm-cpp fw`` handshake."""

    is_litearm: bool
    firmware: str = ""
    joints: Optional[int] = None
    detail: str = ""


@dataclass(frozen=True)
class PortScan:
    ports: tuple[SerialPort, ...]
    note: str = ""


def _pyserial_ports() -> Optional[list[SerialPort]]:
    try:
        from serial.tools import list_ports  # type: ignore
    except ImportError:
        return None
    ports: list[SerialPort] = []
    for info in list_ports.comports():
        ports.append(
            SerialPort(
                device=str(info.device),
                description=str(getattr(info, "description", "") or ""),
                hwid=str(getattr(info, "hwid", "") or ""),
                vid=getattr(info, "vid", None),
                pid=getattr(info, "pid", None),
                manufacturer=str(getattr(info, "manufacturer", "") or ""),
            )
        )
    return ports


def _fallback_ports() -> list[SerialPort]:
    patterns: list[str]
    if os.name == "nt":
        return []
    if os.uname().sysname == "Darwin":
        patterns = ["/dev/cu.usbmodem*", "/dev/cu.usbserial*"]
    else:
        patterns = ["/dev/ttyACM*", "/dev/ttyUSB*", "/dev/ttyTHS*"]
    devices: list[str] = []
    for pattern in patterns:
        devices.extend(glob.glob(pattern))
    return [SerialPort(device=path) for path in sorted(set(devices))]


def list_serial_ports() -> PortScan:
    """Enumerate ports, preferring pyserial and falling back to /dev globs."""
    ports = _pyserial_ports()
    if ports is None:
        ports = _fallback_ports()
        note = (
            "未安装 pyserial，串口列表来自 /dev 通配；"
            "无法读取 VID:PID，请点击“检测设备”做握手识别。"
        )
        if os.name == "nt":
            note = "未安装 pyserial，无法枚举 COM 口；请先 pip install pyserial。"
    else:
        note = ""

    ports.sort(key=lambda item: (not item.is_litearm_hint, item.device.lower()))
    return PortScan(tuple(ports), note)


def build_probe_arguments(port: str) -> list[str]:
    """Arguments for the authoritative ``litearm-cpp --port P fw`` handshake."""
    return ["--port", port, "fw"]


def parse_firmware_version(firmware: str) -> Optional[tuple[int, int, int, str]]:
    """Parse ``Litearm1.8.0-7J`` into ``(major, minor, patch, variant)``."""
    match = _FIRMWARE_VERSION_RE.match(firmware.strip())
    if not match:
        return None
    major, minor, patch, variant = match.groups()
    return int(major), int(minor), int(patch), variant


def is_litearm_firmware(firmware: str) -> bool:
    """True when the string is a valid litearm-stm32 firmware identifier."""
    return bool(firmware.startswith(FIRMWARE_PREFIX) and parse_firmware_version(firmware))


def parse_probe_output(stdout: str, returncode: int, stderr: str = "") -> ProbeResult:
    """Interpret the output of ``litearm-cpp --port PORT fw``.

    Success requires exit code 0 and a ``firmware: Litearm...`` line; a
    matching VID:PID alone is only a hint, never proof.
    """
    firmware = ""
    match = _FIRMWARE_RE.search(stdout)
    if match:
        firmware = match.group(1).strip()

    joints: Optional[int] = None
    joint_match = _JOINTS_RE.search(stdout)
    if joint_match:
        joints = int(joint_match.group(1))

    if returncode == 0 and is_litearm_firmware(firmware):
        variant = parse_firmware_version(firmware)
        detail = firmware
        if variant:
            detail = f"{firmware}（{variant[3]}，{joints} 关节）" if joints else firmware
        return ProbeResult(True, firmware, joints, detail)

    if returncode != 0:
        lines = [line.strip() for line in (stderr or stdout).splitlines() if line.strip()]
        reason = lines[-1] if lines else f"退出码 {returncode}"
        lowered = reason.lower()
        if "未找到 STM32 CDC" in reason or "未找到" in reason:
            reason = "不是 litearm-stm32（握手失败）"
        elif "过旧" in reason or "版本" in reason or "version" in lowered:
            reason = f"固件版本不满足要求（需要 Litearm >= 1.5.0）：{reason}"
        elif (
            "打开串口" in reason
            or "permission" in lowered
            or "access" in lowered
            or "no such file" in lowered
        ):
            reason = f"无法打开串口（权限或设备不存在）：{reason}"
        elif "占用" in reason or "flock" in lowered or "busy" in lowered:
            reason = f"串口已被占用：{reason}"
        elif "无应答" in reason or "超时" in reason or "timeout" in lowered:
            reason = f"设备无应答：{reason}"
        else:
            reason = f"握手失败：{reason}"
        return ProbeResult(False, firmware, joints, reason)

    return ProbeResult(
        False,
        firmware,
        joints,
        "不是 litearm-stm32（未返回 Litearm 固件版本）",
    )
