"""Windows notification icon. Tk dispatches messages for this thread's hidden window."""

import ctypes as c
import subprocess
import sys
import winreg
from ctypes import wintypes as w
from pathlib import Path

from settings import windows_bundle

user = c.WinDLL("user32", use_last_error=True)
shell = c.WinDLL("shell32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
WndProc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
CLASS_NAME = "VoltwatchTrayWindow"
CALLBACK = 0x8001
RESTORE = 0x8002
TASKBAR_CREATED = user.RegisterWindowMessageW("TaskbarCreated")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ROOT = Path(__file__).resolve().parent
START_COMMAND = subprocess.list2cmdline(
    [sys.executable, "--tray"]
    if windows_bundle()
    else [str(Path(sys.executable).with_name("pythonw.exe")), str(ROOT / "desktop.pyw"), "--tray"]
)


def starts_at_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, "Voltwatch")[0] == START_COMMAND
    except FileNotFoundError:
        return False


def set_login(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, "Voltwatch", 0, winreg.REG_SZ, START_COMMAND)
        elif starts_at_login():
            winreg.DeleteValue(key, "Voltwatch")


class WindowClass(c.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("proc", WndProc),
        ("class_extra", c.c_int),
        ("window_extra", c.c_int),
        ("instance", w.HINSTANCE),
        ("icon", w.HICON),
        ("cursor", w.HANDLE),
        ("brush", w.HBRUSH),
        ("menu", w.LPCWSTR),
        ("name", w.LPCWSTR),
    ]


class IconData(c.Structure):
    # NOTIFYICONDATAW version 1, including the original 64-character tooltip.
    _fields_ = [
        ("size", w.DWORD),
        ("window", w.HWND),
        ("id", w.UINT),
        ("flags", w.UINT),
        ("message", w.UINT),
        ("icon", w.HICON),
        ("tip", w.WCHAR * 64),
    ]


def api(function, result, *arguments):
    function.restype = result
    function.argtypes = arguments
    return function


find_window = api(user.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)
post = api(user.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
default_proc = api(user.DefWindowProcW, c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
create = api(
    user.CreateWindowExW,
    w.HWND,
    w.DWORD,
    w.LPCWSTR,
    w.LPCWSTR,
    w.DWORD,
    c.c_int,
    c.c_int,
    c.c_int,
    c.c_int,
    w.HWND,
    w.HMENU,
    w.HINSTANCE,
    w.LPVOID,
)
load_icon = api(user.LoadImageW, w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT)
notify = api(shell.Shell_NotifyIconW, w.BOOL, w.DWORD, c.POINTER(IconData))
foreground = api(user.SetForegroundWindow, w.BOOL, w.HWND)
destroy = api(user.DestroyWindow, w.BOOL, w.HWND)
destroy_icon = api(user.DestroyIcon, w.BOOL, w.HICON)
module = api(kernel.GetModuleHandleW, w.HMODULE, w.LPCWSTR)


def activate_existing(silent):
    window = find_window(CLASS_NAME, None)
    return bool(window and (silent or post(window, RESTORE, 0, 0)))


class Tray:
    def __init__(self, commands):
        self.commands = commands
        self.callback = WndProc(self.dispatch)
        self.cls = WindowClass(proc=self.callback, instance=module(None), name=CLASS_NAME)
        if not user.RegisterClassW(c.byref(self.cls)):
            raise c.WinError(c.get_last_error())
        self.window = create(
            0, CLASS_NAME, "Voltwatch", 0, 0, 0, 0, 0, None, None, self.cls.instance, None
        )
        if not self.window:
            raise c.WinError(c.get_last_error())
        icon = load_icon(None, str(ROOT / "voltwatch.ico"), 1, 0, 0, 0x10 | 0x40)
        self.data = IconData(
            IconData.tip.offset + 128, self.window, 1, 7, CALLBACK, icon, "Voltwatch"
        )
        if not icon or not notify(0, c.byref(self.data)):
            self.close()
            raise OSError("Windows could not add the Voltwatch tray icon.")

    def dispatch(self, hwnd, message, key, value):
        if message == RESTORE:
            self.commands.put("show")
        elif message == CALLBACK:
            if value == 0x202:  # WM_LBUTTONUP
                self.commands.put("show")
            elif value == 0x205:  # WM_RBUTTONUP
                self.commands.put("menu")
        elif message == TASKBAR_CREATED and hasattr(self, "data"):
            if not notify(0, c.byref(self.data)):
                self.commands.put("unavailable")
        else:
            return default_proc(hwnd, message, key, value)
        return 0

    def close(self):
        notify(2, c.byref(self.data))
        destroy(self.window)
        if self.data.icon:
            destroy_icon(self.data.icon)


def popup(window):
    create_menu = api(user.CreatePopupMenu, w.HMENU)
    append = api(user.AppendMenuW, w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
    track = api(
        user.TrackPopupMenu, w.UINT, w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int, w.HWND, w.LPVOID
    )
    release = api(user.DestroyMenu, w.BOOL, w.HMENU)
    menu = create_menu()
    if not menu:
        return "show"
    try:
        append(menu, 0, 1, "Open Voltwatch")
        append(menu, 0, 2, "Open dashboard")
        append(menu, 0x800, 0, None)
        append(menu, 0, 3, "Exit Voltwatch")
        point = w.POINT()
        user.GetCursorPos(c.byref(point))
        foreground(window)
        # TPM_RETURNCMD | TPM_RIGHTBUTTON
        choice = track(menu, 0x102, point.x, point.y, 0, window, None)
        post(window, 0, 0, 0)
        return {1: "show", 2: "dashboard", 3: "exit"}.get(choice)
    finally:
        release(menu)
