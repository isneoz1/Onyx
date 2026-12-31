"""Onyx — an autonomous coding agent that lives in your terminal.

Created by NeoZ.

Onyx reads your repository, runs commands, writes and edits files, chases down
bugs and keeps going until the job is done — while you watch it work, with a
clear transcript, live tool cards and a running cost meter.

This package is a clean, modern, well-tested re-imagining of the terminal
coding-agent idea: one small dependency (``rich``, optional), a pluggable
provider layer (Anthropic, OpenAI, any OpenAI-compatible endpoint, or a local
model), a safe tool system with real approval gating, sessions, memory and MCP.
"""

from __future__ import annotations

__all__ = [
    "__version__",
    "__author__",
    "APP_NAME",
    "APP_TAGLINE",
    "REPO",
]

__version__ = "1.0.0"
__author__ = "NeoZ"

APP_NAME = "Onyx"
APP_TAGLINE = "An autonomous coding agent that lives in your terminal."
REPO = "https://github.com/isneoz1/Onyx"
