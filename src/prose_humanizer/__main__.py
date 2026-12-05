"""Module entrypoint for `python -m prose_humanizer`."""

from __future__ import annotations

from prose_humanizer.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
