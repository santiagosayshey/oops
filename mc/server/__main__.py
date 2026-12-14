"""CLI entrypoint for OOPS Mission Control V5 FastAPI server."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

import uvicorn


def _open_in_browser(url: str) -> bool:
    """Open URL in the user's browser (WSL2-aware, non-blocking)."""
    win_cwd = "/mnt/c" if Path("/mnt/c").is_dir() else None
    candidates: list[tuple[list[str], str | None]] = []

    wslview = shutil.which("wslview")
    if wslview:
        candidates.append(([wslview, url], None))

    pwsh = shutil.which("powershell.exe") or (
        "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        if Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe").exists()
        else None
    )
    if pwsh:
        ps_url = url.replace("'", "''")
        candidates.append(
            ([pwsh, "-NoProfile", "-NonInteractive", "-Command", f"Start-Process '{ps_url}'"], win_cwd)
        )

    explorer = shutil.which("explorer.exe") or (
        "/mnt/c/Windows/explorer.exe" if Path("/mnt/c/Windows/explorer.exe").exists() else None
    )
    if explorer:
        candidates.append(([explorer, url], win_cwd))

    for argv, cwd in candidates:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=cwd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            threading.Thread(target=proc.wait, daemon=True).start()
            return True
        except OSError:
            continue

    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run OOPS Mission Control V5 server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-open", action="store_true", help="Do not open browser automatically.")
    parser.add_argument("--reload", action="store_true", help="Enable uvicorn auto-reload.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{display_host}:{args.port}"
    print(f"OOPS Mission Control V5 -> {url}", flush=True)

    if not args.no_open:
        def _delayed_open() -> None:
            time.sleep(0.8)
            _open_in_browser(url)

        threading.Thread(target=_delayed_open, daemon=True, name="open-browser").start()

    if args.reload:
        target = f"{__package__}.app:app" if __package__ else "server.app:app"
        uvicorn.run(target, host=args.host, port=args.port, reload=True, log_level="warning")
    else:
        from .app import app

        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
