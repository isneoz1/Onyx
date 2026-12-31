from __future__ import annotations

from pathlib import Path

from onyx import __version__
from onyx.update import current_version, install_root, is_git_checkout


def test_install_root_is_a_dir():
    assert install_root().is_dir()
    assert (install_root() / "onyx").is_dir()


def test_is_git_checkout_returns_bool():
    assert isinstance(is_git_checkout(), bool)


def test_current_version_matches_package():
    assert current_version() == __version__
