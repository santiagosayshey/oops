"""Structured flight logging (colored console INFO + plain file DEBUG in logs/latest.log) and audio cues."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import logging
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import wave

ROOT_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT_DIR / "logs"
SOUNDS_DIR = ROOT_DIR / "assets" / "sounds"
ROOT_LOGGER_NAME = "oops"

_RESET = "\033[0m"
_GREY = "\033[90m"
_MUTED = "\033[38;5;103m"
_CYAN = "\033[36m"
_YELLOW = "\033[33m"
_BOLD_RED = "\033[1;31m"
_BOLD_BLUE = "\033[1;34m"

_LEVEL_STYLE: dict[int, tuple[str, str]] = {
    logging.DEBUG: ("DEBUG", _GREY),
    logging.INFO: ("INFO ", _CYAN),
    logging.WARNING: ("WARN ", _YELLOW),
    logging.ERROR: ("ERROR", _BOLD_RED),
    logging.CRITICAL: ("CRIT ", _BOLD_RED),
}


class ColorConsoleFormatter(logging.Formatter):
    """Tokyo Night-friendly ANSI console formatter with grey timestamps, colored levels, and aligned tags."""

    def __init__(self, use_color: bool = True) -> None:
        super().__init__(datefmt="%H:%M:%S")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, self.datefmt)
        lvl_label, lvl_color = _LEVEL_STYLE.get(record.levelno, (f"{record.levelname:<5s}", ""))
        short = record.name[len(ROOT_LOGGER_NAME) + 1 :] if record.name.startswith(f"{ROOT_LOGGER_NAME}.") else record.name
        tag = f"{short[:9]:<9s}"
        msg = record.getMessage()

        if msg.startswith("=== ") and msg.endswith(" ==="):
            step = msg[4:-4].strip()
            rule = f"── {step} " + "─" * max(4, 38 - len(step))
            if self.use_color:
                body = f"{_BOLD_BLUE}{rule}{_RESET}"
            else:
                body = rule
        elif self.use_color and record.levelno == logging.DEBUG:
            body = f"{_GREY}{msg}{_RESET}"
        elif self.use_color and record.levelno >= logging.ERROR:
            body = f"{_BOLD_RED}{msg}{_RESET}"
        elif self.use_color and record.levelno == logging.WARNING:
            body = f"{_YELLOW}{msg}{_RESET}"
        else:
            body = msg

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            body = f"{body}\n{exc_text}"

        if self.use_color:
            return f"{_GREY}{ts}{_RESET} {lvl_color}{lvl_label}{_RESET} {_MUTED}{tag}{_RESET} {body}"
        return f"{ts} {lvl_label} {tag} {body}"


def _color_enabled(stream) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("OOPS_COLOR") == "1":
        return True
    return bool(getattr(stream, "isatty", lambda: False)())


def get_logger(name: str = "fsw") -> logging.Logger:
    """Return a child logger under the 'oops' flight-software hierarchy."""
    if name == ROOT_LOGGER_NAME or name.startswith(f"{ROOT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")


def setup_logging(mission_name: str, verbose: bool = False) -> tuple[logging.Logger, Path]:
    """Configure colored console (INFO) + plain file (DEBUG -> logs/latest.log) logging."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in mission_name).strip("_") or "mission"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS_DIR / f"{stamp}_{safe}.log"
    latest_path = LOGS_DIR / "latest.log"

    try:
        if latest_path.exists() or latest_path.is_symlink():
            latest_path.unlink()
        latest_path.symlink_to(log_path.name)
    except OSError:
        pass

    root = logging.getLogger(ROOT_LOGGER_NAME)
    root.setLevel(logging.DEBUG)
    root.propagate = False
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(ColorConsoleFormatter(use_color=_color_enabled(sys.stdout)))
    root.addHandler(console)

    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-5s [%(name)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    root.addHandler(file_handler)

    logger = get_logger("mission")
    logger.info("Mission log started: %s (%s)", mission_name, log_path.name)
    return logger, log_path


def teardown_logging() -> None:
    root = logging.getLogger(ROOT_LOGGER_NAME)
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass


def _write_tone_wav(path: Path, segments: list[tuple[float, float, float]], sample_rate: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    fade_n = int(sample_rate * 0.008)
    for freq_hz, dur_s, gain in segments:
        n = max(1, int(sample_rate * dur_s))
        for i in range(n):
            if freq_hz <= 0.0 or gain <= 0.0:
                val = 0
            else:
                env = 1.0
                if fade_n > 0:
                    if i < fade_n:
                        env = i / fade_n
                    elif i > n - fade_n:
                        env = max(0.0, (n - i) / fade_n)
                s = math.sin(2.0 * math.pi * freq_hz * (i / sample_rate))
                val = int(max(-32767, min(32767, 32767 * gain * env * s)))
            frames.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


_TONE_SPECS: dict[str, list[tuple[float, float, float]]] = {
    "tick": [(880.0, 0.09, 0.28)],
    "go": [(1320.0, 0.22, 0.34)],
    "done": [(880.0, 0.10, 0.26), (0.0, 0.03, 0.0), (1174.66, 0.18, 0.30)],
    "alert": [(660.0, 0.11, 0.30), (0.0, 0.07, 0.0), (660.0, 0.14, 0.30)],
}


def ensure_sound_files() -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for name, segments in _TONE_SPECS.items():
        p = SOUNDS_DIR / f"{name}.wav"
        if not p.exists():
            try:
                _write_tone_wav(p, segments)
            except OSError:
                pass
        paths[name] = p
    return paths


def _play_wav(wav_path: Path) -> bool:
    if not wav_path.exists():
        return False
    for binary, args in (
        ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet", str(wav_path)]),
        ("paplay", [str(wav_path)]),
    ):
        exe = shutil.which(binary)
        if exe:
            try:
                subprocess.Popen([exe, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except OSError:
                pass
    return False


def beep(times: int = 1, gap: float = 0.14, tone: str = "tick") -> None:
    wav = ensure_sound_files().get(tone, SOUNDS_DIR / "tick.wav")
    for i in range(times):
        if not _play_wav(wav):
            sys.stdout.write("\a")
            sys.stdout.flush()
        if i + 1 < times:
            time.sleep(gap)


def countdown(seconds: int = 5, label: str = "LAUNCH", sound: bool = True) -> None:
    if seconds <= 0:
        return
    log = get_logger("countdown")
    log.info("%s in T-%ds", label, seconds)
    for t in range(seconds, 0, -1):
        log.info("T-%d", t)
        if sound:
            beep(1, tone="tick")
        time.sleep(1.0)
    log.info("T-0 — %s", label)
    if sound:
        beep(1, tone="go")


class _TeeStream:
    def __init__(self, primary, logfile):
        self.primary = primary
        self.logfile = logfile

    def write(self, data: str) -> int:
        self.primary.write(data)
        self.logfile.write(data)
        self.logfile.flush()
        return len(data)

    def flush(self) -> None:
        self.primary.flush()
        self.logfile.flush()

    def isatty(self) -> bool:
        return getattr(self.primary, "isatty", lambda: False)()


@contextmanager
def mission_log(mission_name: str):
    """Legacy tee context manager kept for standalone CLI tools."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in mission_name).strip("_") or "mission"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS_DIR / f"{stamp}_{safe}.log"
    latest_path = LOGS_DIR / "latest.log"

    orig_out, orig_err = sys.stdout, sys.stderr
    with open(log_path, "w", encoding="utf-8") as lf:
        lf.write(f"=== OOPS FLIGHT LOG: {mission_name} ({datetime.now().isoformat(timespec='seconds')}) ===\n")
        lf.flush()
        try:
            if latest_path.exists() or latest_path.is_symlink():
                latest_path.unlink()
            latest_path.symlink_to(log_path.name)
        except OSError:
            pass
        sys.stdout = _TeeStream(orig_out, lf)
        sys.stderr = _TeeStream(orig_err, lf)
        try:
            yield log_path
        finally:
            sys.stdout = orig_out
            sys.stderr = orig_err
