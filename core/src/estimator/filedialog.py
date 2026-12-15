"""Native Windows Open and Save As dialogs, started in the application's folder.

The interface runs in a browser window, which cannot hand a full file path to
the core. The core therefore shows the standard Windows file dialog itself,
owned by the window in front so it appears on top of the Estimator window.
"""

from __future__ import annotations

import sys
from pathlib import Path

FILTER = "Estimator projects (*.estimator)\0*.estimator\0All files (*.*)\0*.*\0\0"


def application_folder() -> Path:
    """The folder of Estimator.exe, or Documents/Estimator when run from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    home = Path.home()
    docs = home / "Documents"
    return (docs if docs.exists() else home) / "Estimator"


def available() -> bool:
    return sys.platform == "win32"


def choose(kind: str, start: str | None = None, suggested: str = "") -> str | None:
    """Show the Open ("open") or Save As ("save") dialog; return the path or None if cancelled."""
    if not available():
        raise RuntimeError("The file dialog is only available on Windows.")
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE), ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR), ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", wintypes.LPARAM),
            ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    folder = Path(start) if start and Path(start).is_dir() else application_folder()
    folder.mkdir(parents=True, exist_ok=True)
    buf = ctypes.create_unicode_buffer(suggested, 4096)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = ctypes.windll.user32.GetForegroundWindow()
    ofn.lpstrFilter = FILTER
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = 4096
    ofn.lpstrInitialDir = str(folder)
    ofn.lpstrDefExt = "estimator"
    OFN_OVERWRITEPROMPT, OFN_PATHMUSTEXIST, OFN_FILEMUSTEXIST, OFN_NOCHANGEDIR = 0x2, 0x800, 0x1000, 0x8
    if kind == "open":
        ofn.lpstrTitle = "Open Project"
        ofn.Flags = OFN_PATHMUSTEXIST | OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    else:
        ofn.lpstrTitle = "Save New Project As"
        ofn.Flags = OFN_PATHMUSTEXIST | OFN_OVERWRITEPROMPT | OFN_NOCHANGEDIR
        ok = ctypes.windll.comdlg32.GetSaveFileNameW(ctypes.byref(ofn))
    return buf.value if ok and buf.value else None
