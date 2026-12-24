"""Structured flight logging (colored console INFO + plain file DEBUG in logs/latest.log) and audio cues."""

from __future__ import annotations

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
import uuid
import wave

ROOT_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT_DIR / "logs"
MISSIONS_DIR = ROOT_DIR / "missions"
ARCHIVE_MISSION_DIR = MISSIONS_DIR / "archive"
MISSION_DIR_ENV = "OOPS_MISSION_DIR"
_RESERVED_MISSION_SUBDIRS: frozenset[str] = frozenset({"archive", "logs", "screenshots", "reports"})
SOUNDS_DIR = ROOT_DIR / "assets" / "sounds"
ROOT_LOGGER_NAME = "oops"

_RESET = "\033[0m"
_GREY = "\033[90m"
_MUTED = "\033[38;5;103m"
_CYAN = "\033[36m"
_GREEN = "\033[32m"
_BLUE = "\033[94m"
_YELLOW = "\033[33m"
_BOLD_RED = "\033[1;31m"
_BOLD_BLUE = "\033[1;34m"
_BOLD_MAGENTA = "\033[1;35m"

SAFE = 22
PROMPT = 25
ABORT = 45

logging.addLevelName(SAFE, "SAFE")
logging.addLevelName(PROMPT, "PROMPT")
logging.addLevelName(ABORT, "ABORT")

_LEVEL_STYLE: dict[int, tuple[str, str]] = {
    logging.DEBUG: ("DEBUG ", _GREY),
    logging.INFO: ("INFO  ", _CYAN),
    SAFE: ("SAFE  ", _GREEN),
    PROMPT: ("PROMPT", _BLUE),
    logging.WARNING: ("WARN  ", _YELLOW),
    logging.ERROR: ("ERROR ", _BOLD_RED),
    ABORT: ("ABORT ", _BOLD_MAGENTA),
    logging.CRITICAL: ("CRIT  ", _BOLD_RED),
}


class OopsLogger(logging.Logger):
    """OOPS flight-software logger with semantic SAFE, PROMPT, and ABORT methods."""

    def safe(self, msg: object, *args: object, **kwargs) -> None:
        """Log a safe-disarm or safe-completion milestone (level SAFE = 22)."""
        if self.isEnabledFor(SAFE):
            self._log(SAFE, msg, args, **kwargs)

    def prompt(self, msg: object, *args: object, **kwargs) -> None:
        """Log an operator prompt, handover, or pilot-takeover notice (level PROMPT = 25)."""
        if self.isEnabledFor(PROMPT):
            self._log(PROMPT, msg, args, **kwargs)

    def abort(self, msg: object, *args: object, **kwargs) -> None:
        """Log an intentional safety abort or operator-detach disarm (level ABORT = 45)."""
        if self.isEnabledFor(ABORT):
            self._log(ABORT, msg, args, **kwargs)


logging.setLoggerClass(OopsLogger)


class ColorConsoleFormatter(logging.Formatter):
    """Tokyo Night-friendly ANSI console formatter with grey timestamps, colored levels, and aligned tags."""

    def __init__(self, use_color: bool = True) -> None:
        super().__init__(datefmt="%H:%M:%S")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, self.datefmt)
        lvl_label, lvl_color = _LEVEL_STYLE.get(record.levelno, (f"{record.levelname:<6s}", ""))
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
        elif self.use_color and record.levelno == ABORT:
            body = f"{_BOLD_MAGENTA}{msg}{_RESET}"
        elif self.use_color and record.levelno >= logging.ERROR:
            body = f"{_BOLD_RED}{msg}{_RESET}"
        elif self.use_color and record.levelno == logging.WARNING:
            body = f"{_YELLOW}{msg}{_RESET}"
        elif self.use_color and record.levelno == PROMPT:
            body = f"{_BLUE}{msg}{_RESET}"
        elif self.use_color and record.levelno == SAFE:
            body = f"{_GREEN}{msg}{_RESET}"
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


def get_logger(name: str = "fsw") -> OopsLogger:
    """Return a child logger under the 'oops' flight-software hierarchy."""
    full = name if (name == ROOT_LOGGER_NAME or name.startswith(f"{ROOT_LOGGER_NAME}.")) else f"{ROOT_LOGGER_NAME}.{name}"
    logger = logging.getLogger(full)
    if type(logger) is logging.Logger:
        logger.__class__ = OopsLogger
    return logger  # type: ignore[return-value]


