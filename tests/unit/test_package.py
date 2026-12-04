"""Tests for the cerberus package."""

from cerberus import __version__


def test_package_version() -> None:
    """Verify that the package exposes its version."""
    assert __version__ == "0.1.0"
