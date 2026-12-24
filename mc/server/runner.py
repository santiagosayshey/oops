"""Multi-tab concurrent mission subprocess manager for OOPS Mission Control V5."""

from __future__ import annotations

import ast
import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Literal
import uuid

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw.log import MISSION_DIR_ENV, resolve_mission_dir
from tools.missions import discover_missions, resolve_mission_script

from .models import (
    LogEntry,
    LogLevel,
    MissionScriptInfo,
    RunInfo,
    StartRunRequest,
    format_mission_fallback_name,
)
from .photos import archive_staged_photos_async
from .telemetry import TelemetryBroker

PYTHON = str(ROOT / ".venv" / "bin" / "python")
MISSIONS_DIR = ROOT / "missions"

MAX_LOGS_PER_RUN = 4000
CONTINUE_DEBOUNCE_S = 1.0
HANDOVER_DEDUP_S = 3.0

LOG_LINE_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}\s+)?(\d{2}:\d{2}:\d{2})(?:[.,]\d{1,6})?\s+(DEBUG|INFO|SAFE|PROMPT|WARNING|WARN|ERROR|ABORT|CRITICAL|CRIT)\s+\[([^\]]+)\]\s*(.*)$"
)
CONSOLE_LOG_RE = re.compile(
    r"^\d{2}:\d{2}:\d{2}\s+(DEBUG|INFO|SAFE|PROMPT|WARNING|WARN|ERROR|ABORT|CRITICAL|CRIT)\s+"
)
STEP_RE = re.compile(r"^===\s+(.+?)\s+===$")
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
HANDOVER_COMPANION_DEDUP_S = 15.0

_LEVEL_ORDER: dict[str, int] = {
    "DEBUG": 10,
    "INFO": 20,
    "SAFE": 22,
    "PROMPT": 25,
    "WARN": 30,
    "ERROR": 40,
    "ABORT": 45,
}


class ConcurrencyConflictError(ValueError):
    """Raised when launching a second RUNNING mission without force_concurrent=True."""


class RunNotFoundError(KeyError):
    """Raised when a run_id does not exist."""


class InvalidRunStateError(ValueError):
    """Raised when an action is invalid for the run's current state."""


def _extract_ast_mission_name(tree: ast.AST) -> str | None:
    """Extract clean mission display name from AST: MISSION_NAME constant or Mission('...') call."""
    if isinstance(tree, ast.Module):
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                if any(isinstance(t, ast.Name) and t.id == "MISSION_NAME" for t in stmt.targets):
                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                        val = stmt.value.value.strip()
                        if val:
                            return val
            elif isinstance(stmt, ast.AnnAssign):
                if isinstance(stmt.target, ast.Name) and stmt.target.id == "MISSION_NAME":
                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                        val = stmt.value.value.strip()
                        if val:
                            return val

    mission_calls: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        is_mission = (isinstance(node.func, ast.Name) and node.func.id == "Mission") or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "Mission"
        )
        if not is_mission:
            continue
        arg_node: ast.expr | None = node.args[0] if node.args else None
        if arg_node is None:
            for kw in node.keywords:
                if kw.arg == "name":
                    arg_node = kw.value
                    break
        if isinstance(arg_node, ast.Constant) and isinstance(arg_node.value, str):
            val = arg_node.value.strip()
            if val:
                mission_calls.append((getattr(node, "lineno", 0), val))
    if mission_calls:
        mission_calls.sort(key=lambda x: x[0])
        return mission_calls[0][1]
    return None


def extract_mission_info(path: Path, rel_script: str | None = None) -> tuple[list[str], str, str]:
    """Parse steps, module docstring, and human display name via AST (zero execution)."""
    fallback_ref = rel_script if rel_script is not None else path.name
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError):
        return [], "", format_mission_fallback_name(fallback_ref)

    doc = (ast.get_docstring(tree) or "").strip()
    ordered: list[tuple[int, str]] = []
    seen: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "step":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                name = node.args[0].value.strip()
                key = name.lower()
                if name and key not in seen:
                    seen.add(key)
                    ordered.append((getattr(node, "lineno", 0), name))
    ordered.sort(key=lambda x: x[0])
    display_name = _extract_ast_mission_name(tree) or format_mission_fallback_name(fallback_ref)
    return [name for _, name in ordered], doc, display_name


def extract_mission_display_name(path: Path, rel_script: str | None = None) -> str:
    """Resolve clean human display name via AST MISSION_NAME -> Mission('...') -> deduplicated filename."""
    _, _, display_name = extract_mission_info(path, rel_script=rel_script)
    return display_name


def extract_mission_metadata(path: Path) -> tuple[list[str], str]:
    """Parse `*.step("name")` calls in source order and module docstring via AST (zero execution)."""
    steps, doc, _ = extract_mission_info(path)
    return steps, doc


