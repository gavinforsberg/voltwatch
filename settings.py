"""Settings shared by the desktop app and the HTTP server."""

import os
import sys
from pathlib import Path

VERSION = "1.3.0"
ROOT = Path(__file__).resolve().parent


def windows_bundle() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def dashboard_port() -> int:
    try:
        port = int(os.environ.get("VOLTWATCH_PORT", "8765"))
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    raise ValueError("Set VOLTWATCH_PORT to a number between 1 and 65535.")


def data_directory() -> Path:
    """Store personal data separately from replaceable application files."""
    if windows_bundle():
        local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return Path(local) / "Voltwatch"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Voltwatch"
    return ROOT


def default_config() -> Path:
    profile = data_directory() / "connection.toml"
    # Only Mac source installs may have an older profile alongside monitor.py.
    if sys.platform == "darwin" and not profile.exists():
        local = ROOT / "connection.toml"
        if local.is_file():
            return local
    return profile


def prepare_windows_data() -> None:
    """Offer sample profiles on first launch without replacing an edited example."""
    folder = data_directory()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("connection.example.toml", "connection.cyberpower.example.toml"):
        template = (ROOT / name).read_bytes()
        try:
            with (folder / name).open("xb") as output:
                output.write(template)
        except FileExistsError:
            pass
