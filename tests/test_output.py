"""Unit tests for litearm_ident_gui.output."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from litearm_ident_gui import output


class TimestampTest(unittest.TestCase):
    def test_matches_cpp_format(self):
        stamp = output.timestamp_suffix(datetime(2026, 12, 1, 9, 5, 7))
        self.assertEqual(stamp, "20261201_090507")

    def test_default_path_has_sn_prefix_and_yaml_suffix(self):
        path = output.default_output_path(Path("/app"), datetime(2026, 12, 1, 9, 5, 7))
        self.assertEqual(path, Path("/app/ident_result/SN_20261201_090507.yaml"))


class FindResultTest(unittest.TestCase):
    def test_returns_none_for_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(output.find_result_yaml(Path(tmp)))

    def test_returns_newest_sn_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            older = directory / "SN_20260101_000000.yaml"
            newer = directory / "SN_20260102_000000.yaml"
            other = directory / "payload_result.yaml"
            older.write_text("old", encoding="utf-8")
            newer.write_text("new", encoding="utf-8")
            other.write_text("other", encoding="utf-8")
            old_time = time.time() - 100
            os.utime(older, (old_time, old_time))
            self.assertEqual(output.find_result_yaml(directory), newer)


def _sn_text(blocks: int = 7, keys=output.SN_DYNAMICS_KEYS) -> str:
    lines: list[str] = []
    for _ in range(blocks):
        lines.append("      dynamics_parameters:")
        for key in keys:
            lines.append(f"        {key}: 0.0")
    return "\n".join(lines) + "\n"


class SnTemplateValidationTest(unittest.TestCase):
    def test_valid_template(self):
        output.validate_sn_template_text(_sn_text())

    def test_requires_seven_blocks(self):
        with self.assertRaises(ValueError) as ctx:
            output.validate_sn_template_text(_sn_text(blocks=6))
        self.assertIn("7 个", str(ctx.exception))

    def test_rejects_missing_key(self):
        keys = output.SN_DYNAMICS_KEYS[:-1]
        with self.assertRaises(ValueError) as ctx:
            output.validate_sn_template_text(_sn_text(keys=keys))
        self.assertIn("jm", str(ctx.exception))

    def test_extra_key_is_only_a_warning(self):
        keys = output.SN_DYNAMICS_KEYS + ("extra",)
        warnings = output.validate_sn_template_text(_sn_text(keys=keys))
        self.assertTrue(any("extra" in warning for warning in warnings))

    def test_file_reader_reports_missing_file(self):
        with self.assertRaises(ValueError):
            output.validate_sn_template(Path("/nonexistent/SN.yaml"))


class UniquePathTest(unittest.TestCase):
    def test_free_path_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "SN_1.yaml"
            self.assertEqual(output.unique_path(target), target)

    def test_existing_path_gets_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "SN_1.yaml"
            target.write_text("first", encoding="utf-8")
            second = output.unique_path(target)
            self.assertEqual(second, Path(tmp) / "SN_1_2.yaml")
            second.write_text("second", encoding="utf-8")
            third = output.unique_path(target)
            self.assertEqual(third, Path(tmp) / "SN_1_3.yaml")
            self.assertEqual(target.read_text(encoding="utf-8"), "first")


class RunLogTest(unittest.TestCase):
    def test_writes_timestamped_log_next_to_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = output.write_run_log(
                Path(tmp), "line1\nline2\n", datetime(2026, 12, 9, 13, 42, 31)
            )
            self.assertEqual(
                path,
                Path(tmp) / "ident_result" / "logs" / "ident_20261209_134231.log",
            )
            self.assertEqual(path.read_text(encoding="utf-8"), "line1\nline2\n")

    def test_same_second_runs_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            stamp = datetime(2026, 12, 9, 13, 42, 31)
            first = output.write_run_log(Path(tmp), "first", stamp)
            second = output.write_run_log(Path(tmp), "second", stamp)
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_text(encoding="utf-8"), "first")
            self.assertEqual(second.read_text(encoding="utf-8"), "second")

    def test_unwritable_location_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "ident_result"
            blocker.write_text("not a directory", encoding="utf-8")
            self.assertIsNone(output.write_run_log(Path(tmp), "x"))


class ExportTest(unittest.TestCase):
    def test_copies_and_creates_parents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "SN_20261201_000000.yaml"
            source.write_text("phi: [1, 2]\n", encoding="utf-8")
            destination = root / "nested" / "dir" / "result"
            final = output.export_yaml(source, destination)
            self.assertEqual(final, root / "nested" / "dir" / "result.yaml")
            self.assertEqual(final.read_text(encoding="utf-8"), "phi: [1, 2]\n")
            self.assertTrue(source.exists())

    def test_keeps_existing_yaml_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "SN_20261201_000000.yaml"
            source.write_text("x: 1\n", encoding="utf-8")
            destination = root / "chosen.yaml"
            self.assertEqual(output.export_yaml(source, destination), destination)


if __name__ == "__main__":
    unittest.main()
