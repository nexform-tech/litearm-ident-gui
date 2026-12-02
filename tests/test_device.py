"""Unit tests for litearm_ident_gui.device."""

from __future__ import annotations

import unittest

from litearm_ident_gui import device


class FirmwareParseTest(unittest.TestCase):
    def test_valid_7j_firmware(self):
        self.assertTrue(device.is_litearm_firmware("Litearm1.8.0-7J"))
        self.assertEqual(device.parse_firmware_version("Litearm1.8.0-7J"), (1, 8, 0, "7J"))

    def test_valid_1j_firmware(self):
        self.assertEqual(device.parse_firmware_version("Litearm1.5.2-1J"), (1, 5, 2, "1J"))

    def test_valid_7j_test_firmware(self):
        self.assertTrue(device.is_litearm_firmware("Litearm1.12.3-7J-T"))
        self.assertEqual(
            device.parse_firmware_version("Litearm1.12.3-7J-T"), (1, 12, 3, "7J")
        )

    def test_rejects_other_devices(self):
        for name in ("", "Arduino", "Litearm", "Litearm1.8", "litearm1.8.0-7J"):
            self.assertFalse(device.is_litearm_firmware(name), name)


class ProbeOutputTest(unittest.TestCase):
    def test_success(self):
        result = device.parse_probe_output(
            "firmware: Litearm1.8.0-7J | n = 7\n", 0
        )
        self.assertTrue(result.is_litearm)
        self.assertEqual(result.firmware, "Litearm1.8.0-7J")
        self.assertEqual(result.joints, 7)
        self.assertIn("7J", result.detail)

    def test_success_with_test_suffix(self):
        result = device.parse_probe_output(
            "firmware: Litearm1.12.3-7J-T | n = 7\n", 0
        )
        self.assertTrue(result.is_litearm)
        self.assertEqual(result.firmware, "Litearm1.12.3-7J-T")
        self.assertEqual(result.joints, 7)

    def test_not_litearm_on_nonzero_exit(self):
        result = device.parse_probe_output(
            "", 1, "litearm-cpp: 未找到 STM32 CDC (VID:PID 1d50:606f), 请显式指定 port\n"
        )
        self.assertFalse(result.is_litearm)
        self.assertIn("不是 litearm-stm32", result.detail)

    def test_not_litearm_when_no_version(self):
        result = device.parse_probe_output("hello\n", 0)
        self.assertFalse(result.is_litearm)

    def test_arguments_contain_port_action(self):
        arguments = device.build_probe_arguments("/dev/ttyACM0")
        self.assertEqual(arguments, ["--port", "/dev/ttyACM0", "fw"])

    def test_classifies_old_firmware(self):
        result = device.parse_probe_output(
            "", 1, "litearm-cpp: 固件版本 1.4.0 过旧，需要 >= 1.5.0\n"
        )
        self.assertFalse(result.is_litearm)
        self.assertIn("固件版本", result.detail)

    def test_classifies_busy_port(self):
        result = device.parse_probe_output(
            "", 1, "litearm-cpp: 串口 /dev/ttyACM0 已被占用 (flock 失败)\n"
        )
        self.assertIn("串口已被占用", result.detail)

    def test_classifies_open_failure(self):
        result = device.parse_probe_output(
            "", 1, "litearm-cpp: 打开串口 /dev/ttyACM9 失败: No such file or directory\n"
        )
        self.assertIn("无法打开串口", result.detail)

    def test_classifies_no_response(self):
        result = device.parse_probe_output(
            "", 1, "litearm-cpp: get_firmware 无应答(超时 1.500000s)\n"
        )
        self.assertIn("设备无应答", result.detail)


class PortLabelTest(unittest.TestCase):
    def test_vid_pid_hint_and_label(self):
        port = device.SerialPort(
            device="/dev/ttyACM0",
            description="LiteArm CDC",
            vid=device.LITEARM_VID,
            pid=device.LITEARM_PID,
        )
        self.assertTrue(port.is_litearm_hint)
        self.assertIn("LiteArm CDC", port.label())

    def test_label_uses_device_name(self):
        port = device.SerialPort(
            device="COM41", description="STM32 Virtual ComPort"
        )
        self.assertEqual(port.label(), "STM32 Virtual ComPort (COM41)")

    def test_label_does_not_duplicate_path(self):
        port = device.SerialPort(
            device="COM41", description="USB 串行设备 (COM41)"
        )
        self.assertEqual(port.label(), "USB 串行设备 (COM41)")

    def test_label_does_not_duplicate_basename(self):
        port = device.SerialPort(device="/dev/ttyS0", description="ttyS0")
        self.assertEqual(port.label(), "ttyS0")

    def test_other_device_not_hinted(self):
        port = device.SerialPort(device="/dev/ttyUSB0", vid=0x0403, pid=0x6001)
        self.assertFalse(port.is_litearm_hint)

    def test_scan_returns_tuple(self):
        scan = device.list_serial_ports()
        self.assertIsInstance(scan.ports, tuple)
        self.assertIsInstance(scan.note, str)


if __name__ == "__main__":
    unittest.main()
