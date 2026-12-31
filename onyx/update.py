"""Self-update.

If Onyx is running from a git checkout, ``update`` runs ``git pull`` in that
checkout. Otherwise it upgrades the installed package with pip. Invoked by
``onyx --update`` or the ``/update`` command.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import __version__


def install_root() -> Path:
    # onyx/update.py -> onyx/ -> project root
    return Path(__file__).resolve().parent.parent


def is_git_checkout() -> bool:
    return (install_root() / ".git").exists()


def _run(cmd: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=180,
                              encoding="utf-8", errors="replace")
    except Exception as exc:  # pragma: no cover
        return 1, f"failed to run {' '.join(cmd)}: {exc}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def update() -> str:
    if is_git_checkout():
        root = install_root()
        code, out = _run(["git", "pull", "--ff-only"], cwd=root)
        head = f"git pull in {root}"
        tail = out.strip()
        if code == 0 and "Already up to date" in out:
            return f"{head}\nAlready up to date (v{__version__})."
        return f"{head}\n{tail}" + ("\nRestart Onyx to use the new version." if code == 0 else "")
    code, out = _run([sys.executable, "-m", "pip", "install", "-U", "onyx-agent"])
    return ("pip upgrade:\n" + out.strip() +
            ("\nRestart Onyx to use the new version." if code == 0 else ""))


def current_version() -> str:
    return __version__
