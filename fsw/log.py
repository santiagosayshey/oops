"""Structured flight logging (console INFO + file DEBUG in logs/latest.log) and countdown helpers."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import logging
import math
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


def get_logger(name: str = "fsw") -> logging.Logger:
    """Return a child logger under the 'oops' flight-software hierarchy."""
    if name == ROOT_LOGGER_NAME or name.startswith(f"{ROOT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")


def setup_logging(mission_name: str, verbose: bool = False) -> tuple[logging.Logger, Path]:
    """Configure console (INFO) + file (DEBUG -> logs/latest.log) logging for a mission."""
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
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s [%(name)s] %(message)s", datefmt="%H:%M:%S"))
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
    """Synthesize a clean soft-enveloped 16-bit mono WAV file from (freq_hz, duration_s, gain) segments."""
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
    # Subtle Mission Control countdown pip (880 Hz, 90 ms)
    "tick": [(880.0, 0.09, 0.28)],
    # Crisp T-0 launch / liftoff pip (1320 Hz, 220 ms)
    "go": [(1320.0, 0.22, 0.34)],
    # Pleasant Apollo-style two-tone completion chime (880 -> 1175 Hz)
    "done": [(880.0, 0.10, 0.26), (0.0, 0.03, 0.0), (1174.66, 0.18, 0.30)],
    # Calm two-pulse attention cue for handovers / warnings (660 Hz x2)
    "alert": [(660.0, 0.11, 0.30), (0.0, 0.07, 0.0), (660.0, 0.14, 0.30)],
}


def ensure_sound_files() -> dict[str, Path]:
    """Ensure synthesized WAV sound cues exist in assets/sounds/ (never overwrites custom user WAVs)."""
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
    """Play a WAV file via WSLg PulseAudio (`ffplay` or `paplay`), non-blocking."""
    if not wav_path.exists():
        return False
    ff = shutil.which("ffplay")
    if ff:
        try:
            subprocess.Popen(
                [ff, "-nodisp", "-autoexit", "-loglevel", "quiet", str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            pass
    pa = shutil.which("paplay")
    if pa:
        try:
            subprocess.Popen([pa, str(wav_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    return False


def beep(times: int = 1, gap: float = 0.14, tone: str = "tick") -> None:
    """Play a clean Mission Control WAV cue (tick, go, done, alert); falls back to terminal bell."""
    wav = ensure_sound_files().get(tone, SOUNDS_DIR / "tick.wav")
    for i in range(times):
        if not _play_wav(wav):
            sys.stdout.write("\a")
            sys.stdout.flush()
        if i + 1 < times:
            time.sleep(gap)


def countdown(seconds: int = 5, label: str = "LAUNCH", sound: bool = True) -> None:
    """Run a concise mission-control countdown via the logger."""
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
