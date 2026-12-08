"""Unit tests for litearm_ident_gui.commands."""

from __future__ import annotations

import unittest
from pathlib import Path

from litearm_ident_gui import commands


class BuildIdentifyArgumentsTest(unittest.TestCase):
    def test_minimal_command(self):
        args = commands.build_identify_arguments(
            port="/dev/ttyACM0", cycles=3, output_dir=Path("/tmp/out")
        )
        self.assertEqual(
            args,
            [
                "--port",
                "/dev/ttyACM0",
                "--go",
                "--cycles",
                "3",
                "--output",
                "/tmp/out",
            ],
        )

    def test_cycles_never_below_three(self):
        args = commands.build_identify_arguments(
            port="/dev/ttyACM0", cycles=1, output_dir=Path("/tmp/out")
        )
        self.assertEqual(args[args.index("--cycles") + 1], "3")

    def test_cycles_above_three_preserved(self):
        args = commands.build_identify_arguments(
            port="COM5", cycles=8, output_dir=Path("C:/out")
        )
        self.assertEqual(args[args.index("--cycles") + 1], "8")

    def test_template_and_coeffs_are_forwarded(self):
        args = commands.build_identify_arguments(
            port="/dev/ttyACM0",
            cycles=3,
            output_dir=Path("/tmp/out"),
            sn_template=Path("/repo/examples/SN.yaml"),
            coeffs=Path("/repo/examples/fourier_coeffs_default.txt"),
        )
        self.assertIn("--sn-template", args)
        self.assertIn("/repo/examples/SN.yaml", args)
        # --fixed-model stays at the CLI default; the GUI must not silently
        # change the fixed-inertia bank.
        self.assertNotIn("--fixed-model", args)
        self.assertIn("--coeffs", args)
        self.assertIn("/repo/examples/fourier_coeffs_default.txt", args)

    def test_home_first_flag(self):
        default = commands.build_identify_arguments(
            port="/dev/ttyACM0", cycles=3, output_dir=Path("/tmp/out")
        )
        self.assertNotIn("--home-first", default)
        homed = commands.build_identify_arguments(
            port="/dev/ttyACM0",
            cycles=3,
            output_dir=Path("/tmp/out"),
            home_first=True,
        )
        self.assertIn("--home-first", homed)

    def test_full_inertia_flag(self):
        default = commands.build_identify_arguments(
            port="/dev/ttyACM0", cycles=4, output_dir=Path("/tmp/out")
        )
        self.assertNotIn("--full-inertia", default)
        full = commands.build_identify_arguments(
            port="/dev/ttyACM0",
            cycles=4,
            output_dir=Path("/tmp/out"),
            full_inertia=True,
        )
        self.assertIn("--full-inertia", full)

    def test_upright_mount_keeps_default_gravity(self):
        args = commands.build_identify_arguments(
            port="/dev/ttyACM0", cycles=4, output_dir=Path("/tmp/out")
        )
        self.assertNotIn("--gravity", args)

    def test_non_upright_mounts_forward_gravity(self):
        expected = {
            "inverted": "0,0,9.81",
            "side_x": "9.81,0,0",
            "side_neg_x": "-9.81,0,0",
            "side_y": "0,9.81,0",
            "side_neg_y": "0,-9.81,0",
        }
        for mount, vector in expected.items():
            with self.subTest(mount=mount):
                args = commands.build_identify_arguments(
                    port="/dev/ttyACM0",
                    cycles=4,
                    output_dir=Path("/tmp/out"),
                    mount=mount,
                )
                self.assertEqual(args[args.index("--gravity") + 1], vector)

    def test_unknown_mount_rejected(self):
        with self.assertRaises(ValueError):
            commands.build_identify_arguments(
                port="/dev/ttyACM0",
                cycles=4,
                output_dir=Path("/tmp/out"),
                mount="banana",
            )

    def test_empty_port_rejected(self):
        with self.assertRaises(ValueError):
            commands.build_identify_arguments(
                port="", cycles=3, output_dir=Path("/tmp/out")
            )


if __name__ == "__main__":
    unittest.main()
