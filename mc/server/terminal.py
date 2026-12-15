"""Persistent PTY terminal manager for OOPS Mission Control V5.2 (CapCom)."""

from __future__ import annotations

import asyncio
import codecs
from collections import deque
import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import struct
import subprocess
import termios
import time
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent.parent

DEFAULT_COLS = 120
DEFAULT_ROWS = 32
MIN_COLS = 20
MAX_COLS = 500
MIN_ROWS = 5
MAX_ROWS = 200
MAX_SCROLLBACK_CHARS = 256 * 1024
READ_CHUNK_BYTES = 8192
SUBSCRIBER_QUEUE_MAX = 512

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def is_allowed_origin(origin: str | None) -> bool:
    """Allow missing Origin (same-origin / CLI clients) or loopback origins only."""
    if origin is None:
        return True
    cleaned = origin.strip()
    if not cleaned:
        return True
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return host in _LOCAL_HOSTS


def resolve_shell() -> str:
    """Prefer /usr/bin/zsh, falling back to zsh on PATH, $SHELL, or /bin/bash."""
    preferred = "/usr/bin/zsh"
    if os.path.isfile(preferred) and os.access(preferred, os.X_OK):
        return preferred
    found_zsh = shutil.which("zsh")
    if found_zsh:
        return found_zsh
    env_shell = os.environ.get("SHELL")
    if env_shell and os.path.isfile(env_shell) and os.access(env_shell, os.X_OK):
        return env_shell
    return "/bin/bash"


def _set_winsize(fd: int, cols: int, rows: int) -> None:
    packed = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, packed)


def _make_preexec(slave_fd: int):
    def _setup_controlling_tty() -> None:
        os.setsid()
        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)

    return _setup_controlling_tty


