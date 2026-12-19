"""Check the universal Mac package without downloading standalone runtimes."""

import os
import plistlib
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import build_macos as mac


class MacBundleTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.work / "Voltwatch-Mac-Universal.zip"

    def fixture(self, arch, script=b"script"):
        path = self.work / f"{arch}.zip"
        cpu = 0x0100000C if arch == "arm64" else 0x01000007
        with zipfile.ZipFile(path, "w") as bundle:
            bundle.writestr(
                mac.CONTENTS + "Info.plist",
                plistlib.dumps({"CFBundleShortVersionString": mac.VERSION}),
            )
            for name in (*mac.SOURCES, "Voltwatch.icns"):
                bundle.writestr(mac.RESOURCES + name, script)
            bundle.writestr(mac.RESOURCES + "connection.toml", b"ignored")
            bundle.writestr(mac.PYTHON + "bin/python3.13", struct.pack("<II", 0xFEEDFACF, cpu))
            for name in ("lib/tcl9.0/init.tcl", "lib/tk9.0/tk.tcl", "lib/python3.13/os.py"):
                bundle.writestr(mac.PYTHON + name, arch)
        return path

    def test_two_runtimes_one_app(self):
        mac.combine(self.fixture("arm64"), self.fixture("x86_64"), self.output)
        with zipfile.ZipFile(self.output) as bundle:
            launcher = mac.CONTENTS + "MacOS/Voltwatch"
            self.assertTrue(bundle.getinfo(launcher).external_attr >> 16 & 0o111)
            self.assertEqual(bundle.namelist().count(mac.RESOURCES + "desktop.pyw"), 1)
            self.assertNotIn(mac.RESOURCES + "connection.toml", bundle.namelist())
            for arch in ("arm64", "x86_64"):
                runtime = mac.PYTHON + arch + "/"
                exe = bundle.getinfo(runtime + "bin/python3.13")
                self.assertTrue(exe.external_attr >> 16 & 0o111)
                self.assertEqual(bundle.read(runtime + "lib/python3.13/os.py"), arch.encode())

    def test_reject_mixed_versions_and_wrong_cpu(self):
        arm = self.fixture("arm64")
        with self.assertRaisesRegex(ValueError, "disagree"):
            mac.combine(arm, self.fixture("x86_64", b"other"), self.output)
        with self.assertRaisesRegex(ValueError, "x86_64"):
            mac.combine(arm, arm, self.output)
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(os.name == "posix", "requires a POSIX shell")
    def test_launcher_native_and_rosetta(self):
        contents = self.work / "Program Files" / mac.CONTENTS
        launcher = contents / "MacOS/Voltwatch"
        launcher.parent.mkdir(parents=True)
        for arch in ("arm64", "x86_64"):
            exe = contents / "Resources/python" / arch / "bin/python3.13"
            exe.parent.mkdir(parents=True)
            exe.write_text('#!/bin/sh\necho "$0"\necho "$TK_LIBRARY"\necho "$TCL_LIBRARY"\n')
            exe.chmod(0o755)
        for machine, translated, target in (
            ("arm64", "0", "arm64"),
            ("x86_64", "1", "arm64"),
            ("x86_64", "0", "x86_64"),
        ):
            with self.subTest(machine=machine, translated=translated):
                script = mac.LAUNCHER.replace("/usr/bin/uname -m", f"echo {machine}").replace(
                    "/usr/sbin/sysctl -in sysctl.proc_translated", f"echo {translated}"
                )
                launcher.write_text(script)
                result = subprocess.check_output(["/bin/sh", launcher], text=True).splitlines()
                for actual, path in zip(
                    result, ["bin/python3.13", "lib/tk9.0", "lib/tcl9.0"], strict=True
                ):
                    self.assertTrue(actual.endswith(f"/python/{target}/{path}"), actual)
