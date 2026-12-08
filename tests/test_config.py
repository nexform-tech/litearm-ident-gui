"""Unit tests for litearm_ident_gui.config."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from litearm_ident_gui import config


class ClampCyclesTest(unittest.TestCase):
    def test_default_for_invalid_values(self):
        self.assertEqual(config.clamp_cycles(None), config.DEFAULT_CYCLES)
        self.assertEqual(config.clamp_cycles("abc"), config.DEFAULT_CYCLES)

    def test_never_below_three(self):
        self.assertEqual(config.clamp_cycles(0), config.MIN_CYCLES)
        self.assertEqual(config.clamp_cycles(-5), config.MIN_CYCLES)
        self.assertEqual(config.clamp_cycles(2), config.MIN_CYCLES)

    def test_keeps_valid_value_and_caps_high(self):
        self.assertEqual(config.clamp_cycles(7), 7)
        self.assertEqual(config.clamp_cycles(10_000), config.MAX_CYCLES)


class ConfigIOtest(unittest.TestCase):
    def test_missing_file_yields_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            loaded = config.AppConfig.load(path)
            self.assertEqual(loaded.cycles, config.DEFAULT_CYCLES)
            self.assertEqual(loaded.bin_dir, "")

    def test_corrupt_file_yields_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(config.AppConfig.load(path).cycles, config.DEFAULT_CYCLES)

    def test_full_inertia_default_and_roundtrip(self):
        self.assertTrue(config.AppConfig().full_inertia)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config.AppConfig(full_inertia=False).save(path)
            self.assertFalse(config.AppConfig.load(path).full_inertia)

    def test_mount_default_and_roundtrip(self):
        self.assertEqual(config.AppConfig().mount, config.MOUNT_UPRIGHT)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config.AppConfig(mount=config.MOUNT_SIDE_NEG_Y).save(path)
            self.assertEqual(
                config.AppConfig.load(path).mount, config.MOUNT_SIDE_NEG_Y
            )

    def test_mount_presets_match_studio(self):
        # Same six poses as litearm-studio's installationPose.ts.
        self.assertEqual(
            config.MOUNT_GRAVITY,
            {
                "upright": (0.0, 0.0, -9.81),
                "inverted": (0.0, 0.0, 9.81),
                "side_x": (9.81, 0.0, 0.0),
                "side_neg_x": (-9.81, 0.0, 0.0),
                "side_y": (0.0, 9.81, 0.0),
                "side_neg_y": (0.0, -9.81, 0.0),
            },
        )
        self.assertEqual(len(config.MOUNT_OPTIONS), 6)

    def test_legacy_side_alias_maps_to_neg_y(self):
        self.assertEqual(config.normalize_mount("side"), config.MOUNT_SIDE_NEG_Y)
        self.assertEqual(config.normalize_mount("banana"), config.MOUNT_UPRIGHT)
        self.assertEqual(
            config.format_gravity(config.mount_gravity(config.MOUNT_SIDE_NEG_Y)),
            "0,-9.81,0",
        )

    def test_home_first_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config.AppConfig(home_first=True).save(path)
            self.assertTrue(config.AppConfig.load(path).home_first)
            self.assertFalse(config.AppConfig().home_first)

    def test_roundtrip_and_cycles_clamped_on_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            original = config.AppConfig(
                bin_dir="/tmp/build",
                last_port="/dev/ttyACM0",
                last_output="/tmp/out.yaml",
                sn_template="/tmp/SN.yaml",
                cycles=5,
            )
            original.save(path)
            loaded = config.AppConfig.load(path)
            self.assertEqual(loaded.to_dict(), original.to_dict())

            raw = json.loads(path.read_text(encoding="utf-8"))
            raw["cycles"] = 1
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(config.AppConfig.load(path).cycles, config.MIN_CYCLES)


class FindRepoAssetTest(unittest.TestCase):
    def test_finds_asset_beside_build_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "litearm-cpp-dynid"
            build = repo / "build"
            examples = repo / "examples"
            build.mkdir(parents=True)
            examples.mkdir()
            asset = examples / "SN.yaml"
            asset.write_text("template\n", encoding="utf-8")
            self.assertEqual(
                config.find_repo_asset(build, "examples/SN.yaml"), asset.resolve()
            )

    def test_returns_none_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(config.find_repo_asset(Path(tmp), "examples/nope.yaml"))


class RepoLayoutTest(unittest.TestCase):
    """APP_DIR must be the repository root, not the package folder.

    The 构建工具 button joins APP_DIR with ``scripts/build_sdk.py`` and
    ``sdk/litearm-cpp``; when APP_DIR pointed at ``litearm_ident_gui/`` those
    lookups failed and the GUI reported "未找到构建脚本".
    """

    def test_build_assets_live_under_app_dir(self):
        self.assertTrue(
            (config.APP_DIR / "scripts" / "build_sdk.py").is_file(),
            f"build_sdk.py not under APP_DIR: {config.APP_DIR}",
        )
        self.assertTrue(
            (config.APP_DIR / "sdk" / "litearm-cpp" / "CMakeLists.txt").is_file(),
            f"bundled SDK not under APP_DIR: {config.APP_DIR}",
        )


def _make_exe(path: Path) -> None:
    path.write_text("", encoding="utf-8")
    if os.name != "nt":
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class DiscoverToolsTest(unittest.TestCase):
    def test_preferred_directory_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp) / "build"
            build.mkdir()
            _make_exe(build / config.exe_name(config.IDENTIFY_EXE))
            _make_exe(build / config.exe_name(config.CLI_EXE))
            tools = config.discover_tools(str(build))
            self.assertTrue(tools.usable)
            self.assertTrue(tools.can_probe)
            self.assertEqual(tools.identify, build.resolve() / config.exe_name(config.IDENTIFY_EXE))

    @unittest.skipIf(os.name == "nt", "POSIX executable-bit check")
    def test_non_executable_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp) / "build"
            build.mkdir()
            (build / config.exe_name(config.IDENTIFY_EXE)).write_text("", encoding="utf-8")
            # 0644: present but not executable.
            with mock.patch.object(
                config, "_candidate_bin_dirs", return_value=iter([build])
            ), mock.patch.object(config.shutil, "which", return_value=None):
                tools = config.discover_tools(str(build))
            self.assertFalse(tools.usable)

    def test_missing_tools_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = config.discover_tools(tmp)
            # A temp dir has no binaries; PATH may have them, so only assert
            # that a Toolchain is returned and missing paths are None.
            self.assertIsInstance(tools, config.Toolchain)
            if not tools.usable:
                self.assertIsNone(tools.identify)
                self.assertIn(config.exe_name(config.IDENTIFY_EXE), tools.missing_summary())


if __name__ == "__main__":
    unittest.main()
