"""Desktop window for the local Voltwatch monitor."""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from pathlib import Path
from queue import Empty, Queue

from settings import dashboard_port, data_directory, prepare_windows_data, windows_bundle

if os.name == "nt":
    import windows_tray
else:
    windows_tray = None

ROOT = Path(__file__).resolve().parent
TITLE = "Voltwatch — UPS monitor"
PORT = dashboard_port()
URL = f"http://127.0.0.1:{PORT}/"


def get_local(path):
    connection = HTTPConnection("127.0.0.1", PORT, timeout=3)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Another application is using port {PORT}.")
        return response.read()
    finally:
        connection.close()


def existing_monitor():
    try:
        health = json.loads(get_local("/api/health"))
    except ConnectionRefusedError:
        return False
    except (ValueError, UnicodeError):
        raise RuntimeError(f"Another application is using port {PORT}.") from None
    if not isinstance(health, dict) or health.get("app") != "Voltwatch":
        raise RuntimeError(f"Another application is using port {PORT}.")
    return True


def monitor_command():
    if windows_bundle():
        return [sys.executable, "--monitor"]
    # Keep the bundled Mac collector isolated from per-user Python packages.
    isolated = sys.platform == "darwin" and (ROOT / "python").is_dir()
    flags = ["-B", "-s", "-E"] if isolated else []
    return [sys.executable, *flags, str(ROOT / "monitor.py")]


def run_bundled_monitor():
    # PyInstaller's windowed bootloader can leave both standard streams unset.
    # Capture argparse and HTTP server diagnostics in the child itself.
    del sys.argv[1]
    with (
        (data_directory() / "desktop-startup.log").open("w", encoding="utf-8", buffering=1) as log,
        redirect_stdout(log),
        redirect_stderr(log),
    ):
        try:
            import monitor

            monitor.main()
        except Exception as exc:
            print(f"Monitor startup failed: {exc}", file=sys.stderr)
            raise SystemExit(1) from None


