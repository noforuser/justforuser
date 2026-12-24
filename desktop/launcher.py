"""Desktop entry point: embedded FastAPI server plus a native WebView window.

Usage: justforuser.exe [--project DIR] [--require-auth] [--headless-smoke]
"""
from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

APP_NAME = "justforuser"
APP_VERSION = "0.4.0"
WINDOW_TITLE = "justforuser — Architecture & Blast Radius Studio"
HOST = "127.0.0.1"
# Browser storage (colors, language, license acceptance) is keyed by origin,
# so the window keeps one port across launches and only falls back if it is busy.
PREFERRED_PORT = 47615
# WebView2 Evergreen Runtime product id
_WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

log = logging.getLogger("jfu.desktop")


def _data_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    candidates = [Path(local) / APP_NAME] if local else []
    candidates.append(Path.home() / f".{APP_NAME}")
    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    raise RuntimeError("No writable application data directory")


def _setup_streams(data_dir: Path) -> bool:
    """Give windowed builds real stdio streams. Returns True if stdout was missing."""
    had_no_stdout = sys.stdout is None
    log_path = data_dir / "desktop.log"
    try:
        if log_path.stat().st_size > 2_000_000:
            log_path.unlink()
    except OSError:
        pass
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives as long as the process
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    logging.basicConfig(
        filename=log_path,
        encoding="utf-8",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    return had_no_stdout


def _emit(line: str, windowed: bool) -> None:
    """Print a machine-readable line, even from a --noconsole build with redirected output."""
    if windowed and os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.restype = wintypes.HANDLE
        kernel32.WriteFile.argtypes = [
            wintypes.HANDLE,
            ctypes.c_char_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        data = (line + "\n").encode("utf-8")
        written = wintypes.DWORD()
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        if handle and kernel32.WriteFile(handle, data, len(data), ctypes.byref(written), None):
            return
    print(line, flush=True)


def _message_box(text: str) -> None:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x40)
    else:
        print(text, file=sys.stderr)


def _bind_socket(preferred: int) -> socket.socket:
    """Bind before starting uvicorn so no other process can take the port in between."""
    for port in (preferred, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
            return sock
        except OSError:
            sock.close()
    raise RuntimeError("Could not bind a local port")


def _get_json(url: str) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=30) as res:
        return res.status, json.load(res)


def _wait_ready(base_url: str, thread: threading.Thread, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not thread.is_alive():
            raise RuntimeError("Embedded server stopped during startup")
        try:
            if _get_json(f"{base_url}/api/about")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(0.1)
    raise RuntimeError("Embedded server did not become ready in time")


def _initial_project(explicit: str | None) -> Path | None:
    """Start completely blank ('ham') by default; only preload when --project is explicitly passed."""
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_dir():
            raise RuntimeError(f"Project directory not found: {explicit}")
        return path
    return None


def _tk_pick_folder() -> str | None:
    import tkinter
    from tkinter import filedialog

    root = tkinter.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        return filedialog.askdirectory(parent=root, mustexist=True) or None
    finally:
        root.destroy()


def _pick_folder() -> str | None:
    try:
        import webview

        if webview.windows:
            kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
            chosen = webview.windows[0].create_file_dialog(kind)
            if not chosen:
                return None
            return chosen if isinstance(chosen, str) else chosen[0]
    except Exception:
        log.exception("Native folder dialog failed; falling back to Tk")
    return _tk_pick_folder()


def _has_webview2() -> bool:
    if os.name != "nt":
        return True
    import winreg

    for hive, prefix in (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
        (winreg.HKEY_CURRENT_USER, "Software"),
    ):
        try:
            with winreg.OpenKey(hive, f"{prefix}\\{_WEBVIEW2_CLIENT}") as key:
                version, _ = winreg.QueryValueEx(key, "pv")
                if version and version != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def _run_webview(url: str, data_dir: Path) -> None:
    # Without WebView2, pywebview would silently use MSHTML, which cannot run the UI.
    if not _has_webview2():
        raise RuntimeError("Microsoft Edge WebView2 Runtime is not installed")
    import webview

    webview.create_window(
        WINDOW_TITLE,
        url,
        width=1440,
        height=900,
        min_size=(1024, 680),
        background_color="#09090b",
        text_select=True,
    )
    # pywebview defaults to private mode, which would discard localStorage on exit.
    webview.start(private_mode=False, storage_path=str(data_dir / "webview"))


def _find_edge() -> str | None:
    found = shutil.which("msedge")
    if found:
        return found
    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            exe = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if exe.is_file():
                return str(exe)
    return None


def _run_browser_fallback(url: str, data_dir: Path) -> None:
    """Block until the user is done with an Edge app window or the default browser."""
    edge = _find_edge()
    if edge:
        # A dedicated profile keeps this Edge process alive until its window closes.
        proc = subprocess.run(
            [
                edge,
                f"--app={url}",
                f"--user-data-dir={data_dir / 'edge-profile'}",
                "--no-first-run",
                "--window-size=1440,900",
            ],
            check=False,
        )
        if proc.returncode == 0:
            return
    webbrowser.open(url)
    _message_box(f"justforuser is running at {url}\n\nClick OK to stop it.")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_NAME, description=WINDOW_TITLE)
    parser.add_argument("--project", help="directory to analyze")
    parser.add_argument("--require-auth", action="store_true", help="require a local account")
    parser.add_argument("--headless-smoke", action="store_true", help="boot, self-check and exit")
    return parser.parse_args(argv)


def _run(args: argparse.Namespace, data_dir: Path, windowed: bool) -> None:
    import uvicorn
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    from server.app import create_app

    require_auth = args.require_auth and not args.headless_smoke
    if require_auth:
        # Otherwise the one-click demo login would bypass the requested protection.
        os.environ["JFU_DEMO_LOGIN"] = "0"

    app = create_app(
        _initial_project(args.project),
        db_path=data_dir / "security.db",
        require_auth=require_auth,
        public_demo=False,
        desktop_mode=True,
    )
    # Blocks DNS-rebinding: web pages must not reach the local API under their own host name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])
    app.state.pick_folder = _pick_folder

    sock = _bind_socket(0 if args.headless_smoke else PREFERRED_PORT)
    base_url = f"http://{HOST}:{sock.getsockname()[1]}"
    # log_config=None: uvicorn's default formatter calls isatty() on streams that
    # do not exist in --noconsole builds. Explicit loop/http avoid lazy imports.
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            log_config=None,
            access_log=False,
            loop="asyncio",
            http="h11",
            ws="none",
            lifespan="off",
        )
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        _wait_ready(base_url, thread)
        log.info("Serving at %s", base_url)
        if args.headless_smoke:
            about_status, about = _get_json(f"{base_url}/api/about")
            analysis_status, analysis = _get_json(f"{base_url}/api/analysis")
            if about_status != 200 or analysis_status != 200:
                raise RuntimeError(f"Smoke check failed: about={about_status} analysis={analysis_status}")
            _emit(
                json.dumps(
                    {
                        "ok": True,
                        "version": about["version"],
                        "edition": about["edition"],
                        "license_bytes": len(about["license_text"]),
                        "empty": bool(analysis.get("empty")),
                        "nodes": len(analysis["nodes"]),
                        "web_ui": _has_web_ui(),
                    }
                ),
                windowed,
            )
            return
        try:
            _run_webview(base_url, data_dir)
        except Exception:
            log.exception("WebView window unavailable; using browser fallback")
            _run_browser_fallback(base_url, data_dir)
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def _has_web_ui() -> bool:
    from server.app import WEB_DIST

    return (WEB_DIST / "index.html").is_file()


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    data_dir = _data_dir()
    windowed = _setup_streams(data_dir)
    args = _parse_args(argv)
    try:
        _run(args, data_dir, windowed)
        return 0
    except Exception as exc:
        log.exception("Fatal error")
        if args.headless_smoke:
            _emit(json.dumps({"ok": False, "version": APP_VERSION, "error": str(exc)}), windowed)
        else:
            _message_box(f"justforuser could not start:\n{exc}\n\nLog: {data_dir / 'desktop.log'}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