def detect_mission_dir(
    script_path: str | Path | None = None,
    *,
    root: Path | None = None,
    missions_dir: Path | None = None,
    use_env: bool = True,
) -> Path | None:
    """Detect the mission directory for `script_path`, `OOPS_MISSION_DIR`, or `sys.argv[0]` (None outside `missions/`)."""
    if missions_dir is not None:
        mdir = Path(missions_dir).resolve()
        base_root = Path(root).resolve() if root is not None else mdir.parent
    elif root is not None:
        base_root = Path(root).resolve()
        mdir = (base_root / "missions").resolve()
    else:
        base_root = ROOT_DIR.resolve()
        mdir = (base_root / "missions").resolve()

    if script_path is None:
        if use_env:
            env_dir = os.environ.get(MISSION_DIR_ENV, "").strip()
            if env_dir:
                p = Path(env_dir).expanduser()
                return p.resolve() if p.is_absolute() else (base_root / p).resolve()
        raw_script = sys.argv[0] if sys.argv else ""
    else:
        raw_script = str(script_path)

    raw_script = raw_script.strip()
    if not raw_script or raw_script in ("-c", "-m", "-"):
        return None

    p = Path(raw_script).expanduser()
    try:
        if p.is_absolute():
            resolved = p.resolve()
        elif root is not None or missions_dir is not None:
            resolved = (base_root / p).resolve()
        else:
            cwd_cand = (Path.cwd() / p).resolve()
            resolved = cwd_cand if cwd_cand.is_relative_to(mdir) else (base_root / p).resolve()
    except OSError:
        return None

    if not resolved.is_relative_to(mdir):
        return None

    rel_parts = resolved.relative_to(mdir).parts
    if not rel_parts:
        return mdir / "archive"
    if len(rel_parts) == 1:
        if (
            resolved.is_dir()
            and rel_parts[0] not in _RESERVED_MISSION_SUBDIRS
            and not rel_parts[0].startswith(("_", "."))
        ):
            return mdir / rel_parts[0]
        return mdir / "archive"

    slug = rel_parts[0]
    if slug in _RESERVED_MISSION_SUBDIRS or slug.startswith(("_", ".")):
        return mdir / "archive"
    return mdir / slug


def resolve_mission_dir(
    script_path: str | Path | None = None,
    *,
    root: Path | None = None,
    missions_dir: Path | None = None,
    use_env: bool = True,
) -> Path:
    """Resolve the mission directory (`missions/<slug>/`, falling back to `missions/archive/`)."""
    detected = detect_mission_dir(
        script_path,
        root=root,
        missions_dir=missions_dir,
        use_env=use_env,
    )
    if detected is not None:
        return detected
    if missions_dir is not None:
        return Path(missions_dir).resolve() / "archive"
    if root is not None:
        return Path(root).resolve() / "missions" / "archive"
    return (ROOT_DIR / "missions" / "archive").resolve()


