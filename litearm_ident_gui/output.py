"""Locating and exporting the YAML produced by ``10_identify``.

Qt-free helpers, unit-tested independently of the GUI.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

RESULT_GLOB = "SN_*.yaml"
DEFAULT_OUTPUT_DIRNAME = "ident_result"
RUN_LOG_DIRNAME = "logs"

# Required keys of one ``dynamics_parameters`` block in the controller SN file.
SN_DYNAMICS_KEYS = (
    "m",
    "cmx",
    "cmy",
    "cmz",
    "ixx",
    "ixy",
    "ixz",
    "iyy",
    "iyz",
    "izz",
    "fv",
    "fv2",
    "fv3",
    "fc0",
    "fc1",
    "jm",
)
SN_BLOCK_COUNT = 7

_BLOCK_RE = re.compile(r"dynamics_parameters:")
_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*:")


def timestamp_suffix(now: Optional[datetime] = None) -> str:
    """Match the C++ tool's ``YYYYMMDD_HHMMSS`` stamp."""
    return (now or datetime.now()).strftime("%Y%m%d_%H%M%S")


def default_output_path(app_dir: Path, now: Optional[datetime] = None) -> Path:
    """Suggested destination: ``<app>/ident_result/SN_<stamp>.yaml``."""
    return app_dir / DEFAULT_OUTPUT_DIRNAME / f"SN_{timestamp_suffix(now)}.yaml"


def find_result_yaml(directory: Path) -> Optional[Path]:
    """Return the newest ``SN_*.yaml`` in ``directory``, if any.

    The C++ tool writes exactly one file per run, but picking the newest keeps
    this robust if a directory is reused.
    """
    try:
        candidates = [path for path in directory.glob(RESULT_GLOB) if path.is_file()]
    except OSError:
        return None
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def validate_sn_template_text(text: str) -> list[str]:
    """Check an SN template before a long motion capture.

    ``10_identify`` validates the template only *after* the capture, so missing
    blocks/keys are rejected here as errors. Unexpected extra keys are only
    warnings: the C++ patcher ignores unknown keys. Block detection uses the
    same substring match as the C++ patcher (including comments).
    """
    lines = text.splitlines()
    blocks: list[set[str]] = []
    for index, line in enumerate(lines):
        if not _BLOCK_RE.search(line):
            continue
        base_indent = len(line) - len(line.lstrip())
        child_indent: Optional[int] = None
        keys: set[str] = set()
        for following in lines[index + 1 :]:
            if not following.strip():
                continue
            indent = len(following) - len(following.lstrip())
            if indent <= base_indent:
                break
            if child_indent is None:
                child_indent = indent
            if indent == child_indent:
                key = _KEY_RE.match(following)
                if key:
                    keys.add(key.group(1))
        blocks.append(keys)

    errors: list[str] = []
    warnings: list[str] = []
    if len(blocks) != SN_BLOCK_COUNT:
        errors.append(
            f"dynamics_parameters 块数量为 {len(blocks)}，需要 {SN_BLOCK_COUNT} 个"
        )
    expected = set(SN_DYNAMICS_KEYS)
    for number, keys in enumerate(blocks, start=1):
        missing = expected - keys
        extra = keys - expected
        if missing:
            errors.append(f"第 {number} 块缺少：{', '.join(sorted(missing))}")
        if extra:
            warnings.append(
                f"第 {number} 块含额外键（将被忽略）：{', '.join(sorted(extra))}"
            )
    if errors:
        raise ValueError("SN 模板格式不正确：\n" + "\n".join(errors))
    return warnings


def validate_sn_template(path: Path) -> list[str]:
    """Read/validate an SN template; raises ``ValueError`` on hard errors."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ValueError(f"无法读取 SN 模板：\n{path}\n\n{exc}") from exc
    return validate_sn_template_text(text)


def unique_path(destination: Path) -> Path:
    """Return ``destination`` or a ``_2``/``_3``… variant that does not exist.

    Auto-exported results must never silently replace an earlier run.
    """
    destination = destination.expanduser()
    if not destination.exists():
        return destination
    parent = destination.parent
    stem = destination.stem
    suffix = destination.suffix
    for number in range(2, 1000):
        candidate = parent / f"{stem}_{number}{suffix}"
        if not candidate.exists():
            return candidate
    raise OSError(f"无法为 {destination} 找到不冲突的文件名")


def write_run_log(
    app_dir: Path, text: str, now: Optional[datetime] = None
) -> Optional[Path]:
    """Persist one ``10_identify`` run's merged output for later diagnosis.

    The GUI never wrote the log panel to disk before, so a failed run left the
    operator with only the on-screen tail.  Logs live next to the results
    (``ident_result/logs/``, already git-ignored).  Returns ``None`` when the
    directory is not writable; losing the log must never mask the real error.
    """
    directory = app_dir / DEFAULT_OUTPUT_DIRNAME / RUN_LOG_DIRNAME
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = unique_path(
            directory / f"ident_{timestamp_suffix(now)}.log"
        )
        path.write_text(text or "", encoding="utf-8", errors="replace")
        return path
    except OSError:
        return None


def export_yaml(source: Path, destination: Path) -> Path:
    """Copy the result YAML to a user-chosen destination.

    Creates missing parent directories and appends ``.yaml`` when the caller
    typed a name without a suffix. Returns the final path.
    """
    destination = destination.expanduser()
    if destination.suffix == "":
        destination = destination.with_suffix(".yaml")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != destination.resolve():
        shutil.copy2(source, destination)
    return destination
