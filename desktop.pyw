"""Windows desktop window for the local Voltwatch monitor."""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.client import HTTPConnection
from pathlib import Path
from queue import Empty, Queue

from settings import dashboard_port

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


def collector(stop, updates):
    process = None
    try:
        if not existing_monitor():
            log_path = ROOT / "desktop-startup.log"
            with log_path.open("w", encoding="utf-8") as log:
                process = subprocess.Popen(
                    [sys.executable, str(ROOT / "monitor.py")],
                    cwd=ROOT,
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
                    raise RuntimeError(
                        "Monitor startup failed. See desktop-startup.log in the Voltwatch folder."
                    )
            else:
                raise RuntimeError("The local dashboard did not start. See desktop-startup.log.")
        while not stop.is_set():
            if process and process.poll() is not None:
                raise RuntimeError("The local monitor stopped. See desktop-startup.log.")
            updates.put(json.loads(get_local("/api?hours=1")))
            stop.wait(5)
    except Exception as exc:
        updates.put({"failure": str(exc)})
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait()


def show_window():
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(TITLE)
    root.geometry("590x460")
    root.minsize(490, 430)
    if os.name == "nt":
        root.iconbitmap(str(ROOT / "voltwatch.ico"))
    main = ttk.Frame(root, padding=20)
    main.pack(fill="both", expand=True)
    main.columnconfigure((0, 1), weight=1)
    mode = tk.StringVar(value="Starting local monitor…")
    model = tk.StringVar(value="Voltwatch")
    ttk.Label(main, textvariable=model, font=("Segoe UI", 19, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w"
    )
    ttk.Label(main, textvariable=mode).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))
    fields = {}
    for i, (key, label, unit) in enumerate(
        (
            ("charge", "Battery charge", "%"),
            ("runtime", "Estimated runtime", " min"),
            ("load", "UPS load", "%"),
            ("input", "Input voltage", " V"),
            ("test", "Last self-test", ""),
            ("replace", "UPS replace-battery alarm", ""),
            ("runtime_test", "Runtime estimation test", ""),
            ("scheduled", "Suggested replacement", ""),
        )
    ):
        box = ttk.Frame(main, padding=(0, 4))
        box.grid(row=2 + i // 2, column=i % 2, sticky="ew")
        ttk.Label(box, text=label).pack(anchor="w")
        value = tk.StringVar(value="—")
        ttk.Label(box, textvariable=value, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        fields[key] = (value, unit)
    status = tk.StringVar(value="")
    ttk.Label(main, textvariable=status, wraplength=445).grid(
        row=6, column=0, columnspan=2, sticky="w", pady=8
    )
    button = ttk.Button(main, text="Open full dashboard", command=lambda: webbrowser.open(URL))
    button.grid(row=7, column=0, sticky="w")
    ttk.Button(main, text="Outage history", command=lambda: webbrowser.open(URL + "#outages")).grid(
        row=7, column=1, sticky="w"
    )
    stop, updates = threading.Event(), Queue()
    worker = threading.Thread(target=collector, args=(stop, updates))
    worker.start()

    def refresh():
        nonlocal timer
        try:
            while True:
                data = updates.get_nowait()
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
                    + row.get("status", "Awaiting telemetry")
                )
                for key, (value, unit) in fields.items():
                    reading = row.get(key)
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
        worker.join()


if __name__ == "__main__":
    try:
        if os.name == "nt":
            ui = ctypes.windll.user32
            ui.FindWindowW.restype = ctypes.c_void_p
            handle = ui.FindWindowW("TkTopLevel", TITLE)
            if handle:
                ui.ShowWindow(ctypes.c_void_p(handle), 9)
                ui.SetForegroundWindow(ctypes.c_void_p(handle))
                sys.exit(0)
        show_window()
    except Exception as exc:
        if os.name != "nt":
            raise
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Voltwatch startup", 16)
