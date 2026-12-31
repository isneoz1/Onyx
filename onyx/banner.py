"""The Onyx banner and small bits of presentational text."""

from __future__ import annotations

from . import APP_TAGLINE, __author__, __version__

ASCII = r"""
  ___  _   _ __   ____  __
 / _ \| \ | |\ \ / /\ \/ /
| | | |  \| | \ V /  \  /
| |_| | |\  |  | |   /  \
 \___/|_| \_|  |_|  /_/\_\
"""

TAGLINE = APP_TAGLINE


def banner_text() -> str:
    return (
        ASCII.rstrip("\n")
        + f"\n\n  {TAGLINE}"
        + f"\n  v{__version__}  ·  created by {__author__}\n"
    )


def boot_lines() -> list[str]:
    """Short lines shown during the cold-start animation."""
    return [
        "waking the engine",
        "loading tools",
        "resolving provider",
        "reading memory",
        "shell ready",
    ]