class TerminalManager:
    """Owns a single persistent interactive PTY session (`capcom`) across WS reconnects."""

    def __init__(
        self,
        *,
        cwd: Path | str | None = None,
        shell: str | None = None,
        cols: int = DEFAULT_COLS,
        rows: int = DEFAULT_ROWS,
    ) -> None:
        self._cwd = Path(cwd) if cwd is not None else ROOT
        self._shell = shell or resolve_shell()
        self._cols = max(MIN_COLS, min(MAX_COLS, int(cols)))
        self._rows = max(MIN_ROWS, min(MAX_ROWS, int(rows)))

        self._loop: asyncio.AbstractEventLoop | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._exit_code: int | None = None
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

        self._scrollback: deque[str] = deque()
        self._scrollback_len = 0
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        if self._master_fd is not None:
            try:
                loop.add_reader(self._master_fd, self._on_master_readable)
            except Exception:
                pass

    def _get_loop(self) -> asyncio.AbstractEventLoop | None:
        if self._loop is not None and not self._loop.is_closed():
            return self._loop
        try:
            loop = asyncio.get_running_loop()
            self._loop = loop
            return loop
        except RuntimeError:
            return None

    def is_alive(self) -> bool:
        if self._proc is None:
            return False
        rc = self._proc.poll()
        if rc is not None:
            self._exit_code = rc
            return False
        return True

    def status(self) -> dict[str, Any]:
        alive = self.is_alive()
        pid = self._proc.pid if (self._proc is not None and alive) else None
        return {
            "alive": alive,
            "pid": pid,
            "shell": self._shell,
            "cols": self._cols,
            "rows": self._rows,
            "exit_code": None if alive else self._exit_code,
        }

    def ensure_started(self) -> dict[str, Any]:
        """Start the interactive PTY shell if not currently running."""
        if self.is_alive() and self._master_fd is not None:
            return self.status()
        self._cleanup_dead_handles()
        self._spawn()
        return self.status()

    def restart(self) -> dict[str, Any]:
        """Terminate any existing PTY process group and spawn a clean shell."""
        self._terminate_current()
        self._scrollback.clear()
        self._scrollback_len = 0
        self._exit_code = None
        self._spawn()
        st = self.status()
        self._broadcast({"type": "status", **st})
        return st

    def shutdown(self) -> None:
        """Cleanly terminate the PTY process group on application shutdown."""
        self._terminate_current()
        self._subscribers.clear()

    def subscribe_with_replay(self) -> tuple[asyncio.Queue[dict[str, Any]], dict[str, Any], str]:
        """Register a WebSocket subscriber and atomically snapshot status + scrollback."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_MAX)
        self._subscribers.add(q)
        replay = "".join(self._scrollback)
        return q, self.status(), replay

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def resize(self, cols: int, rows: int) -> dict[str, Any]:
        clamped_cols = max(MIN_COLS, min(MAX_COLS, int(cols)))
        clamped_rows = max(MIN_ROWS, min(MAX_ROWS, int(rows)))
        changed = clamped_cols != self._cols or clamped_rows != self._rows
        self._cols = clamped_cols
        self._rows = clamped_rows
        if self._master_fd is not None and self.is_alive():
            try:
                _set_winsize(self._master_fd, self._cols, self._rows)
            except OSError:
                pass
        st = self.status()
        if changed:
            self._broadcast({"type": "status", **st})
        return st

    def write(self, data: str) -> bool:
        """Write UTF-8 input bytes to the live PTY master fd."""
        if not data or self._master_fd is None or not self.is_alive():
            return False
        raw = data.encode("utf-8", errors="replace")
        view = memoryview(raw)
        written = 0
        deadline = time.monotonic() + 1.0
        while written < len(raw):
            fd = self._master_fd
            if fd is None:
                return False
            try:
                n = os.write(fd, view[written:])
                if n <= 0:
                    return False
                written += n
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                try:
                    select.select([], [fd], [], min(0.05, remaining))
                except (OSError, ValueError):
                    return False
            except OSError:
                return False
        return True

    # ------------------------------------------------------------------
    # Internal PTY lifecycle & streaming
    # ------------------------------------------------------------------

    def _spawn(self) -> None:
        master_fd, slave_fd = pty.openpty()
        try:
            try:
                _set_winsize(slave_fd, self._cols, self._rows)
            except OSError:
                pass

            env = os.environ.copy()
            env["TERM"] = "xterm-256color"
            env["COLORTERM"] = "truecolor"
            env["OOPS_CAPCOM"] = "1"
            if "HOME" not in env:
                env["HOME"] = str(Path.home())

            argv = [self._shell, "-i"]
            proc = subprocess.Popen(
                argv,
                cwd=str(self._cwd),
                env=env,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                preexec_fn=_make_preexec(slave_fd),
            )
        except Exception:
            try:
                os.close(master_fd)
            except OSError:
                pass
            try:
                os.close(slave_fd)
            except OSError:
                pass
            raise

        try:
            os.close(slave_fd)
        except OSError:
            pass

        os.set_blocking(master_fd, False)
        self._proc = proc
        self._master_fd = master_fd
        self._exit_code = None
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

        loop = self._get_loop()
        if loop is not None:
            loop.add_reader(master_fd, self._on_master_readable)

    def _on_master_readable(self) -> None:
        fd = self._master_fd
        if fd is None:
            return
        chunks: list[bytes] = []
        eof = False
        while True:
            try:
                data = os.read(fd, READ_CHUNK_BYTES)
                if not data:
                    eof = True
                    break
                chunks.append(data)
                if len(chunks) >= 16:
                    break
            except BlockingIOError:
                break
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                eof = True
                break

        if chunks:
            raw = b"".join(chunks)
            text = self._decoder.decode(raw, final=False)
            if text:
                self._append_scrollback(text)
                self._broadcast({"type": "output", "data": text})

        if eof:
            tail = self._decoder.decode(b"", final=True)
            if tail:
                self._append_scrollback(tail)
                self._broadcast({"type": "output", "data": tail})
            self._handle_eof()

    def _handle_eof(self) -> None:
        self._remove_reader_and_close_fd()
        if self._proc is not None:
            rc = self._proc.poll()
            if rc is None:
                try:
                    rc = self._proc.wait(timeout=0.3)
                except subprocess.TimeoutExpired:
                    rc = self._proc.poll()
            self._exit_code = rc
        self._broadcast({"type": "status", **self.status()})

    def _remove_reader_and_close_fd(self) -> None:
        fd = self._master_fd
        self._master_fd = None
        if fd is None:
            return
        loop = self._get_loop()
        if loop is not None:
            try:
                loop.remove_reader(fd)
            except Exception:
                pass
        try:
            os.close(fd)
        except OSError:
            pass

    def _cleanup_dead_handles(self) -> None:
        if self._proc is not None and self._proc.poll() is not None:
            self._exit_code = self._proc.returncode
            self._proc = None
        self._remove_reader_and_close_fd()

    def _terminate_current(self) -> None:
        self._remove_reader_and_close_fd()
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if proc.poll() is not None:
            self._exit_code = proc.returncode
            return

        pgid = proc.pid
        try:
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except OSError:
            try:
                proc.terminate()
            except OSError:
                pass

        deadline = time.monotonic() + 0.6
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self._exit_code = proc.returncode
                return
            time.sleep(0.03)

        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass

        try:
            self._exit_code = proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            self._exit_code = proc.poll()

    def _append_scrollback(self, text: str) -> None:
        if not text:
            return
        if len(text) >= MAX_SCROLLBACK_CHARS:
            trimmed = text[-MAX_SCROLLBACK_CHARS:]
            self._scrollback.clear()
            self._scrollback.append(trimmed)
            self._scrollback_len = len(trimmed)
            return
        self._scrollback.append(text)
        self._scrollback_len += len(text)
        while self._scrollback_len > MAX_SCROLLBACK_CHARS and self._scrollback:
            oldest = self._scrollback.popleft()
            self._scrollback_len -= len(oldest)

    def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._subscribers:
            return
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass
