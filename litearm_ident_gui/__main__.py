"""Allow ``python -m litearm_ident_gui``."""

from __future__ import annotations

from .app import run

if __name__ == "__main__":
    raise SystemExit(run())
