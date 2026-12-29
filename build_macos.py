"""Build an unsigned, self-contained Voltwatch.app ZIP with Python 3.12+, pip and zstd.

Example: python build_macos.py arm64 --output dist/Voltwatch-arm64.zip
Combine tested builds: python build_macos.py universal --arm64 arm.zip --x86_64 intel.zip
For an offline build, pass --runtime path/to/archive.tar.zst and --wheels path/to/wheels.
"""

import argparse
import hashlib
import plistlib
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from settings import VERSION

ROOT = Path(__file__).resolve().parent
RELEASE = "20261215"
RUNTIMES = {
    "arm64": ("aarch64", "6ad47cac88184b0b23167ac7554c3a11f73f455c0df8420f4c32ec18a992759a"),
    "x86_64": ("x86_64", "b6f820dda322f480ac51012a3ea5ae5ea3a6bfb805dcd6869421e18c20d237f9"),
}
# The newest cryptography wheels for Apple Silicon are unavailable on Intel Macs.
CRYPTOGRAPHY = {"arm64": "51.0.1", "x86_64": "48.0.1"}
SOURCES = (
    "desktop.pyw",
    "connection_setup.py",
    "connection_profile.py",
    "connection_probe.py",
    "monitor.py",
    "settings.py",
    "macos_ups.py",
    "activity.py",
    "apc.py",
    "apc_watch.py",
    "snmp_client.py",
    "powerchute_log.py",
    "cyberpower.py",
    "battery_plan.py",
    "outages.py",
    "history.py",
    "index.html",
    "app.js",
    "style.css",
    "ups.webp",
)
CONTENTS = "Voltwatch.app/Contents/"
RESOURCES = CONTENTS + "Resources/"
PYTHON = RESOURCES + "python/"
LAUNCHER = """#!/bin/sh
set -eu
cd "$(dirname "$0")/../Resources"
runtime="$PWD/python"
if [ -d "$runtime/arm64" ]; then
    cpu=$(/usr/bin/uname -m)
    # A shell running under Rosetta reports x86_64 on an Apple Silicon Mac.
    if [ "$cpu" = x86_64 ] && [ "$(/usr/sbin/sysctl -in sysctl.proc_translated 2>/dev/null)" = 1 ]; then
        cpu=arm64
    fi
    runtime="$runtime/$cpu"
fi
export TCL_LIBRARY="$runtime/lib/tcl9.0"
export TK_LIBRARY="$runtime/lib/tk9.0"
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
exec "$runtime/bin/python3.13" -B -E -s "$PWD/desktop.pyw" "$@"
"""


def app_icon() -> bytes:
    """Reuse PNG representations already present in the Windows multi-size icon."""
    ico = (ROOT / "voltwatch.ico").read_bytes()
    types = {16: b"icp4", 32: b"icp5", 64: b"icp6", 128: b"ic07", 256: b"ic08"}
    chunks = bytearray()
    count = struct.unpack_from("<H", ico, 4)[0]
    for i in range(count):
        size, length, offset = struct.unpack_from("<B7xII", ico, 6 + i * 16)
        size = size or 256
        image = ico[offset : offset + length]
        if size in types and image.startswith(b"\x89PNG\r\n\x1a\n"):
            chunks.extend(struct.pack(">4sI", types[size], len(image) + 8))
            chunks.extend(image)
    if not chunks:
        raise ValueError("voltwatch.ico needs PNG images at supported ICNS sizes.")
    return struct.pack(">4sI", b"icns", len(chunks) + 8) + chunks


