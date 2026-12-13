#!/usr/bin/env python3
"""CLI entrypoint for converting Clone Hero songs to GH3 Switch DLC packages."""
from __future__ import annotations

import sys

from gh3_converter.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
