#!/usr/bin/env python3
"""Launch the LiteArm dynamics-identification desktop app.

All paths are resolved from this file, so the folder can be moved as a unit.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    try:
        from litearm_ident_gui.app import run
    except ImportError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        return 1
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
