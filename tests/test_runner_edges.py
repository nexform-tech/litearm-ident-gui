"""Failure, timeout and cancellation paths for the QProcess workers."""

from __future__ import annotations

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
    from litearm_ident_gui.qt_compat import QtCore, QtWidgets

    HAS_QT = True
except ImportError:  # pragma: no cover
    HAS_QT = False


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


def _pump(app, predicate, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAS_QT, "PyQt6/PyQt5 未安装")
@unittest.skipIf(os.name == "nt", "fake executables use a POSIX shebang")
class RunnerEdgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _script(self, directory: Path, body: str, executable: bool = True) -> Path:
        path = directory / "fake_tool"
        path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
        if executable:
            path.chmod(
                path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
            )
        else:
            path.chmod(0o644)
        return path

    def test_identify_failed_to_start(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            out.mkdir()
            worker = IdentifyWorker()
            worker.start(Path(tmp) / "does-not-exist", [], out)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertTrue(
                "无法启动" in outcome.message or "无法执行" in outcome.message,
                outcome.message,
            )

    def test_identify_nonexecutable_binary(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            tool = self._script(root, "print('should not run')", executable=False)
            worker = IdentifyWorker()
            worker.start(tool, [], out)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertTrue(
                "无法执行" in outcome.message or "无法启动" in outcome.message,
                outcome.message,
            )

    def test_identify_cancel(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            tool = self._script(
                root,
                "import time\nprint('capturing', flush=True)\ntime.sleep(30)",
            )
            worker = IdentifyWorker()
            logs: list[str] = []
            worker.log.connect(logs.append)
            worker.start(tool, [], out)
            self.assertTrue(
                _pump(self.app, lambda: any("capturing" in x for x in logs)), "\n".join(logs)
            )
            worker.cancel()
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.cancelled)
            self.assertFalse(outcome.success)

    def test_identify_shutdown_stops_child(self) -> None:
        from litearm_ident_gui.runner import IdentifyWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            out.mkdir()
            pid_file = root / "pid.txt"
            tool = self._script(
                root,
                f"""
                import os, pathlib, time
                pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
                time.sleep(30)
                """,
            )
            worker = IdentifyWorker()
            worker.start(tool, [], out)
            self.assertTrue(_pump(self.app, pid_file.is_file))
            pid = int(pid_file.read_text())
            worker.shutdown(1000)
            worker.deleteLater()
            self.assertFalse(worker.running)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_enable_worker_success(self) -> None:
        from litearm_ident_gui.runner import EnableWorker

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(Path(tmp), "print('enabled')")
            worker = EnableWorker()
            worker.start(tool, "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.success, outcome.message)
            self.assertEqual(outcome.exit_code, 0)
            self.assertIn("enabled", outcome.log_text)

    def test_reset_worker_success(self) -> None:
        from litearm_ident_gui.runner import EnableWorker

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(Path(tmp), "print('reset done')")
            worker = EnableWorker()
            worker.start(tool, "FAKE", action="reset")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.success, outcome.message)
            self.assertEqual(outcome.action, "reset")
            self.assertIn("复位完成", outcome.message)

    def test_enable_worker_failure(self) -> None:
        from litearm_ident_gui.runner import EnableWorker

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(
                Path(tmp),
                "import sys\nprint('rejected', file=sys.stderr)\n"
                "raise SystemExit(1)\n",
            )
            worker = EnableWorker()
            worker.start(tool, "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertEqual(outcome.exit_code, 1)

    def test_enable_worker_timeout(self) -> None:
        from litearm_ident_gui import runner

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(Path(tmp), "import time\ntime.sleep(5)")
            worker = runner.EnableWorker()
            with mock.patch.object(runner, "ENABLE_TIMEOUT_MS", 200):
                worker.start(tool, "FAKE")
                outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.timed_out)
            self.assertIn("超时", outcome.message)

    def test_enable_worker_failed_to_start(self) -> None:
        from litearm_ident_gui.runner import EnableWorker

        with tempfile.TemporaryDirectory() as tmp:
            worker = EnableWorker()
            worker.start(Path(tmp) / "does-not-exist", "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertIn("无法启动", outcome.message)

    def test_enable_worker_shutdown(self) -> None:
        from litearm_ident_gui.runner import EnableWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pid_file = root / "pid.txt"
            tool = self._script(
                root,
                f"""
                import os, pathlib, time
                pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
                time.sleep(30)
                """,
            )
            worker = EnableWorker()
            worker.start(tool, "FAKE")
            self.assertTrue(_pump(self.app, pid_file.is_file))
            pid = int(pid_file.read_text())
            worker.shutdown(1000)
            worker.deleteLater()
            self.assertFalse(worker.running)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_build_worker_success(self) -> None:
        from litearm_ident_gui.runner import BuildWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "build_ok.py"
            script.write_text("print('built ok')\n", encoding="utf-8")
            worker = BuildWorker()
            worker.start(script, root)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.success, outcome.message)
            self.assertEqual(outcome.exit_code, 0)
            self.assertIn("built ok", outcome.log_text)

    def test_build_worker_failure(self) -> None:
        from litearm_ident_gui.runner import BuildWorker

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "build_fail.py"
            script.write_text(
                "import sys\nprint('no compiler', file=sys.stderr)\n"
                "raise SystemExit(2)\n",
                encoding="utf-8",
            )
            worker = BuildWorker()
            worker.start(script, root)
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.success)
            self.assertEqual(outcome.exit_code, 2)
            self.assertIn("no compiler", outcome.log_text)

    def test_probe_failed_to_start(self) -> None:
        from litearm_ident_gui.runner import ProbeWorker

        with tempfile.TemporaryDirectory() as tmp:
            worker = ProbeWorker()
            worker.start(Path(tmp) / "does-not-exist", "FAKE")
            outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertFalse(outcome.result.is_litearm)
            self.assertIn("无法启动", outcome.result.detail)

    def test_probe_timeout(self) -> None:
        from litearm_ident_gui import runner

        with tempfile.TemporaryDirectory() as tmp:
            tool = self._script(Path(tmp), "import time\ntime.sleep(5)")
            worker = runner.ProbeWorker()
            with mock.patch.object(runner, "PROBE_TIMEOUT_MS", 200):
                worker.start(tool, "FAKE")
                outcome = _wait_for(worker.finished)
            worker.deleteLater()
            self.assertIsNotNone(outcome)
            self.assertTrue(outcome.timed_out)
            self.assertIn("超时", outcome.result.detail)


if __name__ == "__main__":
    unittest.main()
