"""Start Estimator: the local server plus a browser window in app mode.

    estimator                      open the start page
    estimator "C:/Tenders/Granite.estimator"
    estimator --no-browser --port 8765

The window is Microsoft Edge or Google Chrome in app mode (no tabs, no address bar).
The session token travels in the address fragment, which is never sent over the network.
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from .server import create_app

WINDOW_GONE_AFTER = 45  # seconds without a heartbeat from the window


def ui_directory() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    for c in (base / "ui" / "dist", base / "ui_dist", Path(__file__).resolve().parent / "ui_dist"):
        if (c / "index.html").exists():
            return c
    return None


PREFERRED_PORT = 8730  # the same address every time, so the window keeps its layout choices between runs


def free_port(preferred: int = PREFERRED_PORT) -> int:
    for want in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", want))
            except OSError:
                continue
            return s.getsockname()[1]
    raise OSError("no free port")


def browser_command() -> list[str] | None:
    candidates = []
    if os.name == "nt":
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                candidates += [Path(root) / "Microsoft/Edge/Application/msedge.exe",
                               Path(root) / "Google/Chrome/Application/chrome.exe"]
    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    candidates.append(mac)
    for c in candidates:
        if c.exists():
            return [str(c)]
    return None


def open_window(url: str) -> None:
    cmd = browser_command()
    if cmd:
        profile = app_data() / "Browser"
        profile.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([*cmd, f"--app={url}", f"--user-data-dir={profile}", "--start-maximized",
                          "--no-first-run", "--no-default-browser-check"])
    else:
        webbrowser.open(url)


def app_data() -> Path:
    d = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".estimator")) / "Estimator"
    d.mkdir(parents=True, exist_ok=True)
    return d


def main(argv: list[str] | None = None) -> int:
    # The Windows executable has no console: write output to a log file instead
    if sys.stdout is None or sys.stderr is None:
        log = open(app_data() / "estimator.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    ap = argparse.ArgumentParser(prog="estimator", description="Estimator: mining estimating application")
    ap.add_argument("project", nargs="?", help="project file to open (.estimator)")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--author", default=None, help="name recorded in the audit trail")
    args = ap.parse_args(argv)

    token = secrets.token_urlsafe(24)
    try:
        author = args.author or getpass.getuser()
    except Exception:
        author = "Estimator User"
    app = create_app(token=token, author=author, ui_dir=ui_directory(), project_path=args.project)
    port = args.port or free_port()
    url = f"http://127.0.0.1:{port}/#token={token}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    print(f"Estimator is running at {url}", flush=True)
    print("Close the Estimator window to stop it.", flush=True)
    if not args.no_browser:
        open_window(url)
    state = app.state.estimator
    state.last_seen = time.monotonic() + 60  # time for the window to open
    try:
        while thread.is_alive():
            thread.join(0.5)
            # The window sends a heartbeat; when it has been closed, Estimator stops
            if not args.no_browser and time.monotonic() - state.last_seen > WINDOW_GONE_AFTER:
                server.should_exit = True
    except KeyboardInterrupt:
        server.should_exit = True
        thread.join(5)
    if state.project is not None:
        state.project.close()
    return 0


if __name__ == "__main__":
    # The Monte Carlo workers start as copies of this program: let a copy run its work, not the application.
    import multiprocessing

    multiprocessing.freeze_support()
    raise SystemExit(main())
