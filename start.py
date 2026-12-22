"""Start Voltwatch using the Python interpreter selected by the user."""

import os
import subprocess
import sys
from pathlib import Path

from settings import data_directory, default_config

ROOT = Path(__file__).resolve().parent
VERSION_CHECK = "import sys; sys.exit(sys.version_info < (3, 11))"
DEPENDENCY_CHECK = (
    "from pysnmp.hlapi.v3arch.asyncio import get_cmd, usmHMAC192SHA256AuthProtocol; "
    "from cryptography.hazmat.primitives.ciphers import Cipher"
)


def working_python(path):
    try:
        return (
            path.is_file()
            and subprocess.run([str(path), "-c", VERSION_CHECK], capture_output=True).returncode
            == 0
        )
    except OSError:
        return False


def run_step(label, args):
    print(label, flush=True)
    result = subprocess.run([str(arg) for arg in args], cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"{label} failed (exit {result.returncode}). See the error above.")


def select_python():
    if sys.version_info < (3, 11):
        raise RuntimeError(f"Voltwatch requires Python 3.11 or newer. Selected {sys.version}.")
    print(f"Selected Python {sys.version.split()[0]} at {sys.executable}", flush=True)
    python = Path(sys.executable)
    config = default_config()
    if config.exists() or (os.name == "nt" and sys.argv[1:] == ["--install-desktop"]):
        if sys.platform == "darwin":
            import tomllib

            if "snmp" not in tomllib.loads(config.read_text(encoding="utf-8-sig")):
                return python
        relative = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
        env = data_directory() / ".venv"
        if env.exists() and not working_python(env / relative):
            print("The existing .venv could not run Python 3.11+. Leaving it in place.")
            env = (
                data_directory()
                / f".voltwatch-env-{sys.version_info.major}.{sys.version_info.minor}"
            )
        if not working_python(env / relative):
            run_step("Creating the live-monitor environment", [python, "-m", "venv", env])
        python = env / relative
        print(f"Live monitor interpreter: {python}", flush=True)
        if subprocess.run([str(python), "-c", DEPENDENCY_CHECK], capture_output=True).returncode:
            run_step(
                "Installing SNMP dependencies",
                [python, "-m", "pip", "install", "-r", "requirements.txt"],
            )
    return python


def install_shortcut(python):
    pythonw = python.with_name("pythonw.exe")
    if not pythonw.is_file():
        raise RuntimeError(f"Windowed Python was not found at {pythonw}.")
    run_step("Checking desktop window support", [python, "-c", "import tkinter"])
    env = dict(os.environ, VOLTWATCH_ROOT=str(ROOT), VOLTWATCH_GUI=str(pythonw))
    script = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Voltwatch.lnk'))
$link.TargetPath = $env:VOLTWATCH_GUI
$link.Arguments = '"' + (Join-Path $env:VOLTWATCH_ROOT 'desktop.pyw') + '"'
$link.WorkingDirectory = $env:VOLTWATCH_ROOT
$link.IconLocation = (Join-Path $env:VOLTWATCH_ROOT 'voltwatch.ico') + ',0'
$link.Save()
"""
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True
    )
    print("Installed the Voltwatch desktop shortcut.", flush=True)


def main():
    python = select_python()
    if sys.argv[1:] == ["--install-desktop"]:
        install_shortcut(python)
    else:
        run_step("Starting the dashboard", [python, ROOT / "monitor.py", "--open"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
