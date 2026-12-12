"""Settings shared by the desktop app and the HTTP server."""

import os

VERSION = "1.1.0"


def dashboard_port() -> int:
    try:
        port = int(os.environ.get("VOLTWATCH_PORT", "8765"))
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    raise ValueError("Set VOLTWATCH_PORT to a number between 1 and 65535.")
