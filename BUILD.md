# Building the desktop downloads

Use a clean checkout and keep the version in `settings.py` in sync with release notes and links. Both desktop downloads bundle the runtime and libraries. The release files are unsigned.

## Windows x64

Use Windows, 64-bit Python 3.13 with Tk, and [NSIS 3](https://nsis.sourceforge.io/Download). The build looks for `makensis.exe` in the usual NSIS installation folder or on PATH. From PowerShell in the checkout, run the following commands.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
.\.venv\Scripts\python.exe build_windows.py
```

The installer is `dist/Voltwatch-Windows-x64-Setup.exe`. It packages a windowed PyInstaller app, the dashboard assets and two example profiles. The app stores writable data outside the program directory.

## macOS

Use Python 3.12 or newer with pip and `zstd`. The build downloads checksum-verified [standalone Python runtimes](https://github.com/astral-sh/python-build-standalone) and installs wheels for each architecture. Build both archives from the same checkout, then combine them.

```sh
python3 build_macos.py arm64 --output dist/arm64.zip
python3 build_macos.py x86_64 --output dist/intel.zip
python3 build_macos.py universal --arm64 dist/arm64.zip --x86_64 dist/intel.zip
```

The result is `dist/Voltwatch-Mac-Universal.zip`. It contains one app with a shared interface and two native runtimes. The launcher selects the runtime for the Mac's processor.

## Release checks

[GitHub Actions](.github/workflows/checks.yml) builds both downloads. The Windows job runs the installed desktop against a local test SNMPv3 agent and checks that reinstalling and uninstalling preserve the test profile and database. The Mac jobs open the same universal archive on Intel and Apple Silicon, test the Apple power-source API and start the bundled desktop. Physical UPS readings need a separate hardware check.

Download the successful run's two build artifacts and extract their outer GitHub ZIPs. Publish only the installer, the universal Mac ZIP and a checksum file generated from those exact files. On Linux, create and verify the checksum file in the folder containing the downloads.

```sh
sha256sum Voltwatch-Windows-x64-Setup.exe Voltwatch-Mac-Universal.zip > SHA256SUMS.txt
sha256sum -c SHA256SUMS.txt
```

## Stage a GitHub release

Create a GitHub release draft for the version, using the exact 40-character commit SHA as its target. Push the matching `vX.Y.Z` tag on that commit. After all checks pass, the tag workflow uploads the two tested files and their checksums to the matching draft. Normal branches and pull requests have read-only access. Verify the draft assets and notes before publishing.
