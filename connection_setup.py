"""Local desktop connection editor. No credentials pass through the web dashboard."""

import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, messagebox, ttk

from connection_probe import test_connection
from connection_profile import make_profile, read_profile, save_profile
from settings import default_config

SOURCES = {"apc": "APC PowerChute", "cyberpower": "CyberPower PowerPanel", "macos": "macOS USB"}
V3 = "SNMPv3"
V1 = "SNMPv1 (legacy)"


def defaults(vendor):
    return {
        "host": "127.0.0.1",
        "port": "161",
        "version": V3,
        "user": "voltwatch",
        "auth_protocol": "SHA1" if vendor == "cyberpower" else "SHA256",
        "auth_password": "",
        "privacy_password": "",
        "community": "",
    }


def file_stamp(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_mtime_ns, info.st_size, info.st_ino


def run_probe(results, config):
    # This thread knows nothing about Tk and cannot write profiles, even after Cancel.
    try:
        results.put((True, test_connection(config)))
    except (ValueError, ConnectionError) as error:
        results.put((False, str(error)))
    except Exception:
        results.put((False, "Could not read the UPS. Check the connection settings."))


class ConnectionSetup(tk.Toplevel):
    def __init__(self, parent, on_saved, *, demo=False):
        super().__init__(parent)
        self.withdraw()
        self.title("Connection Setup")
        self.transient(parent)
        self.on_saved = on_saved
        self.target = default_config()
        self.original = {}
        self.base = {}
        self.unreadable = False
        self.last_success = None
        self.busy = False
        self.timer = None
        self.traces = []
        self.rows = {}
        self.dark = ttk.Style(self).theme_use() == "voltwatch-dark"
        self.native = sys.platform == "darwin"
        self.source = tk.StringVar(self)
        self.fields = {key: tk.StringVar(self) for key in defaults("apc")}
        self._build(demo)
        self._load_current()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 2
        self.geometry(f"+{max(0, x)}+{max(25, y)}")
        self.deiconify()
        self.lift()
        self.grab_set()
        self.source_widget.focus_set()

    def _build(self, demo):
        box = ttk.Frame(self, padding=(20, 16))
        box.pack(fill="both", expand=True)
        box.columnconfigure(0, weight=1)
        font = "Helvetica Neue" if self.native else "Segoe UI"
        ttk.Label(box, text="Connect your UPS", font=(font, 16, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        self.import_button = ttk.Button(box, text="Import profile…", command=self.import_file)
        self.import_button.grid(row=0, column=1, sticky="e")
        choices = list(SOURCES.values())[: 3 if self.native else 2]
        self.source_widget = ttk.Combobox(
            box, state="readonly", values=choices, textvariable=self.source, exportselection=False
        )
        self.source_widget.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 6))
        self.source_widget.bind("<<ComboboxSelected>>", self.change_source)
        self.hint = ttk.Label(box, wraplength=454, justify="left")
        self.hint.grid(row=2, column=0, columnspan=2, sticky="w")
        self.form = form = ttk.Frame(box)
        form.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 4))
        form.columnconfigure(1, weight=1)
        for index, (key, title, values) in enumerate(
            (
                ("host", "Agent host", ()),
                ("port", "UDP port", ()),
                ("version", "SNMP version", (V3, V1)),
                ("user", "Username", ()),
                ("auth_protocol", "Authentication", ("SHA256", "SHA1")),
                ("auth_password", "Auth passphrase", ()),
                ("privacy_password", "Privacy passphrase", ()),
                ("community", "Community", ()),
            )
        ):
            label = ttk.Label(form, text=title)
            label.grid(row=index, column=0, sticky="w", padx=(0, 16))
            var = self.fields[key]
            if values:
                widget = ttk.Combobox(
                    form, textvariable=var, values=values, state="readonly", exportselection=False
                )
            else:
                secret = key.endswith("password") or key == "community"
                widget = ttk.Entry(
                    form, textvariable=var, show="*" if secret else "", exportselection=False
                )
            widget.grid(row=index, column=1, sticky="ew", pady=4)
            self.rows[key] = (label, widget)
            self.traces.append((var, var.trace_add("write", self.edited)))
        self.info = ttk.Label(box, wraplength=454, justify="left")
        self.info.grid(row=4, column=0, columnspan=2, sticky="w", pady=(2, 8))
        ttk.Separator(box).grid(row=5, column=0, columnspan=2, sticky="ew")
        self.feedback = ttk.Label(box, wraplength=454, justify="left")
        self.feedback.grid(row=6, column=0, columnspan=2, sticky="w", pady=10)
        actions = ttk.Frame(box)
        actions.grid(row=7, column=0, columnspan=2, sticky="ew")
        actions.columnconfigure(0, weight=1)
        ttk.Button(actions, text="Use demo" if demo else "Cancel", command=self.destroy).grid(
            row=0, column=0, sticky="w"
        )
        self.test_button = ttk.Button(actions, text="Test Connection", command=self.check)
        self.test_button.grid(row=0, column=1, padx=8)
        self.save_button = ttk.Button(
            actions, text="Save & Connect", command=lambda: self.check(True)
        )
        self.save_button.grid(row=0, column=2)
        self.controls = [
            self.source_widget,
            self.import_button,
            self.save_button,
            self.test_button,
            *(widget for _, widget in self.rows.values()),
        ]
        self.minsize(500, 0)
        self.resizable(True, False)

    def _load_current(self):
        default_source = "macos" if self.native else "apc"
        try:
            self.stamp = file_stamp(self.target)
            if self.stamp is not None:
                self.original = read_profile(self.target)
            self.base = self.original
            self.populate(self.base.get("snmp"), default_source)
        except (ValueError, OSError):
            self.unreadable = True
            self.populate(None, default_source)
            self.message("Check the existing profile or import a working connection.toml.", "error")

    def message(self, text, kind="plain"):
        colors = {
            "error": "#ffb39f" if self.dark else "#a52c18",
            "success": "#81ddba" if self.dark else "#096143",
        }
        self.feedback.configure(text=text, foreground=colors.get(kind, ""))

    def populate(self, snmp, vendor):
        if snmp is not None:
            if not isinstance(snmp, dict):
                raise ValueError("Expected an [snmp] section.")
            vendor = snmp.get("vendor", "apc")
            if vendor not in ("apc", "cyberpower"):
                raise ValueError("Select an APC or CyberPower profile.")
        self.vendor = vendor
        self.source.set(SOURCES[vendor])
        values = defaults(vendor)
        if snmp is not None:
            version = str(snmp.get("version", "3"))
            protocol = str(snmp.get("auth_protocol", values["auth_protocol"])).upper()
            if version not in ("1", "3") or (
                version == "3" and protocol not in ("SHA1", "SHA256", "SHA")
            ):
                raise ValueError("Use SNMPv3 with SHA1 or SHA256, or SNMPv1.")
            values.update({k: snmp[k] for k in values if k in snmp})
            values["version"] = V1 if version == "1" else V3
            values["auth_protocol"] = "SHA1" if protocol == "SHA" else protocol
        for key, field in self.fields.items():
            field.set(values[key])
        self.edited()

    def change_source(self, _event=None):
        vendor = next(key for key, name in SOURCES.items() if name == self.source.get())
        if vendor != self.vendor:
            # Never transfer one vendor's credentials to another agent automatically.
            self.populate(None, vendor)

    def edited(self, *_):
        self.last_success = None
        usb = self.vendor == "macos"
        legacy = self.fields["version"].get() == V1
        if usb:
            self.form.grid_remove()
        else:
            self.form.grid()
            for key, pair in self.rows.items():
                visible = key in ("host", "port", "version") or (key == "community") == legacy
                for widget in pair:
                    if visible:
                        widget.grid()
                    else:
                        widget.grid_remove()
        if usb:
            hint = "Connect one UPS to this Mac with a USB data cable. Voltwatch reads it directly through macOS."
            info = (
                "Saving USB removes the saved SNMP connection. Your history stays on this Mac."
                if "snmp" in self.original
                else "No username or passphrases are needed."
            )
        else:
            agent = "PowerPanel Business Local" if self.vendor == "cyberpower" else "PowerChute"
            hint = f"Enable read access in {agent}. Use 127.0.0.1 for this computer and the SNMP port, usually 161."
            if legacy:
                info = "SNMPv1 sends the community without encryption. Use only with a trusted legacy agent."
            elif self.vendor == "cyberpower":
                info = "Use SHA1 (SHA in PowerPanel) and AES-128. Enter the two 16-31 character keys exactly as set in PowerPanel."
            else:
                info = "Use AES-128 privacy. Match the authentication protocol and both passphrases in your PowerChute read profile."
        self.hint.configure(text=hint)
        self.info.configure(text=info)
        self.message("Test a live reading before saving. The profile is stored locally.")

    def import_file(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Import an existing Voltwatch profile",
            filetypes=[("Voltwatch profiles", "*.toml"), ("All files", "*")],
        )
        if not path:
            return
        try:
            doc = read_profile(Path(path))
            if "snmp" not in doc:
                raise ValueError("Select a profile containing an [snmp] section.")
            imported = make_profile(doc, doc["snmp"])
            base = self.original.copy()
            if "battery" in imported:
                replace = True
                if "battery" in base and base["battery"] != imported["battery"]:
                    replace = messagebox.askyesnocancel(
                        "Battery planning",
                        "Use the imported battery settings? Choose No to keep your existing dates.",
                        parent=self,
                    )
                    if replace is None:
                        return
                if replace:
                    base["battery"] = imported["battery"]
            self.populate(imported["snmp"], "apc")
            self.base = base
        except OSError:
            self.message("Cannot read that file. Select an accessible connection.toml.", "error")
        except ValueError as error:
            self.message(str(error), "error")
        else:
            self.message("Profile loaded for review. Check the host, then test the connection.")

    def proposed(self):
        if self.vendor == "macos":
            return make_profile(self.base, None)
        values = {key: var.get() for key, var in self.fields.items()}
        legacy = values["version"] == V1
        try:
            port = int(values["port"])
        except ValueError:
            raise ValueError("Enter a UDP port from 1 to 65535.") from None
        snmp = dict(
            vendor=self.vendor,
            host=values["host"].strip(),
            port=port,
            version="1" if legacy else "3",
        )
        for key in (
            ("community",)
            if legacy
            else ("user", "auth_protocol", "auth_password", "privacy_password")
        ):
            if not values[key].strip():
                raise ValueError(f"Enter the {self.rows[key][0].cget('text').lower()}.")
            if key.endswith("password") and len(values[key]) < 8:
                raise ValueError("Both SNMPv3 passphrases need at least eight characters.")
            snmp[key] = values[key]
        return make_profile(self.base, snmp)

    def check(self, save=False):
        if self.busy:
            return
        try:
            doc = self.proposed()
        except ValueError as error:
            self.message(str(error), "error")
            return
        if save and self.last_success and time.monotonic() - self.last_success < 60:
            self.apply(doc)
            return
        self.busy = True
        self.last_success = None
        for control in self.controls:
            control.state(["disabled"])
        self.message("Requesting a live reading…")
        results = Queue()
        threading.Thread(target=run_probe, args=(results, doc.get("snmp")), daemon=True).start()

        def finish():
            try:
                success, text = results.get_nowait()
            except Empty:
                self.timer = self.after(80, finish)
                return
            self.timer = None
            self.busy = False
            for control in self.controls:
                control.state(["!disabled"])
            if success:
                self.last_success = time.monotonic()
                if save:
                    self.apply(doc)
                    return
            self.message(text, "success" if success else "error")

        self.timer = self.after(80, finish)

    def apply(self, doc):
        try:
            if not hasattr(self, "stamp") or file_stamp(self.target) != self.stamp:
                self.message(
                    "The file changed. Reopen Connection Setup to review the latest profile.",
                    "error",
                )
                return
            if self.unreadable and not messagebox.askyesno(
                "Replace unreadable profile?",
                "The existing connection.toml could not be loaded. Replace it with the tested settings?",
                parent=self,
                default="no",
            ):
                return
            save_profile(self.target, doc)
        except OSError:
            self.message(
                "Could not save connection.toml. Check the data folder permissions.", "error"
            )
            return
        except ValueError as error:
            self.message(str(error), "error")
            return
        self.destroy()
        self.on_saved()

    def destroy(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
        for variable, name in self.traces:
            variable.trace_remove("write", name)
        self.traces.clear()
        for key in ("community", "auth_password", "privacy_password"):
            self.fields[key].set("")
        self.base = self.original = {}
        super().destroy()