def setup_logging(mission_name: str, verbose: bool = False) -> tuple[OopsLogger, Path]:
    """Configure colored console (INFO) + plain file (DEBUG -> <mission_dir>/logs/) logging.

    Honors ``OOPS_LOG_PATH`` for isolated per-run logs in concurrent Mission Control
    runs while keeping ``logs/latest.log`` pointing at the most recent run unless
    ``OOPS_UPDATE_LATEST=0`` is set.
    """
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    override_path = os.environ.get("OOPS_LOG_PATH", "").strip()
    if override_path:
        log_path = Path(override_path).expanduser()
        if not log_path.is_absolute():
            log_path = ROOT_DIR / log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        log_dir = resolve_mission_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in mission_name).strip("_") or "mission"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_id = uuid.uuid4().hex[:8]
        log_path = log_dir / f"{stamp}_{safe}_{run_id}.log"
    latest_path = LOGS_DIR / "latest.log"

    if os.environ.get("OOPS_UPDATE_LATEST", "1") != "0":
        try:
            if latest_path.exists() or latest_path.is_symlink():
                latest_path.unlink()
            resolved_log = log_path.resolve()
            resolved_logs_dir = LOGS_DIR.resolve()
            resolved_root = ROOT_DIR.resolve()
            if resolved_log.is_relative_to(resolved_root) and resolved_logs_dir.is_relative_to(resolved_root):
                latest_path.symlink_to(os.path.relpath(resolved_log, resolved_logs_dir))
            else:
                latest_path.symlink_to(str(resolved_log))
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
        logging.Formatter(
            "%(asctime)s.%(msecs)03d %(levelname)-6s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root.addHandler(file_handler)

    logger = get_logger("mission")
    logger.info("Mission log started: %s (%s)", mission_name, log_path.name)
    return logger, log_path


def teardown_logging() -> None:
    """Close and detach all handlers from the 'oops' root logger."""
    root = logging.getLogger(ROOT_LOGGER_NAME)
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass


_SOUND_VERSION = 2

_PURE = ((1.0, 1.0),)
_BELL = ((1.0, 1.0), (2.0, 0.32), (3.0, 0.14), (4.0, 0.06))
_WARM = ((1.0, 1.0), (2.0, 0.45), (3.0, 0.18))
_CHIRP = ((1.0, 1.0), (2.0, 0.22), (5.0, 0.08))


def _voice(
    start_s: float,
    dur_s: float,
    freq: float | tuple[float, float],
    gain: float = 0.32,
    harmonics: tuple[tuple[float, float], ...] = _PURE,
    attack_s: float = 0.006,
    decay_tau: float | None = None,
    release_s: float = 0.02,
) -> dict:
    return {
        "start_s": start_s,
        "dur_s": dur_s,
        "freq": freq,
        "gain": gain,
        "harmonics": harmonics,
        "attack_s": attack_s,
        "decay_tau": decay_tau,
        "release_s": release_s,
    }


def _write_jingle_wav(path: Path, voices: list[dict], sample_rate: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered: list[tuple[int, list[float]]] = []
    for spec in voices:
        dur_s = float(spec["dur_s"])
        n = max(1, int(sample_rate * dur_s))
        offset = int(sample_rate * float(spec["start_s"]))
        freq = spec["freq"]
        f0, f1 = freq if isinstance(freq, tuple) else (float(freq), float(freq))
        gain = float(spec["gain"])
        harmonics = spec["harmonics"]
        attack_s = float(spec["attack_s"])
        decay_tau = spec["decay_tau"]
        release_s = float(spec["release_s"])
        norm = sum(a for _, a in harmonics) or 1.0

        samples = [0.0] * n
        phase = 0.0
        for i in range(n):
            t = i / sample_rate
            frac = i / max(1, n - 1)
            f_cur = f0 * ((f1 / f0) ** frac) if (f0 > 0 and f1 > 0 and f0 != f1) else f0
            phase += 2.0 * math.pi * f_cur / sample_rate

            env = 1.0
            if attack_s > 0.0 and t < attack_s:
                env *= t / attack_s
            if decay_tau is not None and decay_tau > 0.0:
                env *= math.exp(-max(0.0, t - attack_s) / decay_tau)
            rem = dur_s - t
            if release_s > 0.0 and rem < release_s:
                env *= max(0.0, rem / release_s)

            val = sum(amp * math.sin(phase * mult) for mult, amp in harmonics)
            samples[i] = gain * env * (val / norm)
        rendered.append((offset, samples))

    total = max((off + len(s) for off, s in rendered), default=1) + int(sample_rate * 0.04)
    buf = [0.0] * total
    for off, s in rendered:
        for i, v in enumerate(s):
            buf[off + i] += v
    peak = max((abs(x) for x in buf), default=1.0)
    scale = min(1.0, 0.88 / peak) if peak > 0.88 else 1.0

    frames = bytearray()
    for x in buf:
        val = int(max(-32767, min(32767, 32767 * x * scale)))
        frames.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


# OOPS Mission Control Audio Pack (selected mix:
#   countdown_tick=A, ignition=C, liftoff=C, staging_fairing=C,
#   orbit_burn=B, soi_entry=B, docking=B, touchdown=B, handover=B, abort_warn=A)
_JINGLE_SPECS: dict[str, list[dict]] = {
    "countdown_tick": [_voice(0.0, 0.075, 1000.0, 0.40, _PURE, 0.004, 0.08, 0.015)],
    "ignition": [
        _voice(0.00, 0.06, 740.0, 0.32, _CHIRP, 0.002, 0.04, 0.01),
        _voice(0.08, 0.06, 880.0, 0.34, _CHIRP, 0.002, 0.04, 0.01),
        _voice(0.16, 0.14, 1108.7, 0.38, _CHIRP, 0.002, 0.10, 0.02),
    ],
    "liftoff": [
        _voice(0.00, 0.09, 659.25, 0.32, _CHIRP, 0.003, 0.07, 0.015),
        _voice(0.09, 0.09, 987.77, 0.34, _CHIRP, 0.003, 0.07, 0.015),
        _voice(0.18, 0.26, 1318.5, 0.38, _BELL, 0.004, 0.20, 0.04),
    ],
    "staging_fairing": [
        _voice(0.00, 0.055, 1174.66, 0.34, _CHIRP, 0.002, 0.035, 0.01),
        _voice(0.075, 0.09, 1567.98, 0.36, _CHIRP, 0.002, 0.06, 0.015),
    ],
    "orbit_burn": [
        _voice(0.00, 0.22, 523.25, 0.28, _BELL, 0.005, 0.14, 0.03),
        _voice(0.08, 0.22, 659.25, 0.28, _BELL, 0.005, 0.14, 0.03),
        _voice(0.16, 0.24, 783.99, 0.30, _BELL, 0.005, 0.16, 0.03),
        _voice(0.24, 0.42, 1046.5, 0.32, _BELL, 0.005, 0.28, 0.06),
    ],
    "soi_entry": [
        _voice(0.00, 0.65, 293.66, 0.24, _BELL, 0.03, 0.42, 0.10),
        _voice(0.04, 0.61, 440.00, 0.24, _BELL, 0.03, 0.40, 0.10),
        _voice(0.18, 0.55, 587.33, 0.28, _BELL, 0.02, 0.36, 0.10),
    ],
    "docking": [
        _voice(0.00, 0.16, 392.00, 0.32, _WARM, 0.006, 0.12, 0.02),
        _voice(0.15, 0.42, 523.25, 0.30, _BELL, 0.006, 0.28, 0.06),
        _voice(0.15, 0.42, 659.25, 0.24, _BELL, 0.006, 0.28, 0.06),
    ],
    "touchdown": [
        _voice(0.00, 0.18, 523.25, 0.28, _WARM, 0.005, 0.12, 0.02),
        _voice(0.11, 0.18, 659.25, 0.28, _WARM, 0.005, 0.12, 0.02),
        _voice(0.22, 0.20, 783.99, 0.30, _WARM, 0.005, 0.14, 0.02),
        _voice(0.34, 0.55, 1046.5, 0.32, _BELL, 0.006, 0.38, 0.08),
        _voice(0.34, 0.55, 523.25, 0.22, _WARM, 0.006, 0.38, 0.08),
    ],
    "handover": [
        _voice(0.00, 0.26, 880.0, 0.32, _BELL, 0.005, 0.18, 0.04),
        _voice(0.22, 0.34, 659.25, 0.32, _BELL, 0.005, 0.24, 0.05),
    ],
    "abort_warn": [
        _voice(0.00, 0.13, 800.0, 0.36, _WARM, 0.004, None, 0.01),
        _voice(0.14, 0.13, 600.0, 0.36, _WARM, 0.004, None, 0.01),
        _voice(0.28, 0.13, 800.0, 0.36, _WARM, 0.004, None, 0.01),
        _voice(0.42, 0.16, 600.0, 0.36, _WARM, 0.004, None, 0.02),
    ],
}

_TONE_ALIASES: dict[str, str] = {
    "tick": "countdown_tick",
    "go": "liftoff",
    "done": "orbit_burn",
    "alert": "handover",
}


def ensure_sound_files() -> dict[str, Path]:
    """Synthesize missing or outdated Mission Control WAV jingles under assets/sounds/."""
    ver_file = SOUNDS_DIR / ".sound_pack_version"
    stale = True
    try:
        stale = ver_file.read_text(encoding="utf-8").strip() != str(_SOUND_VERSION)
    except OSError:
        stale = True

    paths: dict[str, Path] = {}
    for name, voices in _JINGLE_SPECS.items():
        p = SOUNDS_DIR / f"{name}.wav"
        if stale or not p.exists():
            try:
                _write_jingle_wav(p, voices)
            except OSError:
                pass
        paths[name] = p

    if stale:
        try:
            ver_file.parent.mkdir(parents=True, exist_ok=True)
            ver_file.write_text(str(_SOUND_VERSION), encoding="utf-8")
        except OSError:
            pass
    return paths


def _play_wav(wav_path: Path) -> bool:
    if os.environ.get("OOPS_MUTE") == "1" or not wav_path.exists():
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


def play_jingle(name: str) -> None:
    """Play a named Mission Control audio cue (non-blocking, respects OOPS_MUTE=1)."""
    if os.environ.get("OOPS_MUTE") == "1":
        return
    resolved = _TONE_ALIASES.get(name, name)
    wav = ensure_sound_files().get(resolved, SOUNDS_DIR / "countdown_tick.wav")
    if not _play_wav(wav):
        sys.stdout.write("\a")
        sys.stdout.flush()


def beep(times: int = 1, gap: float = 0.14, tone: str = "tick") -> None:
    """Play a short audio cue `times` times (respects OOPS_MUTE=1)."""
    if os.environ.get("OOPS_MUTE") == "1":
        return
    resolved = _TONE_ALIASES.get(tone, tone)
    wav = ensure_sound_files().get(resolved, SOUNDS_DIR / "countdown_tick.wav")
    for i in range(times):
        if not _play_wav(wav):
            sys.stdout.write("\a")
            sys.stdout.flush()
        if i + 1 < times:
            time.sleep(gap)


def countdown(seconds: int = 10, label: str = "LAUNCH", sound: bool = True) -> None:
    """Log and chime a T-N to T-0 countdown sequence."""
    if seconds <= 0:
        return
    log = get_logger("countdown")
    log.info("%s in T-%ds", label, seconds)
    for t in range(seconds, 0, -1):
        log.info("T-%d", t)
        if sound:
            play_jingle("ignition" if t == 3 and seconds >= 5 else "countdown_tick")
        time.sleep(1.0)
    log.info("T-0 — %s", label)
    if sound:
        play_jingle("liftoff")