def collector(stop, updates):
    process = None
    try:
        if not existing_monitor():
            folder = data_directory()
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            log_path = folder / "desktop-startup.log"
            output = (
                nullcontext(subprocess.DEVNULL)
                if windows_bundle()
                else log_path.open("w", encoding="utf-8")
            )
            with output as log:
                process = subprocess.Popen(
                    monitor_command(),
                    cwd=folder,
                    stdout=log,
                    stderr=log,
                    stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            for _ in range(100):
                if stop.wait(0.1):
                    return
                if existing_monitor():
                    break
                if process.poll() is not None:
                    raise RuntimeError(f"Monitor startup failed. See {log_path}.")
            else:
                raise RuntimeError(f"The local dashboard did not start. See {log_path}.")
        while not stop.is_set():
            if process and process.poll() is not None:
                raise RuntimeError(f"The local monitor stopped. See {log_path}.")
            try:
                reading = json.loads(get_local("/api?hours=1"))
                reading["external_monitor"] = process is None
                updates.put(reading)
            except (OSError, ValueError) as exc:
                # A slow dashboard should never terminate the recording process.
                updates.put({"failure": f"Retrying dashboard connection: {exc}"})
            stop.wait(5)
    except Exception as exc:
        updates.put({"failure": str(exc), "stopped": True})
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait()


THEME_FILE = (
    data_directory() / "theme"
    if sys.platform == "darwin" or windows_bundle()
    else Path.home() / ".voltwatch-theme"
)


def add_theme_control(root, main):
    import tkinter as tk
    from tkinter import messagebox, ttk

    style = ttk.Style(root)
    original = style.theme_use()
    original_bg = root.cget("background")
    dark_bg = "#141b24"
    text = "#e7edf5"
    edge = "#425268"
    style.theme_create(
        "voltwatch-dark",
        parent="clam",
        settings={
            ".": {
                "configure": {"background": dark_bg, "foreground": text, "focuscolor": "#ff9868"}
            },
            "TButton": {
                "configure": {
                    "background": "#263447",
                    "bordercolor": edge,
                    "lightcolor": edge,
                    "darkcolor": edge,
                    "padding": 5,
                },
                "map": {
                    "background": [("pressed", "#354864"), ("active", "#304259")],
                    "bordercolor": [("focus", "#ff9868")],
                },
            },
            "TEntry": {
                "configure": {
                    "fieldbackground": "#263447",
                    "insertcolor": text,
                    "foreground": text,
                },
            },
            "TCombobox": {
                "map": {
                    "fieldbackground": [("readonly", "#263447")],
                    "foreground": [("readonly", text)],
                    "selectbackground": [("readonly", "#263447")],
                    "selectforeground": [("readonly", text)],
                },
            },
            "TCheckbutton": {
                "configure": {
                    "indicatorbackground": "#243249",
                    "indicatorforeground": text,
                    "indicatorcolor": "#243249",
                },
                "map": {
                    "background": [("active", dark_bg)],
                    "indicatorbackground": [("selected", "#ff9868")],
                    "indicatorforeground": [("selected", "#141b24")],
                    "indicatorcolor": [("selected", "#ff9868")],
                },
            },
        },
    )
    try:
        saved = THEME_FILE.read_bytes() == b"dark"
    except OSError:
        saved = False
    dark = tk.BooleanVar(root, value=saved)

    def apply_theme():
        style.theme_use("voltwatch-dark" if dark.get() else original)
        root.configure(background=dark_bg if dark.get() else original_bg)

    def toggle():
        apply_theme()
        try:
            THEME_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            THEME_FILE.write_bytes(b"dark" if dark.get() else b"light")
        except OSError as exc:
            messagebox.showwarning("Could not save theme", str(exc), parent=root)

    apply_theme()
    ttk.Checkbutton(main, text="Dark mode", variable=dark, command=toggle).grid(
        row=0, column=1, sticky="e"
    )


SNMP_FIELDS = (
    ("charge", "Battery charge", "%"),
    ("runtime", "Estimated runtime", " min"),
    ("load", "UPS load", "%"),
    ("input", "Input voltage", " V"),
    ("test", "Last self-test", ""),
    ("replace", "UPS replace-battery alarm", ""),
    ("runtime_test", "Runtime estimation test", ""),
    ("scheduled", "Suggested replacement", ""),
)
USB_FIELDS = (
    ("charge", "Battery charge", "%"),
    ("runtime", "Runtime on battery", " min"),
    ("charging", "Charging", ""),
    ("battery", "Battery health", ""),
    ("source_voltage", "Power source voltage", " V"),
    ("temperature", "Temperature", " °C"),
    ("serial", "Serial number", ""),
    ("scheduled", "Suggested replacement", ""),
)


def mac_window(root, restore):
    # Register the callbacks used by Tk's Aqua event loop, including Dock clicks.
    root.protocol("WM_DELETE_WINDOW", root.withdraw)
    root.createcommand("::tk::mac::ReopenApplication", restore)
    root.createcommand("::tk::mac::Quit", root.destroy)
    root.bind("<Command-w>", lambda event: root.withdraw())


def import_powerchute(root):
    """Read a user-selected export locally. The dashboard remains read-only."""
    import sqlite3
    from tkinter import filedialog, messagebox

    import history
    import monitor
    from powerchute_log import read_log

    options = {}
    if os.name == "nt":
        folder = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        folder /= "APC/PowerChute Serial Shutdown/agent"
        if folder.is_dir():
            options["initialdir"] = str(folder)
    path = filedialog.askopenfilename(
        parent=root,
        title="Select the PowerChute EventLog.txt export for this UPS",
        filetypes=[("Text files", "*.txt"), ("All files", "*")],
        **options,
    )
    if not path:
        return
    title = "Import PowerChute log"
    try:
        log = read_log(Path(path))
    except ValueError as exc:
        messagebox.showerror(title, str(exc), parent=root)
        return
    try:
        state = monitor.load_state(None, False, None)
        if state.demo or state.vendor != "apc":
            raise ValueError
        transfers, events = history.import_powerchute(state.db, log, int(time.time()))
    except (OSError, ValueError, sqlite3.Error):
        messagebox.showerror(
            title,
            "Could not update the event log and outage history. Check the APC connection and try again.",
            parent=root,
        )
        return
    if events or transfers:
        message = (
            f"Imported {transfers} new transfer{'s' if transfers != 1 else ''} and "
            f"{events} new event{'s' if events != 1 else ''}. "
            "Open Event log for activity and Outage history for complete transfers."
        )
    else:
        message = (
            "No new recognized UPS events or complete transfers in the past 90 days. "
            "Previously imported entries are skipped."
        )
    messagebox.showinfo(title, message, parent=root)


def show_window(start_hidden=False):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    if sys.platform == "darwin":
        root.tk.call("tk", "appname", "Voltwatch")
    root.title(TITLE)
    font = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI"
    root.geometry("620x585")
    root.minsize(540, 510)
    if os.name == "nt":
        root.iconbitmap(str(ROOT / "voltwatch.ico"))
    main = ttk.Frame(root, padding=20)
    main.pack(fill="both", expand=True)
    main.columnconfigure((0, 1), weight=1)
    mode = tk.StringVar(value="Starting local monitor…")
    model = tk.StringVar(value="Voltwatch")
    header = ttk.Frame(main)
    header.grid(row=0, column=0, columnspan=2, sticky="ew")
    header.columnconfigure(0, weight=1)
    ttk.Label(header, textvariable=model, font=(font, 19, "bold"), wraplength=330).grid(
        row=0, column=0, sticky="w"
    )
    add_theme_control(root, header)
    connection = ttk.Frame(main)
    connection.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 10))
    connection.columnconfigure(0, weight=1)
    ttk.Label(connection, textvariable=mode, wraplength=350).grid(row=0, column=0, sticky="w")
    setup_button = ttk.Button(connection, text="Connection Setup")
    setup_button.grid(row=0, column=1, sticky="e")
    fields = []
    layout = USB_FIELDS if sys.platform == "darwin" else SNMP_FIELDS
    for i, (_, label, _) in enumerate(layout):
        box = ttk.Frame(main, padding=(0, 4))
        box.grid(row=2 + i // 2, column=i % 2, sticky="ew")
        caption = ttk.Label(box, text=label)
        caption.pack(anchor="w")
        value = tk.StringVar(value="—")
        ttk.Label(box, textvariable=value, font=(font, 14, "bold")).pack(anchor="w")
        fields.append((caption, value))
    status = tk.StringVar(value="")
    ttk.Label(main, textvariable=status, wraplength=445).grid(
        row=6, column=0, columnspan=2, sticky="w", pady=8
    )
    actions = ttk.Frame(main)
    actions.grid(row=7, column=0, columnspan=2, sticky="ew")
    actions.columnconfigure((0, 1, 2), weight=1)
    ttk.Button(actions, text="Open full dashboard", command=lambda: webbrowser.open(URL)).grid(
        row=0, column=0, sticky="w"
    )
    ttk.Button(
        actions, text="Outage history", command=lambda: webbrowser.open(URL + "#outages")
    ).grid(row=0, column=1, sticky="w")
    ttk.Button(actions, text="Event log", command=lambda: webbrowser.open(URL + "#events")).grid(
        row=0, column=2, sticky="w"
    )
    tools = ttk.Frame(main)
    tools.grid(row=8, column=0, columnspan=2, sticky="ew", pady=8)
    tools.columnconfigure((0, 1), weight=1)
    import_button = ttk.Button(
        tools, text="Import PowerChute log…", command=lambda: import_powerchute(root)
    )
    commands = Queue()
    tray = None

    def restore():
        root.deiconify()
        root.lift()
        root.focus_force()

    def close_window():
        if tray:
            root.withdraw()
        else:
            root.iconify()

    if windows_tray:
        from tkinter import messagebox

        def open_folder():
            try:
                os.startfile(data_directory())
            except OSError as exc:
                messagebox.showerror("Cannot open data folder", str(exc), parent=root)

        ttk.Button(actions, text="Show data folder", command=open_folder).grid(
            row=0, column=3, sticky="e"
        )
        try:
            tray = windows_tray.Tray(commands)
        except OSError:
            # Explorer may still be starting at sign-in. Keep recording without waiting
            # for the user to dismiss a dialog, and explain the fallback below.
            tray = None
        root.protocol("WM_DELETE_WINDOW", close_window)
        if tray and start_hidden:
            root.withdraw()
        try:
            enabled = windows_tray.starts_at_login()
        except OSError:
            enabled = False
        login = tk.BooleanVar(value=enabled)

        def toggle_login():
            try:
                windows_tray.set_login(login.get())
            except OSError as exc:
                login.set(not login.get())
                messagebox.showerror("Cannot update startup setting", str(exc), parent=root)

        ttk.Checkbutton(tools, text="Start at sign-in", variable=login, command=toggle_login).grid(
            row=0, column=0, sticky="w"
        )
        def check_updates():
            try:
                subprocess.Popen([str(ROOT / "Voltwatch.Update.exe"), str(os.getpid())])
            except OSError:
                messagebox.showerror("Check for Updates", "Use the Windows installer to restore the updater.", parent=root)

        ttk.Button(tools, text="Check for Updates", command=check_updates).grid(
            row=1, column=0, sticky="w", pady=4
        )
        ttk.Button(tools, text="Exit Voltwatch", command=root.destroy).grid(
            row=0, column=2, sticky="e"
        )
        hint = ttk.Label(
            main,
            text="Closing this window keeps Voltwatch running in the system tray."
            if tray
            else "Tray unavailable. Closing this window minimizes Voltwatch to the taskbar.",
        )
        hint.grid(row=9, column=0, columnspan=2, sticky="w")

    elif sys.platform == "darwin":
        mac_window(root, restore)
        ttk.Button(
            tools,
            text="Show data folder",
            command=lambda: subprocess.Popen(["/usr/bin/open", str(data_directory())]),
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(tools, text="Quit Voltwatch", command=root.destroy).grid(
            row=0, column=2, sticky="e"
        )
        ttk.Label(
            main, text="Close the window to keep recording. Click the Dock icon to reopen."
        ).grid(row=9, column=0, columnspan=2, sticky="w")

    def handle_command(command):
        nonlocal tray
        if command == "menu" and tray:
            command = windows_tray.popup(tray.window)
        if command == "show":
            restore()
        elif command == "dashboard":
            webbrowser.open(URL)
        elif command == "unavailable" and tray:
            tray.close()
            tray = None
            hint.configure(text="Closing this window minimizes Voltwatch to the taskbar.")
            restore()
        elif command == "exit":
            root.destroy()
            return False
        return True

    stop, updates = threading.Event(), Queue()
    worker = threading.Thread(target=collector, args=(stop, updates))
    worker.start()

    setup_window = None
    offer_setup = not start_hidden
    restarting = False

    def profile_saved():
        nonlocal restarting
        # The worker will stop only a collector it launched. Wait for that
        # collector to release its port before starting its replacement.
        restarting = True
        import_button.grid_remove()
        setup_button.state(["disabled"])
        stop.set()
        model.set("Voltwatch")
        mode.set("Applying connection…")
        status.set("Profile saved. Starting live monitoring…")
        for _, value in fields:
            value.set("—")

    def open_setup(demo=False):
        nonlocal setup_window, offer_setup
        from connection_setup import ConnectionSetup

        offer_setup = False
        if setup_window is not None and setup_window.winfo_exists():
            setup_window.lift()
            return
        setup_window = ConnectionSetup(root, profile_saved, demo=demo)

    setup_button.configure(command=open_setup)

    def refresh():
        nonlocal timer, layout, worker, stop, updates, restarting, offer_setup
        if restarting:
            if worker.is_alive():
                timer = root.after(100, refresh)
                return
            stop, updates = threading.Event(), Queue()
            worker = threading.Thread(target=collector, args=(stop, updates))
            worker.start()
            restarting = False
            setup_button.state(["!disabled"])
        try:
            while True:
                if not commands.empty() and not handle_command(commands.get_nowait()):
                    return
                data = updates.get_nowait()
                if data.get("stopped"):
                    restore()
                if (
                    data.get("vendor") == "apc"
                    and not data.get("demo")
                    and not data.get("external_monitor")
                ):
                    import_button.grid(row=0, column=1, sticky="w")
                else:
                    import_button.grid_remove()
                row = (data.get("rows") or [{}])[-1]
                model.set(row.get("model") or "Voltwatch")
                mode.set(
                    "Monitor unavailable"
                    if "failure" in data
                    else (
                        "Demo mode"
                        if data["demo"]
                        else data.get("agent", "PowerChute") + " monitor"
                    )
                    + "  ·  "
                    + (
                        "Awaiting telemetry"
                        if data.get("error")
                        else row.get("status", "Awaiting telemetry")
                    )
                )
                if "vendor" in data:
                    layout = USB_FIELDS if data["vendor"] == "macos" else SNMP_FIELDS
                for (key, label, unit), (caption, value) in zip(layout, fields):
                    caption.configure(text=label)
                    reading = row.get(key)
                    if key == "charging":
                        reading = {True: "Yes", False: "No"}.get(reading)
                    if key == "battery":
                        reading = {2: "Normal", 4: "Fault"}.get(reading)
                    if key == "test":
                        reading = data.get("self_test_display", reading)
                    if key == "scheduled":
                        plan = data.get("battery_plan", {})
                        reading = data.get("schedule_display")
                        if plan.get("estimated_window"):
                            reading = reading.removesuffix(" (estimate)") + "\n" + plan["state"]
                        elif plan.get("due") and plan["state"] != "Scheduled":
                            reading += " · " + plan["state"]
                    if key == "replace":
                        reading = data.get("replace_display")
                    value.set("—" if reading is None else str(reading) + unit)
                timestamp = row.get("t")
                updated = (
                    time.strftime("Last reading %H:%M:%S", time.localtime(timestamp))
                    if timestamp
                    else ""
                )
                if data.get("demo"):
                    updated = (
                        "These are sample readings. Choose Connection Setup to connect your UPS."
                    )
                if data.get("external_monitor"):
                    updated = "Using a separate monitor. Restart it after changing the profile."
                if offer_setup and "demo" in data:
                    offer_setup = False
                    if (
                        data["demo"]
                        and not data.get("external_monitor")
                        and root.state() == "normal"
                    ):
                        open_setup(demo=True)
                status.set(
                    "  ·  ".join(filter(None, [updated, data.get("failure") or data.get("error")]))
                )
        except Empty:
            pass
        timer = root.after(250, refresh)

    timer = root.after(0, refresh)

    def on_destroy(event):
        if event.widget is root:
            root.after_cancel(timer)
            stop.set()

    root.bind("<Destroy>", on_destroy)
    try:
        root.mainloop()
    finally:
        stop.set()
        if tray:
            tray.close()
        worker.join()


def main():
    if windows_bundle():
        prepare_windows_data()
        if sys.argv[1:2] == ["--monitor"]:
            return run_bundled_monitor()
    if os.name == "nt":
        if windows_tray.activate_existing("--tray" in sys.argv):
            return
        ui = ctypes.windll.user32
        ui.FindWindowW.restype = ctypes.c_void_p
        handle = ui.FindWindowW("TkTopLevel", TITLE)
        if handle:
            ui.ShowWindow(ctypes.c_void_p(handle), 9)
            ui.SetForegroundWindow(ctypes.c_void_p(handle))
            return
    show_window("--tray" in sys.argv)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if os.name != "nt":
            raise
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Voltwatch startup", 16)