def install_runtime(arch: str, archive: Path | None, work: Path, resources: Path) -> Path:
    cpu, digest = RUNTIMES[arch]
    if archive is None:
        name = f"cpython-3.13.18+{RELEASE}-{cpu}-apple-darwin-pgo+lto-full.tar.zst"
        archive = work / name
        url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/{name}"
        urllib.request.urlretrieve(url.replace("+", "%2B"), archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Incorrect SHA-256 for {arch} runtime: {archive}")

    # Apple's system tar may lack zstd support. Decompress separately and
    # extract only regular runtime files, leaving build tools and symlinks out.
    unpacked = work / "python.tar"
    subprocess.run(["zstd", "-q", "-d", archive, "-o", unpacked], check=True)
    with tarfile.open(unpacked) as files:
        for member in files:
            if (
                member.isfile()
                and not member.name.endswith(".pyc")
                and (
                    member.name == "python/install/bin/python3.13"
                    or member.name.startswith(("python/install/lib/", "python/licenses/"))
                )
            ):
                files.extract(member, work, filter="data")
    runtime = resources / "python"
    (work / "python/install").rename(runtime)
    (work / "python/licenses").rename(runtime / "licenses")
    stdlib = runtime / "lib/python3.13"
    for name in ("test", "site-packages", "ensurepip", "config-3.13-darwin", "idlelib"):
        shutil.rmtree(stdlib / name)
    return stdlib / "site-packages"


def install_packages(arch: str, wheels: Path | None, target: Path, work: Path) -> None:
    pins = work / "constraints.txt"
    pins.write_text(
        f"cryptography=={CRYPTOGRAPHY[arch]}\ncffi==2.1.1\npycparser==3.12\npyasn1==0.6.5\n",
        encoding="ascii",
    )
    command = [
        sys.executable,
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--target",
        target,
        "--no-compile",
        "--only-binary=:all:",
        "--platform",
        f"macosx_12_0_{arch}",
        "--python-version",
        "3.13",
        "-r",
        ROOT / "requirements.txt",
        "-c",
        pins,
    ]
    if wheels:
        command.extend(["--no-index", "--find-links", wheels])
    subprocess.run(command, check=True)


def add_file(bundle: zipfile.ZipFile, name: str, data: bytes) -> None:
    # Stable timestamps and explicit Unix file modes survive building on a different OS.
    path = PurePosixPath(name)
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    executable = path.name in {"Voltwatch", "python3.13"} or path.suffix in {".so", ".dylib"}
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    bundle.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def write_zip(contents: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w") as bundle:
        for path in sorted(contents.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            add_file(bundle, path.relative_to(contents.parent.parent).as_posix(), path.read_bytes())


def copy_runtime(bundle: zipfile.ZipFile, source: zipfile.ZipFile, arch: str) -> None:
    # The pinned standalone Python executable is a little-endian, 64-bit thin Mach-O.
    cpu = {"arm64": 0x0100000C, "x86_64": 0x01000007}[arch]
    with source.open(PYTHON + "bin/python3.13") as executable:
        if executable.read(8) != struct.pack("<II", 0xFEEDFACF, cpu):
            raise ValueError(f"Expected the {arch} Python runtime in {source.filename}")
    for required in ("lib/tcl9.0/init.tcl", "lib/tk9.0/tk.tcl", "lib/python3.13/os.py"):
        source.getinfo(PYTHON + required)
    for entry in source.infolist():
        if not entry.filename.startswith(PYTHON) or entry.is_dir():
            continue
        name = entry.filename.removeprefix(PYTHON)
        if "\\" in name or any(part in {"", ".", ".."} for part in name.split("/")):
            raise ValueError(f"Invalid runtime path: {name}")
        add_file(bundle, f"{PYTHON}{arch}/{name}", source.read(entry))


def combine(arm64: Path, x86_64: Path, output: Path) -> None:
    """Keep each tested runtime and its native libraries intact in one app."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        result = Path(folder) / "Voltwatch.zip"
        with (
            zipfile.ZipFile(arm64) as arm,
            zipfile.ZipFile(x86_64) as intel,
            zipfile.ZipFile(result, "w") as bundle,
        ):
            plist = CONTENTS + "Info.plist"
            if plistlib.loads(arm.read(plist))["CFBundleShortVersionString"] != VERSION:
                raise ValueError(f"Expected Voltwatch {VERSION} input archives.")
            shared = [RESOURCES + name for name in (*SOURCES, "Voltwatch.icns")]
            for name in [plist, *shared]:
                data = arm.read(name)
                if data != intel.read(name):
                    raise ValueError(f"Mac builds disagree on {name}")
                add_file(bundle, name, data)
            add_file(bundle, CONTENTS + "MacOS/Voltwatch", LAUNCHER.encode())
            copy_runtime(bundle, arm, "arm64")
            copy_runtime(bundle, intel, "x86_64")
        result.replace(output)


def build(arch: str, archive: Path | None, wheels: Path | None, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        contents = work / "Voltwatch.app/Contents"
        resources = contents / "Resources"
        resources.mkdir(parents=True)
        target = install_runtime(arch, archive, work, resources)
        install_packages(arch, wheels, target, work)
        for name in SOURCES:
            shutil.copyfile(ROOT / name, resources / name)
        (resources / "Voltwatch.icns").write_bytes(app_icon())
        (contents / "MacOS").mkdir()
        (contents / "MacOS/Voltwatch").write_text(LAUNCHER, encoding="utf-8", newline="\n")
        metadata = {
            "CFBundleExecutable": "Voltwatch",
            "CFBundleIconFile": "Voltwatch.icns",
            "CFBundleIdentifier": "org.voltwatch.monitor",
            "CFBundleInfoDictionaryVersion": "6.0",
            "CFBundleName": "Voltwatch",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(metadata))
        result = work / "Voltwatch.zip"
        write_zip(contents, result)
        result.replace(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=[*RUNTIMES, "universal"])
    parser.add_argument("--runtime", type=Path, help="Use a downloaded, pinned CPython archive")
    parser.add_argument("--wheels", type=Path, help="Use local wheels instead of PyPI")
    parser.add_argument("--arm64", type=Path, help="Apple Silicon app ZIP for universal build")
    parser.add_argument("--x86_64", type=Path, help="Intel app ZIP for universal build")
    parser.add_argument("--output", type=Path, help="Output ZIP path")
    args = parser.parse_args()
    if args.arch == "universal":
        if not (args.arm64 and args.x86_64) or args.runtime or args.wheels:
            parser.error("For universal builds, supply --arm64 and --x86_64 app ZIPs.")
        output = args.output or Path("dist/Voltwatch-Mac-Universal.zip")
        combine(args.arm64, args.x86_64, output)
    else:
        if args.arm64 or args.x86_64:
            parser.error("--arm64 and --x86_64 are only used with universal builds.")
        output = args.output or Path("dist") / f"Voltwatch-{VERSION}-macOS-{args.arch}.zip"
        build(args.arch, args.runtime, args.wheels, output)
    print(output)


if __name__ == "__main__":
    main()
