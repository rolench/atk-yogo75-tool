"""Entry point for ``python -m atk_yogo`` and the ``atk`` console script."""

from __future__ import annotations

import sys

from atk_yogo.cli import run


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":  # pragma: no cover
    main()
