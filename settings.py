"""Settings shared by the desktop app and the HTTP server."""

import os
import sys
from pathlib import Path

VERSION = "1.2.0"


def dashboard_port() -> int:
    try:
        port = int(os.environ.get("VOLTWATCH_PORT", "8765"))
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    raise ValueError("Set VOLTWATCH_PORT to a number between 1 and 65535.")


def data_directory() -> Path:
    """Keep writable Mac data outside the app, including when macOS relocates a download."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Voltwatch"
    return Path(__file__).resolve().parent


def default_config() -> Path:
    local = Path(__file__).resolve().parent / "connection.toml"
    profile = data_directory() / "connection.toml"
    # Honor existing source installations with a profile beside monitor.py.
    return local if local.is_file() and not profile.exists() else profile
