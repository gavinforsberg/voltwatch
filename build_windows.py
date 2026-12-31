"""Build the per-user x64 installer using Python 3.13, requirements-windows.txt and NSIS 3."""

import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path, PureWindowsPath

from settings import VERSION

ROOT = Path(__file__).resolve().parent
ASSETS = (
    "index.html",
    "app.js",
    "style.css",
    "ups.webp",
    "voltwatch.ico",
    "connection.example.toml",
    "connection.cyberpower.example.toml",
)


def find_nsis() -> Path:
    compiler = shutil.which("makensis.exe")
    if compiler:
        return Path(compiler)
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        if folder := os.environ.get(key):
            path = Path(folder) / "NSIS" / "makensis.exe"
            if path.is_file():
                return path
    raise SystemExit("Install NSIS 3 or put makensis.exe on PATH.")


def freeze(work: Path) -> Path:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--windowed",
        "--noupx",
        "--name=Voltwatch",
        f"--icon={ROOT / 'voltwatch.ico'}",
        "--specpath",
        work,
        "--workpath",
        work / "build",
        "--distpath",
        work / "dist",
        # PySNMP dynamically reads MIB source files from the filesystem.
        "--collect-all=pysnmp",
    ]
    command.append(f"--add-binary={ROOT / 'updates' / 'Voltwatch.Update.exe'}:.")
    for asset in ASSETS:
        command.append(f"--add-data={ROOT / asset}:.")
    for package in ("cryptography", "pyasn1", "cffi", "pycparser"):
        command.append(f"--copy-metadata={package}")
    license_file = Path(sys.base_prefix) / "LICENSE.txt"
    if license_file.is_file():
        command.append(f"--add-data={license_file}:python")
    subprocess.run([*command, ROOT / "desktop.pyw"], cwd=ROOT, check=True)

    app = work / "dist" / "Voltwatch"
    resources = app / "_internal"
    for name in (
        *ASSETS,
        "pysnmp/smi/mibs/SNMPv2-SMI.py",
        "pysnmp/smi/mibs/instances/__SNMPv2-MIB.py",
    ):
        if not (resources / name).is_file():
            raise RuntimeError(f"Missing application resource: {name}")
    for file in app.rglob("*"):
        if (
            (
                file.name.lower().startswith("connection")
                and file.suffix == ".toml"
                and file.name not in ASSETS
            )
            or ".sqlite3" in file.name
            or file.suffix == ".log"
        ):
            raise RuntimeError(f"Unexpected local data in the application: {file.name}")
    return app


def uninstall_manifest(app: Path, output: Path) -> None:
    """Delete only shipped files, leaving any user-added files and nonempty folders intact."""
    with output.open("w", encoding="utf-8-sig") as manifest:
        for path in sorted(app.rglob("*"), reverse=True):
            relative = str(PureWindowsPath(path.relative_to(app))).replace("$", "$$")
            instruction = "RMDir" if path.is_dir() else "Delete"
            print(f'{instruction} "$INSTDIR\\{relative}"', file=manifest)


def main() -> None:
    if sys.platform != "win32" or sysconfig.get_platform() != "win-amd64":
        raise SystemExit("Build on Windows with x64 Python.")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "updates/release.ps1", "Build"], cwd=ROOT, check=True)
    compiler = find_nsis()
    output = ROOT / "dist" / "Voltwatch-Windows-x64-Setup.exe"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        app = freeze(work)
        manifest = work / "remove.nsh"
        uninstall_manifest(app, manifest)
        installer = work / output.name
        subprocess.run(
            [
                compiler,
                "/V2",
                f"/DVERSION={VERSION}",
                f"/DAPPDIR={app}",
                f"/DMANIFEST={manifest}",
                f"/DOUTPUT={installer}",
                ROOT / "packaging/windows.nsi",
            ],
            check=True,
        )
        installer.replace(output)
    print(output)


if __name__ == "__main__":
    main()
