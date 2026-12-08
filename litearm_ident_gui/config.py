"""Persistent settings and discovery of the litearm-cpp command-line tools.

This module is intentionally free of Qt imports so it can be unit-tested and
reused from the command line.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

# The repository root: config.json, ident_result/, sdk/ and scripts/ live here.
APP_DIR = Path(__file__).resolve().parent.parent
# Portable/CI override; the default keeps settings next to the app.
_CONFIG_OVERRIDE = os.environ.get("LITEARM_H7_CONFIG")
CONFIG_PATH = (
    Path(_CONFIG_OVERRIDE).expanduser()
    if _CONFIG_OVERRIDE
    else APP_DIR / "config.json"
)

DEFAULT_CYCLES = 4
MIN_CYCLES = 3
MAX_CYCLES = 99

IDENTIFY_EXE = "10_identify"
CLI_EXE = "litearm-cpp"

# Mount orientation: the base-frame gravity vector fed to ``10_identify``.
# Upright is the CLI default (gravity 0,0,-9.81) and passes no flag; every
# other pose adds ``--gravity X,Y,Z``.  The six poses mirror litearm-studio's
# installation presets (src/features/settings/installationPose.ts), where the
# vector is ``R(base_rpy)ᵀ·(0,0,-9.81)`` in m/s², not a unit vector.
MOUNT_UPRIGHT = "upright"
MOUNT_INVERTED = "inverted"
MOUNT_SIDE_X = "side_x"
MOUNT_SIDE_NEG_X = "side_neg_x"
MOUNT_SIDE_Y = "side_y"
MOUNT_SIDE_NEG_Y = "side_neg_y"
MOUNT_OPTIONS = (
    (MOUNT_UPRIGHT, "正装（默认，重力 0,0,-9.81）"),
    (MOUNT_INVERTED, "倒装（重力 0,0,9.81）"),
    (MOUNT_SIDE_X, "侧装 +X（重力 9.81,0,0）"),
    (MOUNT_SIDE_NEG_X, "侧装 -X（重力 -9.81,0,0）"),
    (MOUNT_SIDE_Y, "侧装 +Y（重力 0,9.81,0）"),
    (MOUNT_SIDE_NEG_Y, "侧装 -Y（重力 0,-9.81,0）"),
)
MOUNT_GRAVITY = {
    MOUNT_UPRIGHT: (0.0, 0.0, -9.81),
    MOUNT_INVERTED: (0.0, 0.0, 9.81),
    MOUNT_SIDE_X: (9.81, 0.0, 0.0),
    MOUNT_SIDE_NEG_X: (-9.81, 0.0, 0.0),
    MOUNT_SIDE_Y: (0.0, 9.81, 0.0),
    MOUNT_SIDE_NEG_Y: (0.0, -9.81, 0.0),
}
# Earlier builds stored a two-value "side"; keep those configs working.
MOUNT_ALIASES = {"side": MOUNT_SIDE_NEG_Y}


def normalize_mount(value: object) -> str:
    """Return a known mount code, falling back to upright."""
    if not isinstance(value, str):
        return MOUNT_UPRIGHT
    value = MOUNT_ALIASES.get(value, value)
    return value if value in MOUNT_GRAVITY else MOUNT_UPRIGHT


def mount_gravity(mount: str) -> tuple[float, float, float]:
    """Base-frame gravity for ``mount``; raises ValueError when unknown."""
    try:
        return MOUNT_GRAVITY[mount]
    except KeyError:
        raise ValueError(f"未知的安装方式：{mount!r}") from None


def format_gravity(gravity: tuple[float, float, float]) -> str:
    """Render a gravity vector the way ``10_identify --gravity`` expects."""
    return ",".join(f"{value:g}" for value in gravity)


def exe_name(base: str) -> str:
    """Return the platform-specific executable file name."""
    return f"{base}.exe" if os.name == "nt" else base


@dataclass(frozen=True)
class Toolchain:
    """Resolved paths of the two C++ binaries used by the GUI."""

    bin_dir: Optional[Path]
    identify: Optional[Path]
    cli: Optional[Path]

    @property
    def usable(self) -> bool:
        """True when the identification binary exists."""
        return self.identify is not None

    @property
    def can_probe(self) -> bool:
        """True when the firmware-probe binary exists."""
        return self.cli is not None

    def missing_summary(self) -> str:
        """Human-readable description of what is missing."""
        missing = []
        if self.identify is None:
            missing.append(exe_name(IDENTIFY_EXE))
        if self.cli is None:
            missing.append(exe_name(CLI_EXE))
        return "、".join(missing)


def _repo_hints() -> Iterable[Path]:
    """Relative checkouts of litearm-cpp, including the bundled SDK."""
    for root in (APP_DIR / "sdk", APP_DIR, APP_DIR.parent, APP_DIR.parent.parent):
        yield root / "litearm-cpp-dynid"
        yield root / "litearm-cpp"
    # The bundled build may also live directly in sdk/.
    yield APP_DIR / "sdk"
    yield Path.cwd() / "litearm-cpp-dynid"
    yield Path.cwd() / "litearm-cpp"
    yield Path.cwd()


def _candidate_bin_dirs(preferred: Optional[str]) -> Iterable[Path]:
    if preferred:
        root = Path(preferred).expanduser()
        if not root.is_absolute():
            # Config paths are relative to this folder, not the caller's cwd.
            root = APP_DIR / root
        yield root
        # Accept a repository root as well as its build/ directory.
        yield root / "build"
        yield root / "build" / "Release"
        yield root / "build" / "Debug"
    env_dir = os.environ.get("LITEARM_BIN_DIR")
    if env_dir:
        env = Path(env_dir).expanduser()
        if not env.is_absolute():
            env = APP_DIR / env
        yield env
    for repo in _repo_hints():
        yield repo / "build"
        yield repo / "build" / "Release"
        yield repo / "build" / "Debug"
        yield repo / "build" / "examples"
    yield APP_DIR / "build"


def _find_in_dir(directory: Path, base: str) -> Optional[Path]:
    candidate = directory / exe_name(base)
    if not candidate.is_file():
        return None
    # A non-executable file would only fail later in QProcess.
    if os.name != "nt" and not os.access(candidate, os.X_OK):
        return None
    return candidate


def discover_tools(preferred_bin_dir: Optional[str] = None) -> Toolchain:
    """Locate ``10_identify`` and ``litearm-cpp``.

    ``preferred_bin_dir`` (the GUI's configurable tool directory) wins, then
    ``$LITEARM_BIN_DIR``, then common source-tree build directories, then PATH.
    Missing binaries are reported as ``None`` instead of raising, so the GUI
    can still start and show an actionable error.
    """
    searched: set[Path] = set()
    found_identify: Optional[Path] = None
    found_cli: Optional[Path] = None
    found_dir: Optional[Path] = None

    for directory in _candidate_bin_dirs(preferred_bin_dir):
        try:
            directory = directory.resolve()
        except OSError:
            continue
        if directory in searched:
            continue
        searched.add(directory)
        identify = _find_in_dir(directory, IDENTIFY_EXE)
        cli = _find_in_dir(directory, CLI_EXE)
        if identify is not None and found_identify is None:
            found_identify = identify
            # The identification binary's directory is the most useful one to
            # show and reuse for its sibling examples/ assets.
            found_dir = directory
        if cli is not None and found_cli is None:
            found_cli = cli
            if found_dir is None:
                found_dir = directory
        if found_identify is not None and found_cli is not None:
            break

    if found_identify is None:
        path_identify = shutil.which(IDENTIFY_EXE)
        if path_identify:
            found_identify = Path(path_identify)
            if found_dir is None:
                found_dir = found_identify.parent
    if found_cli is None:
        path_cli = shutil.which(CLI_EXE)
        if path_cli:
            found_cli = Path(path_cli)
            if found_dir is None:
                found_dir = found_cli.parent

    if found_identify is not None or found_cli is not None:
        return Toolchain(found_dir, found_identify, found_cli)

    preferred = Path(preferred_bin_dir).expanduser() if preferred_bin_dir else None
    return Toolchain(preferred, None, None)


def find_repo_asset(bin_dir: Optional[Path], relative: str) -> Optional[Path]:
    """Locate a file such as ``examples/SN.yaml`` in the litearm-cpp checkout.

    The GUI is often launched from an unrelated working directory, so passing
    these paths explicitly is safer than relying on the C++ tool's cwd-based
    default resolution.
    """
    roots: list[Path] = []
    if bin_dir is not None:
        roots.extend([bin_dir, bin_dir.parent, bin_dir.parent.parent])
    roots.extend(_repo_hints())
    roots.append(APP_DIR)

    seen: set[Path] = set()
    for root in roots:
        try:
            root = root.resolve()
        except OSError:
            continue
        if root in seen:
            continue
        seen.add(root)
        candidate = root / relative
        if candidate.is_file():
            return candidate
    return None


def clamp_cycles(value: object) -> int:
    try:
        cycles = int(value)
    except (TypeError, ValueError):
        return DEFAULT_CYCLES
    return max(MIN_CYCLES, min(MAX_CYCLES, cycles))


@dataclass
class AppConfig:
    """Everything that survives between GUI sessions."""

    bin_dir: str = ""
    last_port: str = ""
    last_output: str = ""
    sn_template: str = ""
    cycles: int = DEFAULT_CYCLES
    home_first: bool = False
    full_inertia: bool = True
    mount: str = MOUNT_UPRIGHT

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "AppConfig":
        try:
            with path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        return cls(
            bin_dir=str(raw.get("bin_dir", "") or ""),
            last_port=str(raw.get("last_port", "") or ""),
            last_output=str(raw.get("last_output", "") or ""),
            sn_template=str(raw.get("sn_template", "") or ""),
            cycles=clamp_cycles(raw.get("cycles", DEFAULT_CYCLES)),
            home_first=bool(raw.get("home_first", False)),
            full_inertia=bool(raw.get("full_inertia", True)),
            mount=normalize_mount(raw.get("mount", MOUNT_UPRIGHT)),
        )

    def to_dict(self) -> dict:
        return {
            "bin_dir": self.bin_dir,
            "last_port": self.last_port,
            "last_output": self.last_output,
            "sn_template": self.sn_template,
            "cycles": clamp_cycles(self.cycles),
            "home_first": bool(self.home_first),
            "full_inertia": bool(self.full_inertia),
            "mount": normalize_mount(self.mount),
        }

    def save(self, path: Path = CONFIG_PATH) -> None:
        """Atomically persist the settings; failure is non-fatal for the GUI."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            with tmp.open("w", encoding="utf-8") as handle:
                json.dump(self.to_dict(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            tmp.replace(path)
        except OSError:
            pass