def _normalize_level(raw: str) -> LogLevel:
    up = raw.strip().upper()
    if up == "DEBUG":
        return "DEBUG"
    if up == "SAFE":
        return "SAFE"
    if up == "PROMPT":
        return "PROMPT"
    if up in ("WARN", "WARNING"):
        return "WARN"
    if up == "ABORT":
        return "ABORT"
    if up in ("ERROR", "CRITICAL", "CRIT"):
        return "ERROR"
    return "INFO"


def _now_ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)


def _handover_dedup_key(prompt: str) -> str:
    """Normalize handover prompt to stripped lowercase first non-empty line for cross-stream dedup."""
    cleaned = _strip_ansi(prompt)
    for part in cleaned.splitlines():
        norm = " ".join(part.split()).strip().lower()
        if norm:
            return norm
    return ""


def _extract_handover_prompt(line: str) -> str:
    clean = _strip_ansi(line)
    marker = "PLAYER ACTION REQUIRED:"
    idx = clean.find(marker)
    if idx != -1:
        text = clean[idx + len(marker) :].strip()
        if text:
            return text
    marker2 = "PLAYER ACTION REQUIRED"
    idx2 = clean.find(marker2)
    if idx2 != -1:
        text = clean[idx2 + len(marker2) :].lstrip(":- ").strip()
        if text:
            return text
    cleaned = clean.strip()
    return cleaned or "Operator action required. Click Continue when ready."


def _extract_next_script(line: str) -> str | None:
    clean = _strip_ansi(line)
    marker = "NEXT SCRIPT:"
    idx = clean.find(marker)
    if idx == -1:
        return None
    if idx > 0 and not (clean[idx - 1].isspace() or clean[idx - 1] == "]"):
        return None
    text = clean[idx + len(marker) :].strip()
    return text or None


@dataclass
class _ManagedRun:
    info: RunInfo
    script_abs_path: Path
    base_no_warp: bool
    base_verbose: bool
    base_dry_run: bool
    mission_dir: Path | None = None
    photo_run_id: str = ""
    proc: subprocess.Popen[str] | None = None
    generation: int = 0
    log_seq: int = 0
    logs: deque[LogEntry] = field(default_factory=lambda: deque(maxlen=MAX_LOGS_PER_RUN))
    manual_stop_requested: bool = False
    abort_requested: bool = False
    last_step: str | None = None
    last_continue_at: float = 0.0
    last_handover_key: str | None = None
    last_handover_at: float = 0.0
    handover_sources_seen: set[str] = field(default_factory=set)
    pending_handover_next_script: str | None = None


