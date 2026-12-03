"""Offscreen GUI smoke and QProcess integration tests.

These run without hardware: fake executables emulate the LiteArm handshake
and the 10_identify YAML output.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from litearm_ident_gui.qt_compat import QtCore, QtWidgets

    HAS_QT = True
except ImportError:  # pragma: no cover
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PyQt6/PyQt5 未安装")
class GuiSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_defaults_and_round_minimum(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(config.AppConfig(), Path(tmp) / "config.json")
            try:
                self.assertIn("LiteArm", window.windowTitle())
                self.assertEqual(window.cycles_spin.minimum(), 3)
                self.assertEqual(window.cycles_spin.value(), config.DEFAULT_CYCLES)
                self.assertEqual(window.cycles_spin.value(), 4)
                self.assertTrue(window.full_inertia_check.isChecked())
                self.assertEqual(window.cycles_spin.maximum(), config.MAX_CYCLES)
                self.assertFalse(window.start_button.isEnabled())
                self.assertFalse(window.save_as_button.isEnabled())
                self.assertFalse(window.home_first_check.isChecked())
                self.assertEqual(window.state_label.text(), "空闲")
            finally:
                window.deleteLater()

    def test_startup_preserves_saved_settings(self) -> None:
        """Applying cycles must not blank the other persisted fields."""
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            saved = config.AppConfig(
                bin_dir="",
                last_port="/dev/ttyACM9",
                last_output="/tmp/result.yaml",
                sn_template="/tmp/SN.yaml",
                cycles=5,
            )
            saved.save(config_path)
            loaded = config.AppConfig.load(config_path)

            window = MainWindow(loaded, config_path)
            try:
                self.assertEqual(window.cycles_spin.value(), 5)
                self.assertEqual(window.port_combo.currentText(), "/dev/ttyACM9")
                self.assertEqual(window.output_edit.text(), "/tmp/result.yaml")
                self.assertEqual(window.sn_edit.text(), "/tmp/SN.yaml")
                on_disk = json.loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual(on_disk["cycles"], 5)
                self.assertEqual(on_disk["last_output"], "/tmp/result.yaml")
                self.assertEqual(on_disk["sn_template"], "/tmp/SN.yaml")
                self.assertEqual(on_disk["last_port"], "/dev/ttyACM9")
            finally:
                window.deleteLater()

    def test_serial_combo_shows_device_name(self) -> None:
        from litearm_ident_gui import config, device
        from litearm_ident_gui.main_window import MainWindow

        port = device.SerialPort(
            device="COM41",
            description="STM32 Virtual ComPort",
            vid=device.LITEARM_VID,
            pid=device.LITEARM_PID,
        )
        scan = device.PortScan((port,), "")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                device, "list_serial_ports", return_value=scan
            ):
                window = MainWindow(
                    config.AppConfig(), Path(tmp) / "config.json"
                )
            try:
                self.assertEqual(
                    window.port_combo.currentText(),
                    "STM32 Virtual ComPort (COM41)",
                )
                selected = window._current_port()
                self.assertIsNotNone(selected)
                self.assertEqual(selected.device, "COM41")
            finally:
                window.deleteLater()

    def test_explicit_tool_dir_is_stored_relative(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(config.AppConfig(), Path(tmp) / "config.json")
            try:
                target = config.APP_DIR / "sdk" / "litearm-cpp" / "build"
                window._tool_dir_explicit = True
                window.tool_edit.setText(str(target))
                window._save_config()
                stored = window._config.bin_dir
                self.assertFalse(os.path.isabs(stored), stored)
                self.assertIn("sdk", stored)
            finally:
                window.deleteLater()

    def test_auto_tool_dir_is_not_persisted(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(config.AppConfig(), Path(tmp) / "config.json")
            try:
                window._tool_dir_explicit = False
                window.tool_edit.setText(str(config.APP_DIR / "sdk" / "build"))
                window._save_config()
                self.assertEqual(window._config.bin_dir, "")
            finally:
                window.deleteLater()

    def test_port_change_resets_ready_state(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(
                config.AppConfig(), Path(tmp) / "config.json"
            )
            try:
                window._set_state("done")
                window._verified_port = "PORT_A"
                window.port_combo.setEditText("PORT_B")
                self.assertEqual(window.state_label.text(), "空闲")
            finally:
                window.deleteLater()

    def test_cleanup_keeps_temp_result(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tempdir = root / "temp"
            tempdir.mkdir()
            result = tempdir / "SN_x.yaml"
            result.write_text("x", encoding="utf-8")
            window = MainWindow(config.AppConfig(), root / "config.json")
            try:
                window._last_output_dir = tempdir
                window._last_result = result
                window._cleanup_output_dir()
                self.assertTrue(tempdir.exists())

                outside = root / "outside.yaml"
                outside.write_text("x", encoding="utf-8")
                window._last_result = outside
                window._cleanup_output_dir()
                self.assertFalse(tempdir.exists())
            finally:
                window.deleteLater()

    def test_spinbox_rejects_below_three(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(
                config.AppConfig(cycles=3), Path(tmp) / "config.json"
            )
            try:
                window.cycles_spin.setValue(1)
                self.assertEqual(window.cycles_spin.value(), 3)
                window.cycles_spin.setValue(7)
                self.assertEqual(window.cycles_spin.value(), 7)

                # Text typed into the editor is normalised on commit too:
                # out-of-range text is rejected (Qt restores the last valid
                # value), so the effective value can never fall below 3.
                window.cycles_spin.lineEdit().setText("1")
                window._normalize_cycles()
                self.assertGreaterEqual(window.cycles_spin.value(), 3)
                self.assertNotEqual(
                    window.cycles_spin.lineEdit().text().strip(), "1"
                )
            finally:
                window.deleteLater()


def _wait_for(signal, timeout_ms: int = 10_000):
    loop = QtCore.QEventLoop()
    box: dict = {}

    def capture(value) -> None:
        box["value"] = value
        loop.quit()

    signal.connect(capture)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    signal.disconnect(capture)
    return box.get("value")


@unittest.skipUnless(HAS_QT, "PyQt6/PyQt5 未安装")
@unittest.skipIf(os.name == "nt", "fake executables use a POSIX shebang")
class WorkerIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _script(self, directory: Path, body: str) -> Path:
        path = directory / "fake_tool"
        path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return path

    def test_identify_worker_finds_yaml(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            tool = self._script(
                root,
                """
                import pathlib, sys
                out = pathlib.Path(sys.argv[sys.argv.index("--output") + 1])
                out.mkdir(parents=True, exist_ok=True)
                (out / "SN_20261201_120000.yaml").write_text("phi: []\\n")
                print("firmware: Litearm1.8.0-7J | n = 7")
                print("solve done")
                """,
            )
            worker = IdentifyWorker()
            worker.start(tool, ["--output", str(out)], out)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome, "辨识 Worker 未在超时前结束")
            self.assertTrue(outcome.success, outcome.message)
            self.assertIsNotNone(outcome.yaml_path)
            self.assertEqual(outcome.yaml_path.name, "SN_20261201_120000.yaml")

    def test_identify_worker_reports_failure(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            tool = self._script(
                root,
                """
                import sys
                print("capture aborted", file=sys.stderr)
                raise SystemExit(2)
                """,
            )
            worker = IdentifyWorker()
            worker.start(tool, ["--output", str(out)], out)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertEqual(outcome.exit_code, 2)

    def test_probe_worker_accepts_litearm(self) -> None:
        from litearm_ident_gui.runner import ProbeWorker

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(
                Path(tmp),
                """
                print("firmware: Litearm1.8.0-7J | n = 7")
                """,
            )
            worker = ProbeWorker()
            worker.start(tool, "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.result.is_litearm)
            self.assertEqual(outcome.result.joints, 7)

    def test_probe_worker_rejects_other_device(self) -> None:
        from litearm_ident_gui.runner import ProbeWorker

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(
                Path(tmp),
                """
                import sys
                print("litearm-cpp: 未找到 STM32 CDC, 请显式指定 port", file=sys.stderr)
                raise SystemExit(1)
                """,
            )
            worker = ProbeWorker()
            worker.start(tool, "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.result.is_litearm)


if __name__ == "__main__":
    unittest.main()
