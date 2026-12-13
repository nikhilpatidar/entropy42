"""Entry point for ``python -m entropy42``.

Mirrors the ``entropy42`` console script so the CLI works from a source checkout without
installation.
"""

from __future__ import annotations

from entropy42.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
