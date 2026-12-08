"""Command-line construction for the C++ identification tool.

Pure functions so the exact argument contract can be unit-tested without Qt
or hardware.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import (
    MOUNT_UPRIGHT,
    clamp_cycles,
    format_gravity,
    mount_gravity,
)


def build_identify_arguments(
    *,
    port: str,
    cycles: int,
    output_dir: Path,
    sn_template: Optional[Path] = None,
    coeffs: Optional[Path] = None,
    home_first: bool = False,
    full_inertia: bool = False,
    mount: str = MOUNT_UPRIGHT,
) -> list[str]:
    """Arguments for ``10_identify --go``.

    ``--cycles`` is applied per excitation segment (the bundled default has two
    segments), so ``cycles=3`` runs three cycles of each segment.
    """
    if not port:
        raise ValueError("串口不能为空")
    arguments = [
        "--port",
        port,
        "--go",
        "--cycles",
        str(clamp_cycles(cycles)),
        "--output",
        str(output_dir),
    ]
    if sn_template is not None:
        # Do not force --fixed-model: the CLI keeps its own default inertia
        # bank (examples/SN.yaml) unless the user explicitly overrides it.
        arguments.extend(["--sn-template", str(sn_template)])
    if coeffs is not None:
        arguments.extend(["--coeffs", str(coeffs)])
    if home_first:
        arguments.append("--home-first")
    if full_inertia:
        arguments.append("--full-inertia")
    # Upright is the CLI default; only a non-upright mount needs the flag.
    gravity = mount_gravity(mount)
    if mount != MOUNT_UPRIGHT:
        arguments.extend(["--gravity", format_gravity(gravity)])
    return arguments
