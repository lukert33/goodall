#!/usr/bin/env python3
"""The factory command's front door: `python3 tools/factory.py <command>`.

Why this exists. The factory's modules live in `tools/factory/`, a directory the
factory seat's charter can name (goodall-g2j, ADR 0044), but the owner, the
skills and the docs type `python3 tools/factory.py`. This file keeps that
command working by running `tools/factory/main.py` as `__main__`, so the
arguments and the exit code are the same as if that file had been run directly.
"""

import runpy
import sys
from pathlib import Path

MAIN = Path(__file__).resolve().parent / "factory" / "main.py"

if __name__ == "__main__":
    sys.argv[0] = str(MAIN)
    runpy.run_path(str(MAIN), run_name="__main__")
