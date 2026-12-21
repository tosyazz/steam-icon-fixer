"""Entry point for `python -m steam_icon_fixer`."""

from __future__ import annotations

import sys

from steam_icon_fixer.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
