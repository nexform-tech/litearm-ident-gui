"""Launch the real ``main.py`` entrypoint and let it auto-quit."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from litearm_ident_gui.qt_compat import QtWidgets  # noqa: F401

    HAS_QT = True
except ImportError:  # pragma: no cover
    HAS_QT = False

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(HAS_QT, "PyQt6/PyQt5 未安装")
class AppLaunchTest(unittest.TestCase):
    def test_main_launches_and_exits_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["QT_QPA_PLATFORM"] = "offscreen"
            env["LITEARM_GUI_SMOKE_MS"] = "500"
            env["LITEARM_H7_CONFIG"] = str(Path(tmp) / "config.json")
            completed = subprocess.run(
                [sys.executable, str(ROOT / "main.py")],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(
            completed.returncode,
            0,
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
