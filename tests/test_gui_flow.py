"""End-to-end GUI flows with fake LiteArm tools (no hardware).

Covers the happy path, auto-export without overwriting, start gating,
detection failure, identification failure, cancellation and save-as.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from litearm_ident_gui.qt_compat import YES, QtWidgets

    HAS_QT = True
except ImportError:  # pragma: no cover
    HAS_QT = False

SUCCESS_IDENTIFY = """
    import json, pathlib, sys
    args = sys.argv[1:]
    pathlib.Path({argv_log!r}).write_text(json.dumps(args), encoding="utf-8")
    out = pathlib.Path(args[args.index("--output") + 1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "SN_20261201_120000.yaml").write_text("phi: []\\n")
    print("capturing segment 1/2 ...")
    print("wrote", out / "SN_20261201_120000.yaml")
"""


def _executable(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _pump(app, predicate, timeout_s: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAS_QT, "PyQt6/PyQt5 未安装")
@unittest.skipIf(os.name == "nt", "fake executables use a POSIX shebang")
class GuiEndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self) -> None:
        # Modal dialogs would block the headless test; auto-accept them.
        self._warning = QtWidgets.QMessageBox.warning
        self._information = QtWidgets.QMessageBox.information
        self._critical = QtWidgets.QMessageBox.critical
        self._question = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: YES)
        QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: YES)
        QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: YES)
        QtWidgets.QMessageBox.critical = staticmethod(lambda *a, **k: YES)

    def tearDown(self) -> None:
        QtWidgets.QMessageBox.warning = self._warning
        QtWidgets.QMessageBox.information = self._information
        QtWidgets.QMessageBox.critical = self._critical
        QtWidgets.QMessageBox.question = self._question

    # ------------------------------------------------------------- helpers
    def _tools(
        self,
        root: Path,
        identify_body: str,
        cli_body: str = 'print("firmware: Litearm1.8.0-7J | n = 7")',
    ) -> Path:
        bindir = root / "build"
        bindir.mkdir()
        _executable(bindir, "litearm-cpp", cli_body)
        _executable(bindir, "10_identify", identify_body)
        return bindir

    def _window(
        self,
        root: Path,
        bindir: Path,
        destination: str = "",
        cycles: int = 3,
    ):
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        cfg = config.AppConfig(
            bin_dir=str(bindir), cycles=cycles, last_output=destination
        )
        window = MainWindow(cfg, root / "config.json")
        window.port_combo.setEditText("FAKE")
        return window

    def _detect(self, window) -> None:
        window._on_detect()
        self.assertTrue(
            _pump(self.app, lambda: window._probe_worker is None),
            "设备握手未完成",
        )

    def _run_success(self, window) -> None:
        self._detect(window)
        self.assertTrue(window._device_verified, window.device_status.text())
        window._on_start()
        self.assertTrue(
            _pump(self.app, lambda: window.state_label.text() == "辨识完成"),
            f"未进入辨识完成状态：{window.state_label.text()}",
        )

    # --------------------------------------------------------------- tests
    def test_full_identification_flow(self) -> None:
        from litearm_ident_gui import config  # noqa: F401

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            argv_log = root / "argv.json"
            enable_log = root / "enable.log"
            actions_log = root / "actions.log"
            cli_body = f"""
                import pathlib, sys
                args = sys.argv[1:]
                action = (
                    "enable" if "enable" in args
                    else "reset" if "reset" in args
                    else "fw"
                )
                with pathlib.Path({str(actions_log)!r}).open("a") as handle:
                    handle.write(action + "\\n")
                if action == "enable":
                    pathlib.Path({str(enable_log)!r}).write_text(
                        "enabled", encoding="utf-8"
                    )
                    print("enabled")
                else:
                    print("firmware: Litearm1.8.0-7J | n = 7")
                """
            bindir = self._tools(
                root,
                SUCCESS_IDENTIFY.format(argv_log=str(argv_log)),
                cli_body=cli_body,
            )
            destination = root / "exported" / "arm.yaml"
            window = self._window(root, bindir, str(destination))
            try:
                self._run_success(window)
                self.assertTrue(destination.is_file())
                self.assertEqual(
                    destination.read_text(encoding="utf-8"), "phi: []\n"
                )
                self.assertTrue(
                    enable_log.is_file(), "开始辨识前没有调用 enable"
                )
                actions = actions_log.read_text(encoding="utf-8").split()
                self.assertEqual(actions[-2:], ["reset", "enable"])
                self.assertIn("fw", actions)

                argv = json.loads(argv_log.read_text(encoding="utf-8"))
                self.assertIn("--go", argv)
                self.assertEqual(argv[argv.index("--port") + 1], "FAKE")
                self.assertEqual(argv[argv.index("--cycles") + 1], "3")
                self.assertNotIn("--fixed-model", argv)
                self.assertTrue(window.save_as_button.isEnabled())
            finally:
                window.deleteLater()

    def test_reset_failure_aborts_before_enable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            enable_marker = root / "enabled.marker"
            cli_body = f"""
                import pathlib, sys
                args = sys.argv[1:]
                if "reset" in args:
                    print("litearm-cpp: reset rejected", file=sys.stderr)
                    raise SystemExit(1)
                if "enable" in args:
                    pathlib.Path({str(enable_marker)!r}).write_text("enabled")
                    print("enabled")
                else:
                    print("firmware: Litearm1.8.0-7J | n = 7")
                """
            bindir = self._tools(
                root,
                SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json")),
                cli_body=cli_body,
            )
            window = self._window(root, bindir, str(root / "never.yaml"))
            try:
                self._detect(window)
                self.assertTrue(window._device_verified)
                window._on_start()
                self.assertTrue(
                    _pump(
                        self.app,
                        lambda: window.state_label.text() == "空闲"
                        and "复位失败" in window.log_view.toPlainText(),
                        timeout_s=10,
                    ),
                    window.log_view.toPlainText(),
                )
                self.assertFalse(enable_marker.exists(), "复位失败后不应使能")
                self.assertFalse((root / "argv.json").exists())
                self.assertIsNone(window._pending_identify)
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def test_cancel_during_enable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cli_body = """
                import sys, time
                args = sys.argv[1:]
                if "enable" in args:
                    print("enabling...", flush=True)
                    time.sleep(30)
                else:
                    print("firmware: Litearm1.8.0-7J | n = 7")
                """
            bindir = self._tools(
                root,
                SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json")),
                cli_body=cli_body,
            )
            window = self._window(root, bindir, str(root / "never.yaml"))
            try:
                self._detect(window)
                self.assertTrue(window._device_verified)
                window._on_start()
                self.assertTrue(
                    _pump(
                        self.app,
                        lambda: "enabling..." in window.log_view.toPlainText(),
                        timeout_s=5,
                    )
                )
                window._on_stop()
                self.assertTrue(
                    _pump(
                        self.app,
                        lambda: window.state_label.text() == "空闲"
                        and "使能已取消" in window.log_view.toPlainText(),
                        timeout_s=10,
                    ),
                    window.log_view.toPlainText(),
                )
                self.assertIsNone(window._pending_identify)
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def test_home_first_checkbox_forwarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            argv_log = root / "argv.json"
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(argv_log))
            )
            window = self._window(root, bindir, str(root / "homed.yaml"))
            try:
                window.home_first_check.setChecked(True)
                self._run_success(window)
                argv = json.loads(argv_log.read_text(encoding="utf-8"))
                self.assertIn("--home-first", argv)
            finally:
                window.deleteLater()

    def test_enable_failure_aborts_identification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            argv_log = root / "argv.json"
            cli_body = """
                import sys
                args = sys.argv[1:]
                if "enable" in args:
                    print("litearm-cpp: enable rejected", file=sys.stderr)
                    raise SystemExit(1)
                print("firmware: Litearm1.8.0-7J | n = 7")
                """
            bindir = self._tools(
                root,
                SUCCESS_IDENTIFY.format(argv_log=str(argv_log)),
                cli_body=cli_body,
            )
            destination = root / "never.yaml"
            window = self._window(root, bindir, str(destination))
            try:
                self._detect(window)
                self.assertTrue(window._device_verified)
                window._on_start()
                self.assertTrue(
                    _pump(
                        self.app,
                        lambda: window.state_label.text() == "空闲"
                        and "使能失败" in window.log_view.toPlainText(),
                        timeout_s=10,
                    ),
                    window.log_view.toPlainText(),
                )
                self.assertFalse(destination.exists())
                self.assertFalse(argv_log.exists(), "使能失败后不应启动辨识")
                self.assertIsNone(window._pending_identify)
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def test_auto_export_does_not_overwrite(self) -> None:
        from litearm_ident_gui import config, output

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            default = root / "ident_result" / "SN_20261201_120000.yaml"
            window = self._window(root, bindir, destination="")
            try:
                with mock.patch.object(config, "APP_DIR", root), mock.patch.object(
                    output, "default_output_path", lambda app_dir, now=None: default
                ):
                    self._run_success(window)
                    self._run_success(window)
                first = root / "ident_result" / "SN_20261201_120000.yaml"
                second = root / "ident_result" / "SN_20261201_120000_2.yaml"
                self.assertTrue(first.is_file())
                self.assertTrue(second.is_file())
                self.assertEqual(first.read_text(encoding="utf-8"), "phi: []\n")
            finally:
                window.deleteLater()

    def test_start_requires_verified_device(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            window = self._window(root, bindir)
            try:
                window._on_start()
                self.assertEqual(window.state_label.text(), "空闲")
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def test_detection_failure_reports_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root,
                SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json")),
                cli_body=(
                    "import sys\n"
                    'print("litearm-cpp: 未找到 STM32 CDC (VID:PID 1d50:606f)", '
                    'file=sys.stderr)\n'
                    "raise SystemExit(1)"
                ),
            )
            window = self._window(root, bindir)
            try:
                self._detect(window)
                self.assertFalse(window._device_verified)
                self.assertIn("检测失败", window.device_status.text())
                self.assertIn("不是 litearm-stm32", window.device_status.text())
                self.assertFalse(window.start_button.isEnabled())
            finally:
                window.deleteLater()

    def test_auto_detect_keeps_verified_device(self) -> None:
        from litearm_ident_gui import config

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            window = self._window(root, bindir)
            try:
                self._detect(window)
                self.assertTrue(window._device_verified)
                with mock.patch.object(
                    config, "discover_tools", return_value=window._tools
                ):
                    window._on_auto_detect_tools()
                self.assertTrue(window._device_verified)
                self.assertIn("litearm-stm32", window.device_status.text())
                self.assertEqual(window.state_label.text(), "就绪")
            finally:
                window.deleteLater()

    def test_auto_detect_resets_when_toolchain_changes(self) -> None:
        from litearm_ident_gui import config

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            window = self._window(root, bindir)
            other = config.Toolchain(
                Path("/other"),
                Path("/other/10_identify"),
                Path("/other/litearm-cpp"),
            )
            try:
                self._detect(window)
                self.assertTrue(window._device_verified)
                with mock.patch.object(
                    config, "discover_tools", return_value=other
                ):
                    window._on_auto_detect_tools()
                self.assertFalse(window._device_verified)
                self.assertEqual(window.device_status.text(), "未检测")
                self.assertEqual(window.state_label.text(), "空闲")
            finally:
                window.deleteLater()

    def test_failed_identification_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root,
                "import sys\n"
                'print("capture aborted", file=sys.stderr)\n'
                "raise SystemExit(2)",
            )
            destination = root / "never.yaml"
            window = self._window(root, bindir, str(destination))
            try:
                self._detect(window)
                window._on_start()
                self.assertTrue(
                    _pump(self.app, lambda: window.state_label.text() == "辨识失败"),
                    window.state_label.text(),
                )
                self.assertFalse(destination.exists())
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def test_payload_failure_dialog_explains_the_cause(self) -> None:
        """The dialog names the cause and points at studio, not a raw tail."""
        from litearm_ident_gui import output

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root,
                "import sys\n"
                'print("capturing segment 1/2 ...")\n'
                'print("出错: capture_center: payload mass is non-zero; '
                'identification assumes an empty arm")\n'
                "raise SystemExit(1)",
            )
            calls = []
            QtWidgets.QMessageBox.critical = staticmethod(
                lambda *args, **kwargs: calls.append(args) or YES
            )
            window = self._window(root, bindir, str(root / "never.yaml"))
            try:
                with mock.patch.object(
                    output, "write_run_log", return_value=Path("/tmp/ident.log")
                ):
                    self._detect(window)
                    window._on_start()
                    self.assertTrue(
                        _pump(
                            self.app,
                            lambda: window.state_label.text() == "辨识失败",
                        ),
                        window.state_label.text(),
                    )
            finally:
                window.deleteLater()

            self.assertTrue(calls, "没有弹出失败说明")
            title, body = calls[-1][1], calls[-1][2]
            self.assertIn("末端负载", title)
            self.assertIn("litearm-studio", body)
            self.assertIn("怎么排查", body)
            self.assertIn("/tmp/ident.log", body)

    def test_cancel_identification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root,
                "import time\n"
                'print("capturing segment 1/2 ...", flush=True)\n'
                "time.sleep(30)",
            )
            window = self._window(root, bindir, str(root / "canceled.yaml"))
            try:
                self._detect(window)
                window._on_start()
                self.assertTrue(
                    _pump(
                        self.app,
                        lambda: "capturing" in window.log_view.toPlainText(),
                        timeout_s=5,
                    )
                )
                window._on_stop()
                self.assertTrue(
                    _pump(self.app, lambda: window.state_label.text() == "已取消"),
                    window.state_label.text(),
                )
                self.assertIsNone(window._last_output_dir)
            finally:
                window.deleteLater()

    def _fake_sdk(self, root: Path, script_body: str) -> Path:
        sdk = root / "sdk" / "litearm-cpp"
        sdk.mkdir(parents=True)
        (sdk / "CMakeLists.txt").write_text("", encoding="utf-8")
        scripts = root / "scripts"
        scripts.mkdir()
        script = scripts / "build_sdk.py"
        script.write_text(textwrap.dedent(script_body), encoding="utf-8")
        return script

    def test_build_button_flow(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_dir = root / "sdk" / "litearm-cpp" / "build"
            self._fake_sdk(
                root,
                f"""
                import pathlib
                build = pathlib.Path({str(build_dir)!r})
                build.mkdir(parents=True, exist_ok=True)
                for name in ("10_identify", "litearm-cpp"):
                    tool = build / name
                    tool.write_text("#!/bin/sh\\n", encoding="utf-8")
                    tool.chmod(0o755)
                print("built ok")
                """,
            )
            with mock.patch.object(config, "APP_DIR", root):
                window = MainWindow(config.AppConfig(), root / "config.json")
                try:
                    window._on_build_sdk()
                    self.assertTrue(
                        _pump(
                            self.app,
                            lambda: window._build_worker is None
                            and "构建完成" in window.log_view.toPlainText(),
                            timeout_s=15,
                        ),
                        window.log_view.toPlainText(),
                    )
                    self.assertTrue(window._tools.usable)
                    self.assertEqual(window.state_label.text(), "空闲")
                finally:
                    window.deleteLater()

    def test_build_button_failure(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fake_sdk(
                root,
                "import sys\nprint('no compiler', file=sys.stderr)\n"
                "raise SystemExit(2)\n",
            )
            with mock.patch.object(config, "APP_DIR", root):
                window = MainWindow(config.AppConfig(), root / "config.json")
                try:
                    window._on_build_sdk()
                    self.assertTrue(
                        _pump(
                            self.app,
                            lambda: window._build_worker is None
                            and "构建失败" in window.log_view.toPlainText(),
                            timeout_s=10,
                        ),
                        window.log_view.toPlainText(),
                    )
                    self.assertFalse(window._tools.usable)
                    self.assertEqual(window.state_label.text(), "空闲")
                finally:
                    window.deleteLater()

    def test_build_button_cancel(self) -> None:
        from litearm_ident_gui import config
        from litearm_ident_gui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fake_sdk(
                root,
                "import time\nprint('building...', flush=True)\ntime.sleep(30)\n",
            )
            with mock.patch.object(config, "APP_DIR", root):
                window = MainWindow(config.AppConfig(), root / "config.json")
                try:
                    window._on_build_sdk()
                    self.assertTrue(
                        _pump(
                            self.app,
                            lambda: "building..." in window.log_view.toPlainText(),
                            timeout_s=5,
                        )
                    )
                    window._on_stop()
                    self.assertTrue(
                        _pump(
                            self.app,
                            lambda: window._build_worker is None
                            and "取消" in window.log_view.toPlainText(),
                            timeout_s=10,
                        ),
                        window.log_view.toPlainText(),
                    )
                    self.assertEqual(window.state_label.text(), "空闲")
                finally:
                    window.deleteLater()

    def test_browse_output_marks_user_choice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            chosen = root / "chosen.yaml"
            window = self._window(root, bindir)
            original = QtWidgets.QFileDialog.getSaveFileName
            try:
                window._output_auto_filled = True
                QtWidgets.QFileDialog.getSaveFileName = staticmethod(
                    lambda *a, **k: (str(chosen), "")
                )
                window._on_browse_output()
                self.assertFalse(window._output_auto_filled)
                self.assertEqual(window.output_edit.text(), str(chosen))
            finally:
                QtWidgets.QFileDialog.getSaveFileName = original
                window.deleteLater()

    def test_save_as_copies_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bindir = self._tools(
                root, SUCCESS_IDENTIFY.format(argv_log=str(root / "argv.json"))
            )
            first = root / "first.yaml"
            second = root / "second.yaml"
            window = self._window(root, bindir, str(first))
            original = QtWidgets.QFileDialog.getSaveFileName
            try:
                self._run_success(window)
                self.assertTrue(first.is_file())
                QtWidgets.QFileDialog.getSaveFileName = staticmethod(
                    lambda *a, **k: (str(second), "")
                )
                window._on_save_as()
                self.assertTrue(second.is_file())
                self.assertEqual(second.read_text(encoding="utf-8"), "phi: []\n")
            finally:
                QtWidgets.QFileDialog.getSaveFileName = original
                window.deleteLater()


if __name__ == "__main__":
    unittest.main()