class RunManager:
    """Manages concurrent mission subprocess tabs, isolated log tailing, and WS fan-out."""

    def __init__(self, telemetry: TelemetryBroker) -> None:
        self._telemetry = telemetry
        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._runs: dict[str, _ManagedRun] = {}
        self._run_order: list[str] = []

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop

    def subscribe_with_snapshot(
        self,
    ) -> tuple[asyncio.Queue[dict[str, Any]], list[RunInfo], dict[str, list[LogEntry]]]:
        """Atomically register a WS subscriber and capture open runs + buffered logs."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        with self._lock:
            self._subscribers.add(q)
            open_runs: list[RunInfo] = []
            logs_by_run: dict[str, list[LogEntry]] = {}
            for rid in self._run_order:
                mr = self._runs.get(rid)
                if mr is None or mr.info.closed:
                    continue
                open_runs.append(mr.info.model_copy(deep=True))
                logs_by_run[rid] = list(mr.logs)
        return q, open_runs, logs_by_run

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _emit_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            loop = self._loop
            subs = list(self._subscribers)
        if loop is None or loop.is_closed() or not subs:
            return

        def _deliver() -> None:
            for q in subs:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

        try:
            loop.call_soon_threadsafe(_deliver)
        except RuntimeError:
            pass

    def _emit_run_updated(self, run: RunInfo) -> None:
        self._emit_event({"type": "run_updated", "run": run.model_dump()})

    def _emit_run_removed(self, run_id: str) -> None:
        self._emit_event({"type": "run_removed", "run_id": run_id})

    def _emit_log_batch(self, run_id: str, entries: list[LogEntry]) -> None:
        if not entries:
            return
        self._emit_event(
            {
                "type": "log_batch",
                "run_id": run_id,
                "entries": [e.model_dump() for e in entries],
            }
        )

    @staticmethod
    def _mission_display_name(rel_script: str) -> str:
        stem_path = rel_script[:-3] if rel_script.endswith(".py") else rel_script
        if "/" in stem_path:
            folder, stem = stem_path.split("/", 1)
            return stem if folder == "archive" else f"{folder}/{stem}"
        return stem_path

    @staticmethod
    def _safe_log_stem(script_abs: Path) -> str:
        try:
            rel_script = script_abs.resolve().relative_to(MISSIONS_DIR.resolve()).as_posix()
        except ValueError:
            rel_script = script_abs.name
        no_ext = rel_script[:-3] if rel_script.endswith(".py") else rel_script
        return no_ext.replace("/", "__")

    def list_missions(self) -> list[MissionScriptInfo]:
        """Discover active and archived missions with AST steps, docstrings, and report metadata."""
        found: list[MissionScriptInfo] = []
        for entry in discover_missions(MISSIONS_DIR, root=ROOT):
            try:
                mtime = entry.path.stat().st_mtime
            except OSError:
                continue
            steps, doc, mission_name = extract_mission_info(entry.path, rel_script=entry.rel_script)
            rel_path = entry.path.relative_to(ROOT).as_posix()
            found.append(
                MissionScriptInfo(
                    name=mission_name,
                    path=rel_path,
                    steps=steps,
                    mtime=mtime,
                    docstring=doc,
                    archived=entry.archived,
                    group=entry.group,
                    report_path=entry.report_path,
                )
            )
        found.sort(key=lambda m: (m.archived, -m.mtime, m.path.lower()))
        return found

    def _resolve_mission_path(self, script_ref: str) -> Path:
        raw = script_ref.strip()
        if not raw or "\x00" in raw:
            raise ValueError(f"Invalid mission script reference: '{script_ref}'")
        # Preserve legacy bare-stem shorthand ("orion_1", "archive/orion_1") without masking non-.py files.
        leaf = raw.rsplit("/", 1)[-1]
        if leaf and "." not in leaf:
            raw = f"{raw}.py"
        return resolve_mission_script(raw, missions_dir=MISSIONS_DIR)

    def _resolve_handover_script(self, mr: _ManagedRun, raw_ref: str) -> str | None:
        raw = raw_ref.strip()
        if not raw:
            return None
        mdir = MISSIONS_DIR.resolve()
        resolved: Path | None = None
        try:
            resolved = self._resolve_mission_path(raw)
        except FileNotFoundError:
            if "/" not in raw and "\\" not in raw:
                parent = mr.script_abs_path.resolve().parent
                if parent != mdir and parent.parent == mdir:
                    try:
                        resolved = self._resolve_mission_path(f"{parent.name}/{raw}")
                    except (ValueError, FileNotFoundError):
                        return None
        except ValueError:
            return None

        if resolved is None:
            return None
        try:
            rel_under_missions = resolved.relative_to(mdir).as_posix()
        except ValueError:
            return None
        return f"missions/{rel_under_missions}"

    def _record_next_script_locked(self, mr: _ManagedRun, raw_ref: str) -> bool:
        """Resolve and store a pending handover child-script path; backfill if already in HANDOVER."""
        resolved = self._resolve_handover_script(mr, raw_ref)
        mr.pending_handover_next_script = resolved
        if (
            resolved is not None
            and mr.info.status == "HANDOVER"
            and mr.info.handover_next_script is None
        ):
            mr.info.handover_next_script = resolved
            mr.pending_handover_next_script = None
            return True
        return False

    def list_runs(self, *, include_closed: bool = False) -> list[RunInfo]:
        with self._lock:
            out: list[RunInfo] = []
            for rid in self._run_order:
                mr = self._runs.get(rid)
                if mr is None:
                    continue
                if not include_closed and mr.info.closed:
                    continue
                out.append(mr.info.model_copy(deep=True))
            return out

    def get_run(self, run_id: str) -> RunInfo | None:
        with self._lock:
            mr = self._runs.get(run_id)
            return mr.info.model_copy(deep=True) if mr is not None else None

    def active_running_count(self) -> int:
        with self._lock:
            return sum(
                1
                for mr in self._runs.values()
                if not mr.info.closed and mr.info.status in ("RUNNING", "HANDOVER")
            )

    def _mission_dir_for_script(self, script_abs: Path) -> Path:
        return resolve_mission_dir(script_abs, root=ROOT, missions_dir=MISSIONS_DIR, use_env=False)

    def active_photo_target(self) -> tuple[Path, str] | None:
        """Return (mission_dir, photo_run_id) for the active mission run (RUNNING > HANDOVER > MANUAL)."""
        priority = {"RUNNING": 3, "HANDOVER": 2, "MANUAL": 1}
        best: tuple[int, float, Path, str] | None = None
        with self._lock:
            for rid in self._run_order:
                mr = self._runs.get(rid)
                if mr is None or mr.info.closed:
                    continue
                rank = priority.get(mr.info.status, 0)
                if rank <= 0:
                    continue
                photo_id = mr.photo_run_id or mr.info.run_id
                mission_dir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
                cand = (rank, mr.info.started_at, mission_dir, photo_id)
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand
        return (best[2], best[3]) if best is not None else None

    def active_photo_run_id(self) -> str | None:
        """Return the screenshot folder ID for the active mission run (RUNNING > HANDOVER > MANUAL)."""
        target = self.active_photo_target()
        return target[1] if target is not None else None

    def photo_targets_by_id(self) -> dict[str, Path]:
        """Return mapping of photo_run_id -> mission_dir for all tracked runs."""
        out: dict[str, Path] = {}
        with self._lock:
            for mr in self._runs.values():
                photo_id = mr.photo_run_id or mr.info.run_id
                mdir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
                out[photo_id] = mdir
        return out

    def resolve_photo_run_target(self, run_or_photo_id: str | None) -> tuple[str | None, Path | None]:
        """Resolve an MC run_id or photo_run_id to `(photo_run_id, mission_dir)`."""
        raw = (run_or_photo_id or "").strip()
        if not raw:
            return None, None
        with self._lock:
            mr = self._runs.get(raw)
            if mr is not None:
                photo_id = mr.photo_run_id or mr.info.run_id
                mdir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
                return photo_id, mdir
            for cand in self._runs.values():
                if cand.photo_run_id == raw:
                    mdir = cand.mission_dir or self._mission_dir_for_script(cand.script_abs_path)
                    return raw, mdir
        return raw, None

    def get_logs(
        self,
        run_id: str,
        *,
        since_seq: int = 0,
        level: str | None = None,
    ) -> list[LogEntry]:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            entries = [e for e in mr.logs if e.seq > since_seq]
        if level:
            min_ord = _LEVEL_ORDER.get(_normalize_level(level), 10)
            entries = [e for e in entries if _LEVEL_ORDER.get(e.level, 20) >= min_ord]
        return entries

    def _enter_handover_locked(
        self,
        mr: _ManagedRun,
        prompt: str,
        *,
        source: str = "logfile",
    ) -> bool:
        """Transition RUNNING -> HANDOVER while deduplicating companion stdout/log-file echoes."""
        clean_prompt = _strip_ansi(prompt).strip() or "Operator action required. Click Continue when ready."
        key = _handover_dedup_key(clean_prompt)
        now = time.monotonic()

        if mr.info.status == "HANDOVER":
            if key and key == mr.last_handover_key:
                mr.handover_sources_seen.add(source)
            if mr.info.handover_next_script is None and mr.pending_handover_next_script is not None:
                mr.info.handover_next_script = mr.pending_handover_next_script
                mr.pending_handover_next_script = None
                return True
            mr.pending_handover_next_script = None
            return False
        if mr.info.status != "RUNNING":
            return False

        if key and key == mr.last_handover_key:
            if (now - mr.last_continue_at) < HANDOVER_DEDUP_S:
                mr.handover_sources_seen.add(source)
                mr.pending_handover_next_script = None
                return False
            if source not in mr.handover_sources_seen and (
                (now - mr.last_continue_at) < HANDOVER_COMPANION_DEDUP_S
                or (now - mr.last_handover_at) < HANDOVER_DEDUP_S
            ):
                mr.handover_sources_seen.add(source)
                mr.pending_handover_next_script = None
                return False

        mr.info.status = "HANDOVER"
        mr.info.handover_prompt = clean_prompt
        mr.info.handover_next_script = mr.pending_handover_next_script
        mr.pending_handover_next_script = None
        mr.last_handover_key = key
        mr.last_handover_at = now
        mr.handover_sources_seen = {source}
        return True

    def _append_log_locked(
        self,
        mr: _ManagedRun,
        *,
        level: LogLevel,
        source: str,
        message: str,
        ts: str | None = None,
    ) -> tuple[LogEntry, bool]:
        """Append a single LogEntry under self._lock; returns (entry, run_info_changed)."""
        clean_msg = _strip_ansi(message)
        mr.log_seq += 1
        entry = LogEntry(
            seq=mr.log_seq,
            ts=ts or _now_ts(),
            level=level,
            source=source,
            message=clean_msg,
        )
        mr.logs.append(entry)

        changed = False
        sm = STEP_RE.match(clean_msg.strip())
        if sm:
            raw_step = sm.group(1).strip()
            canon_step = next(
                (s for s in mr.info.steps if s.lower() == raw_step.lower()),
                raw_step,
            )
            if not mr.info.steps_seen or mr.info.steps_seen[-1].lower() != canon_step.lower():
                mr.info.steps_seen.append(canon_step)
            if mr.info.current_step != canon_step:
                mr.info.current_step = canon_step
            mr.last_step = canon_step
            changed = True

        if "PLAYER ACTION REQUIRED" in clean_msg:
            if self._enter_handover_locked(mr, _extract_handover_prompt(clean_msg), source="logfile"):
                changed = True
        else:
            raw_next = _extract_next_script(clean_msg)
            if raw_next is not None and self._record_next_script_locked(mr, raw_next):
                changed = True

        return entry, changed

    def _build_flags(
        self,
        *,
        from_step: str | None,
        no_warp: bool,
        verbose: bool,
        dry_run: bool,
    ) -> list[str]:
        flags: list[str] = []
        if from_step:
            flags.extend(["--from", from_step])
        if no_warp:
            flags.append("--no-warp")
        if verbose:
            flags.append("-v")
        if dry_run:
            flags.append("--dry-run")
        return flags

    def _spawn_process_locked(self, mr: _ManagedRun, log_path: Path, flags: list[str]) -> None:
        """Spawn a mission subprocess for `mr` and start its stdout + log-file watcher threads."""
        log_path.parent.mkdir(parents=True, exist_ok=True)
        mr.generation += 1
        gen = mr.generation
        mr.manual_stop_requested = False
        mr.abort_requested = False
        mr.last_continue_at = 0.0
        mr.last_handover_key = None
        mr.last_handover_at = 0.0
        mr.handover_sources_seen = set()

        mission_dir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
        mr.mission_dir = mission_dir

        rel_script = str(mr.script_abs_path.relative_to(ROOT))
        cmd = [PYTHON, "-u", rel_script, *flags]
        env = dict(os.environ)
        root_str = str(ROOT)
        existing_py = env.get("PYTHONPATH", "").strip()
        if existing_py:
            py_parts = existing_py.split(os.pathsep)
            if py_parts[0] != root_str:
                env["PYTHONPATH"] = f"{root_str}{os.pathsep}{existing_py}"
        else:
            env["PYTHONPATH"] = root_str
        env[MISSION_DIR_ENV] = str(mission_dir)
        env["OOPS_LOG_PATH"] = str(log_path)
        if mr.photo_run_id:
            env["OOPS_PHOTO_RUN_ID"] = mr.photo_run_id
        env["NO_COLOR"] = "1"

        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )
        mr.proc = proc
        mr.info.pid = proc.pid
        mr.info.status = "RUNNING"
        mr.info.ended_at = None
        mr.info.return_code = None
        mr.info.handover_prompt = None
        mr.info.handover_next_script = None
        mr.pending_handover_next_script = None
        mr.info.flags = list(flags)
        try:
            mr.info.log_path = log_path.relative_to(ROOT).as_posix()
        except ValueError:
            mr.info.log_path = str(log_path)

        stop_tail = threading.Event()
        drain_lock = threading.Lock()
        tail_offset = [0]

        def _drain_once() -> None:
            with drain_lock:
                if not log_path.is_file():
                    return
                try:
                    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(tail_offset[0])
                        raw_lines = fh.readlines()
                        tail_offset[0] = fh.tell()
                except OSError:
                    return
                if not raw_lines:
                    return

                batch: list[LogEntry] = []
                updated_info: RunInfo | None = None
                with self._lock:
                    cur = self._runs.get(mr.info.run_id)
                    if cur is None or cur.generation != gen:
                        return
                    for raw in raw_lines:
                        line = _strip_ansi(raw.rstrip("\r\n"))
                        if not line:
                            continue
                        m = LOG_LINE_RE.match(line)
                        if m:
                            ts, lvl, name, msg = m.groups()
                            short = name[5:] if name.startswith("oops.") else name
                            entry, changed = self._append_log_locked(
                                cur,
                                level=_normalize_level(lvl),
                                source=short,
                                message=msg,
                                ts=ts,
                            )
                        else:
                            entry, changed = self._append_log_locked(
                                cur,
                                level="INFO",
                                source="log",
                                message=line,
                            )
                        batch.append(entry)
                        if changed:
                            updated_info = cur.info.model_copy(deep=True)
                    if batch:
                        self._emit_log_batch(mr.info.run_id, batch)
                    if updated_info is not None:
                        self._emit_run_updated(updated_info)

        tail_thread = threading.Thread(
            target=self._tail_log_file,
            args=(_drain_once, stop_tail),
            daemon=True,
            name=f"run-tail-{mr.info.run_id}-{gen}",
        )
        tail_thread.start()

        stdout_thread = threading.Thread(
            target=self._watch_subprocess,
            args=(mr.info.run_id, gen, proc, _drain_once, stop_tail, tail_thread),
            daemon=True,
            name=f"run-proc-{mr.info.run_id}-{gen}",
        )
        stdout_thread.start()

    def start_run(self, req: StartRunRequest) -> RunInfo:
        script_abs = self._resolve_mission_path(req.script)
        rel_under_missions = script_abs.resolve().relative_to(MISSIONS_DIR.resolve()).as_posix()
        steps, _, mission_name = extract_mission_info(script_abs, rel_script=rel_under_missions)

        with self._lock:
            running_tabs = [
                mr.info.mission_name or mr.info.script
                for mr in self._runs.values()
                if not mr.info.closed and mr.info.status == "RUNNING"
            ]
            if running_tabs and not req.force_concurrent:
                active_names = ", ".join(running_tabs)
                raise ConcurrencyConflictError(
                    f"Mission already RUNNING ({active_names}). Confirm force_concurrent=true to run concurrently."
                )

            run_id = uuid.uuid4().hex[:8]
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            display_name = self._mission_display_name(rel_under_missions)
            safe_stem = self._safe_log_stem(script_abs)
            mission_dir = self._mission_dir_for_script(script_abs)
            photo_run_id = f"{stamp}_{safe_stem}_{run_id}"
            log_path = mission_dir / "logs" / f"{photo_run_id}.log"
            try:
                log_rel = log_path.relative_to(ROOT).as_posix()
            except ValueError:
                log_rel = str(log_path)
            flags = self._build_flags(
                from_step=req.from_step,
                no_warp=req.no_warp,
                verbose=req.verbose,
                dry_run=req.dry_run,
            )

            info = RunInfo(
                run_id=run_id,
                script=display_name,
                script_path=script_abs.relative_to(ROOT).as_posix(),
                mission_name=mission_name,
                status="RUNNING",
                pid=None,
                started_at=time.time(),
                ended_at=None,
                return_code=None,
                log_path=log_rel,
                steps=steps,
                steps_seen=[],
                current_step=req.from_step,
                from_step=req.from_step,
                flags=flags,
                handover_prompt=None,
                handover_next_script=None,
                closed=False,
            )
            mr = _ManagedRun(
                info=info,
                script_abs_path=script_abs,
                base_no_warp=req.no_warp,
                base_verbose=req.verbose,
                base_dry_run=req.dry_run,
                mission_dir=mission_dir,
                photo_run_id=photo_run_id,
                last_step=req.from_step,
            )
            self._runs[run_id] = mr
            self._run_order.append(run_id)

            flag_note = f" ({' '.join(flags)})" if flags else ""
            start_entry, _ = self._append_log_locked(
                mr,
                level="INFO",
                source="mc",
                message=f"Starting {mission_name}{flag_note}...",
            )
            self._spawn_process_locked(mr, log_path, flags)
            snap = mr.info.model_copy(deep=True)

        self._emit_run_updated(snap)
        self._emit_log_batch(run_id, [start_entry])
        return snap

    def _tail_log_file(
        self,
        drain_once: Any,
        stop_event: threading.Event,
    ) -> None:
        while not stop_event.is_set():
            drain_once()
            stop_event.wait(0.08)
        # Final drain after process exits so tail lines are never lost
        drain_once()

    def _watch_subprocess(
        self,
        run_id: str,
        gen: int,
        proc: subprocess.Popen[str],
        drain_once: Any,
        stop_tail: threading.Event,
        tail_thread: threading.Thread,
    ) -> None:
        assert proc.stdout is not None
        try:
            for raw in proc.stdout:
                line = _strip_ansi(raw.rstrip("\r\n"))
                if not line:
                    continue
                if "PLAYER ACTION REQUIRED" in line:
                    # Flush any preceding step/log lines from OOPS_LOG_PATH before emitting HANDOVER
                    drain_once()
                    prompt = _extract_handover_prompt(line)
                    with self._lock:
                        mr = self._runs.get(run_id)
                        if (
                            mr is not None
                            and mr.generation == gen
                            and self._enter_handover_locked(mr, prompt, source="stdout")
                        ):
                            self._emit_run_updated(mr.info.model_copy(deep=True))
                elif (next_ref := _extract_next_script(line)) is not None:
                    updated_next: RunInfo | None = None
                    with self._lock:
                        mr = self._runs.get(run_id)
                        if (
                            mr is not None
                            and mr.generation == gen
                            and self._record_next_script_locked(mr, next_ref)
                        ):
                            updated_next = mr.info.model_copy(deep=True)
                    if updated_next is not None:
                        self._emit_run_updated(updated_next)
                elif not CONSOLE_LOG_RE.match(line) and "Press ENTER" not in line:
                    # Capture startup tracebacks / unlogged stderr lines not written to OOPS_LOG_PATH
                    lvl: Literal["WARN", "ERROR"] = (
                        "ERROR"
                        if ("Traceback" in line or "Error:" in line or "Exception" in line)
                        else "WARN"
                    )
                    entry: LogEntry | None = None
                    with self._lock:
                        mr = self._runs.get(run_id)
                        if mr is not None and mr.generation == gen:
                            entry, _ = self._append_log_locked(
                                mr,
                                level=lvl,
                                source="stderr",
                                message=line,
                            )
                    if entry is not None:
                        self._emit_log_batch(run_id, [entry])
        except Exception:
            pass

        rc = proc.wait()
        for pipe in (proc.stdout, proc.stdin):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass
        stop_tail.set()
        tail_thread.join(timeout=1.5)

        updated_snap: RunInfo | None = None
        exit_entry: LogEntry | None = None
        archive_target: tuple[str, Path] | None = None
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None or mr.generation != gen:
                return
            mr.proc = None
            mr.info.pid = None
            mr.info.handover_prompt = None
            mr.info.handover_next_script = None
            mr.pending_handover_next_script = None
            mr.info.return_code = rc

            if mr.manual_stop_requested:
                mr.info.status = "MANUAL"
                exit_entry, _ = self._append_log_locked(
                    mr,
                    level="PROMPT",
                    source="mc",
                    message=(
                        f"Manual control active (paused at '{mr.last_step or 'start'}'). "
                        "Click Give Back to resume."
                    ),
                )
            elif mr.abort_requested:
                mr.info.status = "ABORTED"
                mr.info.ended_at = time.time()
            elif rc == 0:
                mr.info.status = "DONE"
                mr.info.ended_at = time.time()
                exit_entry, _ = self._append_log_locked(
                    mr,
                    level="SAFE",
                    source="mc",
                    message=f"{mr.info.mission_name or mr.info.script} finished cleanly (exit 0).",
                )
            else:
                mr.info.status = "ERROR"
                mr.info.ended_at = time.time()
                exit_entry, _ = self._append_log_locked(
                    mr,
                    level="ERROR",
                    source="mc",
                    message=f"{mr.info.mission_name or mr.info.script} exited with code {rc}.",
                )
            if mr.info.status in ("DONE", "ABORTED", "ERROR"):
                pid = mr.photo_run_id or mr.info.run_id
                mdir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
                archive_target = (pid, mdir)
            updated_snap = mr.info.model_copy(deep=True)

        if archive_target is not None:
            archive_staged_photos_async(run_id=archive_target[0], mission_dir=archive_target[1])
        if exit_entry is not None:
            self._emit_log_batch(run_id, [exit_entry])
        if updated_snap is not None:
            self._emit_run_updated(updated_snap)

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen[str] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=3.0)
            return
        except Exception:
            pass
        try:
            proc.kill()
            proc.wait(timeout=1.5)
        except Exception:
            pass

    def continue_run(self, run_id: str) -> RunInfo:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            if mr.info.status != "HANDOVER":
                raise InvalidRunStateError(f"Run '{run_id}' is not awaiting handover (status={mr.info.status}).")
            now = time.monotonic()
            if (now - mr.last_continue_at) < CONTINUE_DEBOUNCE_S:
                raise InvalidRunStateError(f"Run '{run_id}' handover continuation already sent; debouncing duplicate input.")
            proc = mr.proc
            if proc is None or proc.poll() is not None or proc.stdin is None:
                raise InvalidRunStateError(f"Run '{run_id}' subprocess stdin is unavailable.")
            try:
                proc.stdin.write("\n")
                proc.stdin.flush()
            except OSError as exc:
                raise InvalidRunStateError(f"Failed to signal handover continuation: {exc}") from exc

            mr.last_continue_at = now
            if mr.info.handover_prompt:
                mr.last_handover_key = _handover_dedup_key(mr.info.handover_prompt)
            mr.info.status = "RUNNING"
            mr.info.handover_prompt = None
            mr.info.handover_next_script = None
            mr.pending_handover_next_script = None
            entry, _ = self._append_log_locked(
                mr,
                level="INFO",
                source="mc",
                message="Operator confirmed handover — continuing mission.",
            )
            snap = mr.info.model_copy(deep=True)
            self._emit_log_batch(run_id, [entry])
            self._emit_run_updated(snap)

        return snap

    def take_control(self, run_id: str) -> RunInfo:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            if mr.info.status not in ("RUNNING", "HANDOVER"):
                raise InvalidRunStateError(f"Run '{run_id}' is not active (status={mr.info.status}).")
            mr.manual_stop_requested = True
            if mr.info.steps_seen:
                mr.last_step = mr.info.steps_seen[-1]
            elif mr.info.current_step:
                mr.last_step = mr.info.current_step
            proc = mr.proc
            entry, _ = self._append_log_locked(
                mr,
                level="PROMPT",
                source="mc",
                message=f"Taking manual control (disarming FSW at step '{mr.last_step or 'start'}')...",
            )

        self._emit_log_batch(run_id, [entry])
        self._terminate_proc(proc)

        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            mr.proc = None
            mr.info.pid = None
            mr.info.status = "MANUAL"
            mr.info.handover_prompt = None
            mr.info.handover_next_script = None
            mr.pending_handover_next_script = None
            snap = mr.info.model_copy(deep=True)

        self._emit_run_updated(snap)
        return snap

    def give_back(self, run_id: str, from_step: str | None = None) -> RunInfo:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            if mr.info.status != "MANUAL":
                raise InvalidRunStateError(f"Run '{run_id}' is not in MANUAL mode (status={mr.info.status}).")

            resume_step = (from_step or "").strip() or mr.last_step or mr.info.from_step
            if resume_step and mr.info.steps:
                resume_step = next(
                    (s for s in mr.info.steps if s.lower() == resume_step.lower()),
                    resume_step,
                )

            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            next_gen = mr.generation + 1
            safe_stem = self._safe_log_stem(mr.script_abs_path)
            mission_dir = mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path)
            log_path = mission_dir / "logs" / f"{stamp}_{safe_stem}_{run_id}_r{next_gen}.log"
            flags = self._build_flags(
                from_step=resume_step,
                no_warp=mr.base_no_warp,
                verbose=mr.base_verbose,
                dry_run=mr.base_dry_run,
            )

            mr.info.from_step = resume_step
            if resume_step:
                mr.info.current_step = resume_step
                mr.last_step = resume_step

            sep_msg = (
                f"─── Handing control back to FSW (--from {resume_step}) ───"
                if resume_step
                else "─── Handing control back to FSW ───"
            )
            sep_entry, _ = self._append_log_locked(
                mr,
                level="INFO",
                source="mc",
                message=sep_msg,
            )
            self._spawn_process_locked(mr, log_path, flags)
            snap = mr.info.model_copy(deep=True)

        self._emit_log_batch(run_id, [sep_entry])
        self._emit_run_updated(snap)
        return snap

    def abort_run(self, run_id: str) -> tuple[RunInfo, bool, str]:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            mr.abort_requested = True
            mr.manual_stop_requested = False
            proc = mr.proc
            abort_entry, _ = self._append_log_locked(
                mr,
                level="ABORT",
                source="mc",
                message="ABORT & SAFE triggered — stopping mission and disarming vessel...",
            )

        self._emit_log_batch(run_id, [abort_entry])
        self._terminate_proc(proc)
        disarm_ok, disarm_msg = self._telemetry.disarm_vessel_krpc()

        archive_target: tuple[str, Path] | None = None
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            mr.proc = None
            mr.info.pid = None
            mr.info.status = "ABORTED"
            mr.info.ended_at = mr.info.ended_at or time.time()
            mr.info.handover_prompt = None
            mr.info.handover_next_script = None
            mr.pending_handover_next_script = None
            disarm_entry, _ = self._append_log_locked(
                mr,
                level="SAFE" if disarm_ok else "ERROR",
                source="mc",
                message=disarm_msg,
            )
            archive_target = (
                mr.photo_run_id or mr.info.run_id,
                mr.mission_dir or self._mission_dir_for_script(mr.script_abs_path),
            )
            snap = mr.info.model_copy(deep=True)

        if archive_target is not None:
            archive_staged_photos_async(run_id=archive_target[0], mission_dir=archive_target[1])
        self._emit_log_batch(run_id, [disarm_entry])
        self._emit_run_updated(snap)
        return snap, disarm_ok, disarm_msg

    def close_run(self, run_id: str, *, force: bool = False) -> RunInfo:
        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            is_active = mr.info.status in ("RUNNING", "HANDOVER", "MANUAL")
            if is_active and not force:
                raise InvalidRunStateError(
                    f"Cannot close active run '{run_id}' (status={mr.info.status}) without force=true."
                )

        if is_active and force:
            self.abort_run(run_id)

        with self._lock:
            mr = self._runs.get(run_id)
            if mr is None:
                raise RunNotFoundError(run_id)
            mr.info.closed = True
            snap = mr.info.model_copy(deep=True)

        self._emit_run_removed(run_id)
        return snap

    def shutdown(self) -> None:
        """Terminate all running mission subprocesses on server exit."""
        with self._lock:
            procs = []
            for mr in self._runs.values():
                if mr.proc is not None and mr.proc.poll() is None:
                    mr.abort_requested = True
                    procs.append(mr.proc)
        for proc in procs:
            self._terminate_proc(proc)
