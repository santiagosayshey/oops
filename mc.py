#!/usr/bin/env python3
"""OOPS Mission Control — Tokyo Night TUI for running missions with step selection & manual override."""

from __future__ import annotations

import argparse
import ast
import atexit
from collections import deque
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

# WSL doesn't export COLORTERM=truecolor by default; force 24-bit RGB so Textual
# doesn't quantize Tokyo Night colors to 256-color xterm (which turns darks pitch-black).
os.environ.setdefault("COLORTERM", "truecolor")

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Label, ListItem, ListView, RichLog, Static

from fsw import FlightContext, beep, connect
from fsw.connection import format_alt
from tools.parts import SAVE_DIR as KSP_SAVE_DIR

ROOT = Path(__file__).resolve().parent
PYTHON = str(ROOT / ".venv" / "bin" / "python")
LOGS_DIR = ROOT / "logs"
FLIGHTS_DIR = LOGS_DIR / "flights"
BLUEPRINTS_DIR = ROOT / "docs" / "blueprints"
SHIPS_DIR = KSP_SAVE_DIR / "Ships"
STUDIO_SERVER_SCRIPT = ROOT / "tools" / "studio_server.py"
STUDIO_LOG_PATH = LOGS_DIR / "studio_server.log"
DEFAULT_STUDIO_PORT = 8765

LOG_LINE_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}\s+)?(\d{2}:\d{2}:\d{2})\s+(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+\[([^\]]+)\]\s*(.*)$"
)
STEP_RE = re.compile(r"^===\s+(.+?)\s+===$")
STORED_EXP_RE = re.compile(r"(\d+)\s+experiment", re.I)


@dataclass(frozen=True)
class TelemetrySnapshot:
    connected: bool = False
    scene: str = "OFFLINE"
    warp_label: str = "1x"
    funds: float = 0.0
    science: float = 0.0
    reputation: float = 0.0
    # Flight-only fields
    vessel_name: str = ""
    body_name: str = ""
    biome: str = ""
    situation: str = ""
    alt_m: float = 0.0
    radar_m: float = 0.0
    ap_m: float = 0.0
    pe_m: float = 0.0
    vspd: float = 0.0
    hspd: float = 0.0
    inc_deg: float = 0.0
    stage: int = 0
    stage_dv: float | None = None
    total_dv: float | None = None
    dv_err: str = ""
    ec: float = 0.0
    ec_max: float = 0.0
    signal_pct: float = 0.0
    crew_count: int = 0
    stored_exps: int = 0


@dataclass(frozen=True)
class LogEntry:
    raw: str
    level: str  # DEBUG | INFO | WARN | ERROR | RAW
    ts: str = ""
    tag: str = ""
    msg: str = ""


@dataclass(frozen=True)
class StudioEntry:
    kind: str  # "flight" | "draft" | "craft"
    badge: str  # "FLT" | "DRAFT" | "SPH" | "VAB" | "AUTO"
    name: str
    target_id: str
    editor: str = ""
    mtime: float = 0.0

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.editor}:{self.target_id}"

    def url(self, port: int) -> str:
        base = f"http://127.0.0.1:{port}"
        if self.kind == "flight":
            return f"{base}/?flight={urllib.parse.quote(self.target_id, safe='')}"
        if self.kind == "draft":
            return f"{base}/#/draft/{urllib.parse.quote(self.target_id, safe='')}"
        return f"{base}/#/craft/{self.editor}/{urllib.parse.quote(self.target_id, safe='')}"


def parse_log_line(raw: str) -> LogEntry:
    line = raw.rstrip("\r\n")
    m = LOG_LINE_RE.match(line)
    if not m:
        return LogEntry(raw=line, level="RAW", msg=line)
    ts, lvl, name, msg = m.groups()
    if lvl == "WARNING":
        lvl = "WARN"
    elif lvl == "CRITICAL":
        lvl = "ERROR"
    short = name[5:] if name.startswith("oops.") else name
    return LogEntry(raw=line, level=lvl, ts=ts, tag=short[:9], msg=msg)


def render_log_entry(entry: LogEntry) -> Text:
    if entry.level == "RAW":
        return Text(entry.msg, style="#c0caf5")

    t = Text()
    t.append(entry.ts, style="#565f89")
    t.append(" ")
    lvl_style = {
        "DEBUG": "#565f89",
        "INFO": "#7dcfff",
        "WARN": "#e0af68",
        "ERROR": "bold #f7768e",
    }.get(entry.level, "#c0caf5")
    t.append(f"{entry.level:<5s}", style=lvl_style)
    t.append(" ")
    t.append(f"{entry.tag:<9s}", style="#737aa2")
    t.append(" ")

    sm = STEP_RE.match(entry.msg)
    if sm:
        step = sm.group(1)
        rule = f"── {step} " + "─" * max(4, 38 - len(step))
        t.append(rule, style="bold #7aa2f7")
    elif entry.level == "DEBUG":
        t.append(entry.msg, style="#565f89")
    elif entry.level == "WARN":
        t.append(entry.msg, style="#e0af68")
    elif entry.level == "ERROR":
        t.append(entry.msg, style="bold #f7768e")
    else:
        t.append(entry.msg, style="#c0caf5")
    return t


def _bar(pct: float, width: int = 10) -> tuple[str, str]:
    clamped = max(0.0, min(100.0, pct))
    filled = int(round((clamped / 100.0) * width))
    bar = "█" * filled + "░" * (width - filled)
    color = "#9ece6a" if clamped >= 50.0 else ("#e0af68" if clamped >= 20.0 else "#f7768e")
    return bar, color


def discover_missions() -> list[tuple[str, Path]]:
    missions_dir = ROOT / "missions"
    found: list[tuple[float, str, Path]] = []
    if missions_dir.is_dir():
        for path in missions_dir.glob("*.py"):
            if path.name.startswith("_"):
                continue
            label = path.stem.replace("_", " ").title()
            found.append((path.stat().st_mtime, label, path))
    found.sort(key=lambda x: x[0], reverse=True)
    return [(label, path) for _, label, path in found]


_DRAFT_META_CACHE_LOCK = threading.Lock()
_DRAFT_META_CACHE: dict[Path, tuple[float, str]] = {}
_FLIGHT_META_CACHE: dict[Path, tuple[float, str]] = {}


def discover_studio_items() -> list[StudioEntry]:
    """Scan recorded flights (latest 5), docs/blueprints/*.json drafts, and SPH/VAB *.craft files."""
    entries: list[StudioEntry] = []

    # 0. Recorded flights (latest 5, newest first), cached by (path, mtime)
    if FLIGHTS_DIR.is_dir():
        flight_files: list[tuple[float, Path]] = []
        for fp in FLIGHTS_DIR.glob("*.jsonl"):
            try:
                flight_files.append((fp.stat().st_mtime, fp))
            except OSError:
                continue
        flight_files.sort(key=lambda x: x[0], reverse=True)
        seen_flights = {fp for _, fp in flight_files}
        with _DRAFT_META_CACHE_LOCK:
            for stale in list(_FLIGHT_META_CACHE):
                if stale not in seen_flights:
                    _FLIGHT_META_CACHE.pop(stale, None)
        for mtime, fp in flight_files[:5]:
            cached_label: str | None = None
            with _DRAFT_META_CACHE_LOCK:
                cached = _FLIGHT_META_CACHE.get(fp)
                if cached is not None and cached[0] == mtime:
                    cached_label = cached[1]
            if cached_label is not None:
                label = cached_label
            else:
                label = fp.stem.replace("_", " ")
                try:
                    with fp.open("r", encoding="utf-8", errors="replace") as fh:
                        first_line = fh.readline().strip()
                    if first_line:
                        meta = json.loads(first_line)
                        if isinstance(meta, dict) and meta.get("type") == "meta":
                            mission = str(meta.get("mission") or fp.stem)
                            ts = time.strftime("%H:%M", time.localtime(mtime))
                            label = f"{mission} ({ts})"
                except (OSError, ValueError):
                    pass
                with _DRAFT_META_CACHE_LOCK:
                    _FLIGHT_META_CACHE[fp] = (mtime, label)
            entries.append(
                StudioEntry(
                    kind="flight",
                    badge="FLT",
                    name=label,
                    target_id=fp.stem,
                    mtime=mtime,
                )
            )

    # 1. Draft blueprints (newest first), cached by (path, mtime)
    if BLUEPRINTS_DIR.is_dir():
        draft_files: list[tuple[float, Path]] = []
        for jf in BLUEPRINTS_DIR.glob("*.json"):
            try:
                draft_files.append((jf.stat().st_mtime, jf))
            except OSError:
                continue
        draft_files.sort(key=lambda x: x[0], reverse=True)
        seen_paths = {jf for _, jf in draft_files}
        with _DRAFT_META_CACHE_LOCK:
            for stale in list(_DRAFT_META_CACHE):
                if stale not in seen_paths:
                    _DRAFT_META_CACHE.pop(stale, None)
        for mtime, jf in draft_files:
            cached_name: str | None = None
            with _DRAFT_META_CACHE_LOCK:
                cached = _DRAFT_META_CACHE.get(jf)
                if cached is not None and cached[0] == mtime:
                    cached_name = cached[1]
            if cached_name is not None:
                name = cached_name
            else:
                name = jf.stem.replace("_", " ").title()
                try:
                    spec = json.loads(jf.read_text(encoding="utf-8"))
                    if isinstance(spec, dict) and spec.get("name"):
                        name = str(spec["name"])
                except (OSError, ValueError):
                    pass
                with _DRAFT_META_CACHE_LOCK:
                    _DRAFT_META_CACHE[jf] = (mtime, name)
            entries.append(
                StudioEntry(
                    kind="draft",
                    badge="DRAFT",
                    name=name,
                    target_id=jf.stem,
                    mtime=mtime,
                )
            )

    # 2. SPH then VAB crafts (each sorted by mtime desc; skip Auto-Saved Ship unless sole file)
    for editor in ("SPH", "VAB"):
        folder = SHIPS_DIR / editor
        if not folder.is_dir():
            continue
        regular: list[tuple[float, Path]] = []
        autosave: list[tuple[float, Path]] = []
        for cf in folder.glob("*.craft"):
            try:
                mtime = cf.stat().st_mtime
            except OSError:
                continue
            if cf.name == "Auto-Saved Ship.craft":
                autosave.append((mtime, cf))
            else:
                regular.append((mtime, cf))
        regular.sort(key=lambda x: x[0], reverse=True)
        if regular:
            for mtime, cf in regular:
                entries.append(
                    StudioEntry(
                        kind="craft",
                        badge=editor,
                        name=cf.stem,
                        target_id=cf.stem,
                        editor=editor,
                        mtime=mtime,
                    )
                )
        elif autosave:
            for mtime, cf in autosave:
                entries.append(
                    StudioEntry(
                        kind="craft",
                        badge="AUTO",
                        name=cf.stem,
                        target_id=cf.stem,
                        editor=editor,
                        mtime=mtime,
                    )
                )

    return entries


def _check_studio_health(port: int, timeout: float = 0.6) -> dict | None:
    """Return parsed /api/health payload if Craft Studio is listening on 127.0.0.1:<port>."""
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and data.get("status") == "ok":
                return data
    except Exception:
        pass
    return None


def _open_in_browser(url: str) -> tuple[bool, str]:
    """Open URL in the user's Windows browser from WSL2 (non-blocking, zero shell=True)."""
    win_cwd = "/mnt/c" if Path("/mnt/c").is_dir() else None
    candidates: list[tuple[str, list[str], str | None]] = []

    wslview = shutil.which("wslview")
    if wslview:
        candidates.append(("wslview", [wslview, url], None))

    pwsh = shutil.which("powershell.exe") or (
        "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        if Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe").exists()
        else None
    )
    if pwsh:
        ps_url = url.replace("'", "''")
        candidates.append(
            (
                "powershell.exe",
                [pwsh, "-NoProfile", "-NonInteractive", "-Command", f"Start-Process '{ps_url}'"],
                win_cwd,
            )
        )

    explorer = shutil.which("explorer.exe") or (
        "/mnt/c/Windows/explorer.exe" if Path("/mnt/c/Windows/explorer.exe").exists() else None
    )
    if explorer:
        candidates.append(("explorer.exe", [explorer, url], win_cwd))

    for label, argv, cwd in candidates:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=cwd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            threading.Thread(target=proc.wait, daemon=True, name=f"reap-{label}").start()
            return True, label
        except OSError:
            continue

    try:
        if webbrowser.open(url):
            return True, "webbrowser"
    except Exception:
        pass
    return False, "none"


def extract_mission_steps(path: Path) -> list[str]:
    """Parse `mission.step("name")` calls in source order via AST (zero execution)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError):
        return []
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
    return [name for _, name in ordered]


def _read_dv(conn, vessel) -> tuple[float | None, float | None, str]:
    """Query KER once for (active_stage_dv, total_dv, err_str)."""
    try:
        ker = getattr(conn, "kerbal_engineer_redux", None)
        if ker is None or not ker.available:
            return None, None, "KER n/a"
        stages = list(ker.stages(vessel))
        if not stages:
            return 0.0, 0.0, ""
        cur = vessel.control.current_stage
        tot = max((max(0.0, float(s.total_delta_v)) for s in stages), default=0.0)
        if tot <= 0.0:
            tot = sum(max(0.0, float(s.delta_v)) for s in stages)
        stg: float | None = None
        for s in stages:
            if s.number == cur:
                stg = max(0.0, float(s.delta_v))
                break
        if stg is None:
            for s in reversed(stages):
                if float(s.delta_v) > 0.0:
                    stg = float(s.delta_v)
                    break
        return (0.0 if stg is None else stg), tot, ""
    except Exception as exc:
        return None, None, type(exc).__name__


def _read_stored_experiments(vessel) -> int:
    total = 0
    try:
        for mod in vessel.parts.modules_with_name("ModuleScienceContainer"):
            for fld in mod.field_list:
                if fld.gui_name == "Status":
                    m = STORED_EXP_RE.search(str(fld.value))
                    if m:
                        total += int(m.group(1))
                    break
    except Exception:
        pass
    return total


def _disarm_vessel_krpc() -> tuple[bool, str]:
    """Independent kRPC emergency disarm: cut throttle, stop warp, disable all MechJeb autopilots."""
    conn = None
    try:
        conn = connect(name="OOPS MC Safe", handshake_timeout=1.5)
        ctx = FlightContext(conn)
        if ctx.scene != "flight":
            return True, f"Scene is {ctx.scene} (no active flight vessel)."
        sc = ctx.sc
        v = ctx.vessel
        actions = [
            lambda: setattr(v.control, "throttle", 0.0),
            lambda: setattr(sc, "rails_warp_factor", 0),
            lambda: setattr(sc, "physics_warp_factor", 0),
        ]
        try:
            mj = ctx.mj
            actions.extend(
                [
                    lambda: mj.ascent_guidance.abort_timed_launch(),
                    lambda: setattr(mj.ascent_guidance, "enabled", False),
                    lambda: mj.maneuver_planner.abort_node_execution(),
                    lambda: mj.landing_guidance.abort_autoland(),
                    lambda: setattr(mj.rendezvous_autopilot, "enabled", False),
                    lambda: setattr(mj.docking_autopilot, "enabled", False),
                    lambda: (
                        setattr(mj.smart_ass, "autopilot_mode", mj.SmartASSAutopilotMode.off),
                        mj.smart_ass.update(False),
                    ),
                ]
            )
        except Exception:
            pass
        for act in actions:
            try:
                act()
            except Exception:
                pass
        return True, f"Safed {v.name}: throttle=0, warp=1x, MechJeb disarmed."
    except Exception as exc:
        return False, f"kRPC disarm unavailable ({type(exc).__name__})."
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


class TelemetryWorker(threading.Thread):
    """Persistent kRPC connection using native push streams (2 Hz) for live TUI telemetry."""

    def __init__(self, on_snapshot) -> None:
        super().__init__(daemon=True, name="krpc-telemetry")
        self.on_snapshot = on_snapshot
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            conn = None
            try:
                conn = connect(name="OOPS MC", handshake_timeout=1.5)
                self._stream_loop(conn)
            except Exception:
                self.on_snapshot(TelemetrySnapshot(connected=False))
                self.stop_event.wait(2.0)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _stream_loop(self, conn) -> None:
        ctx = FlightContext(conn)
        sc = conn.space_center

        s_scene = conn.add_stream(getattr, conn.krpc, "game_scene")
        s_funds = conn.add_stream(getattr, sc, "funds")
        s_sci = conn.add_stream(getattr, sc, "science")
        s_rep = conn.add_stream(getattr, sc, "reputation")
        s_rwarp = conn.add_stream(getattr, sc, "rails_warp_factor")
        s_pwarp = conn.add_stream(getattr, sc, "physics_warp_factor")
        for st in (s_scene, s_funds, s_sci, s_rep, s_rwarp, s_pwarp):
            st.rate = 2.0

        flight_streams: dict[str, object] = {}
        tracked_vessel_id: int | None = None
        tick_count = 0
        cached_stored_exps = 0

        def _clear_flight_streams() -> None:
            nonlocal tracked_vessel_id, cached_stored_exps
            for st in flight_streams.values():
                try:
                    st.remove()
                except Exception:
                    pass
            flight_streams.clear()
            tracked_vessel_id = None
            cached_stored_exps = 0

        try:
            while not self.stop_event.is_set():
                scene_obj = s_scene()
                scene = scene_obj.name if scene_obj else "unknown"

                rw = int(s_rwarp() or 0)
                pw = int(s_pwarp() or 0)
                if pw > 0:
                    warp_label = f"{pw + 1}x phys"
                elif rw > 0:
                    rates = (1, 5, 10, 50, 100, 1000, 10000, 100000)
                    warp_label = f"{rates[min(rw, len(rates) - 1)]}x"
                else:
                    warp_label = "1x"

                snap_kw: dict[str, object] = {
                    "connected": True,
                    "scene": scene.upper(),
                    "warp_label": warp_label,
                    "funds": float(s_funds() or 0.0),
                    "science": float(s_sci() or 0.0),
                    "reputation": float(s_rep() or 0.0),
                }

                if scene == "flight":
                    v = sc.active_vessel
                    vid = getattr(v, "_object_id", id(v))
                    if vid != tracked_vessel_id:
                        _clear_flight_streams()
                        srf = v.orbit.body.reference_frame
                        fl_body = v.flight(srf)
                        fl_surf = v.flight()
                        flight_streams = {
                            "alt": conn.add_stream(getattr, fl_surf, "mean_altitude"),
                            "radar": conn.add_stream(getattr, fl_surf, "surface_altitude"),
                            "vspd": conn.add_stream(getattr, fl_body, "vertical_speed"),
                            "hspd": conn.add_stream(getattr, fl_body, "horizontal_speed"),
                            "ap": conn.add_stream(getattr, v.orbit, "apoapsis_altitude"),
                            "pe": conn.add_stream(getattr, v.orbit, "periapsis_altitude"),
                            "inc": conn.add_stream(getattr, v.orbit, "inclination"),
                            "sit": conn.add_stream(getattr, v, "situation"),
                            "biome": conn.add_stream(getattr, v, "biome"),
                            "stage": conn.add_stream(getattr, v.control, "current_stage"),
                            "sig": conn.add_stream(getattr, v.comms, "signal_strength"),
                            "comms": conn.add_stream(getattr, v.comms, "can_communicate"),
                        }
                        for st in flight_streams.values():
                            st.rate = 2.0
                        tracked_vessel_id = vid
                        tick_count = 0

                    if tick_count % 4 == 0:
                        cached_stored_exps = _read_stored_experiments(v)
                    tick_count += 1

                    ec, ec_max = ctx.ec()
                    sig = float(flight_streams["sig"]() or 0.0) * 100.0 if flight_streams["comms"]() else 0.0
                    stg_dv, tot_dv, dv_err = _read_dv(conn, v)
                    crew_count = len(v.crew)
                    snap_kw.update(
                        vessel_name=v.name,
                        body_name=v.orbit.body.name,
                        biome=str(flight_streams["biome"]() or ""),
                        situation=flight_streams["sit"]().name,
                        alt_m=float(flight_streams["alt"]() or 0.0),
                        radar_m=float(flight_streams["radar"]() or 0.0),
                        ap_m=float(flight_streams["ap"]() or 0.0),
                        pe_m=float(flight_streams["pe"]() or 0.0),
                        vspd=float(flight_streams["vspd"]() or 0.0),
                        hspd=float(flight_streams["hspd"]() or 0.0),
                        inc_deg=math.degrees(float(flight_streams["inc"]() or 0.0)),
                        stage=int(flight_streams["stage"]() or 0),
                        stage_dv=stg_dv,
                        total_dv=tot_dv,
                        dv_err=dv_err,
                        ec=ec,
                        ec_max=ec_max,
                        signal_pct=sig,
                        crew_count=crew_count,
                        stored_exps=cached_stored_exps,
                    )
                else:
                    _clear_flight_streams()

                self.on_snapshot(TelemetrySnapshot(**snap_kw))
                self.stop_event.wait(0.75)
        finally:
            _clear_flight_streams()


class MissionItem(ListItem):
    def __init__(self, key: str, label: str, path: Path) -> None:
        super().__init__(Label(label))
        self.mission_key = key
        self.mission_path = path


class StepItem(ListItem):
    def __init__(self, step_name: str, label: str) -> None:
        super().__init__(Label(label))
        self.step_name = step_name


class StudioItem(ListItem):
    _BADGE_STYLES = {
        "FLT": "bold #e0af68",
        "DRAFT": "bold #bb9af7",
        "SPH": "bold #7dcfff",
        "VAB": "bold #9ece6a",
        "AUTO": "#565f89",
    }

    def __init__(self, entry: StudioEntry) -> None:
        txt = Text(no_wrap=True, overflow="ellipsis")
        txt.append(f"[{entry.badge}] ", style=self._BADGE_STYLES.get(entry.badge, "#7aa2f7"))
        txt.append(entry.name, style="#c0caf5")
        super().__init__(Label(txt))
        self.entry = entry


class MissionControlApp(App):
    TITLE = "OOPS Mission Control"
    CSS = """
    * {
        scrollbar-color: #383a42 #1e1e1e;
        scrollbar-color-hover: #545866 #1e1e1e;
        scrollbar-color-active: #7aa2f7 #1e1e1e;
        scrollbar-background: #1e1e1e;
        scrollbar-size-vertical: 1;
        scrollbar-size-horizontal: 1;
    }
    Screen {
        background: #1e1e1e;
        color: #c0caf5;
    }
    #status-bar {
        height: 2;
        padding: 0 2;
        content-align: left middle;
        background: #1e1e1e;
        border-bottom: solid #33353d;
    }
    #body {
        height: 1fr;
        background: #1e1e1e;
    }
    #sidebar {
        width: 36;
        background: #1e1e1e;
        border-right: solid #33353d;
        padding: 0 1;
    }
    #sidebar.compact {
        width: 34;
    }
    #vessel-card {
        height: auto;
        padding: 1 1;
        background: #1e1e1e;
        border-bottom: solid #33353d;
    }
    .section-title {
        padding: 1 1 0 1;
        background: #1e1e1e;
        color: #7aa2f7;
        text-style: bold;
    }
    #mission-list {
        height: auto;
        max-height: 7;
        background: #1e1e1e;
        border-bottom: solid #33353d;
        padding: 0 0 1 0;
    }
    #step-list {
        height: 1fr;
        background: #1e1e1e;
        border: none;
        padding: 0;
    }
    ListView:focus {
        border: none;
    }
    ListView > ListItem {
        padding: 0 1;
        background: #1e1e1e;
        color: #a9b1d6;
    }
    ListView > ListItem:hover {
        background: #292929;
        color: #c0caf5;
    }
    ListView > ListItem.--highlight {
        background: #292929;
        color: #7aa2f7;
        text-style: bold;
    }
    #main-pane {
        width: 1fr;
        background: #1e1e1e;
    }
    #control-bar {
        height: 3;
        padding: 0 1;
        align: left middle;
        background: #1e1e1e;
        border-bottom: solid #33353d;
    }
    #control-bar Button {
        min-width: 10;
        height: 1;
        margin: 0 1 0 0;
        padding: 0 1;
        border: none;
        background: #292e42;
        color: #c0caf5;
        text-style: bold;
    }
    #control-bar Button:hover {
        background: #363c54;
    }
    #control-bar Button:disabled {
        background: #24252a;
        color: #565f89;
        text-style: none;
    }
    #btn-run {
        background: #2e4a38;
        color: #9ece6a;
    }
    #btn-run:hover {
        background: #385c45;
    }
    #btn-continue.ready {
        background: #4d4222;
        color: #e0af68;
    }
    #btn-continue.ready:hover {
        background: #61522b;
    }
    #btn-manual {
        background: #3b3524;
        color: #e0af68;
    }
    #btn-manual.resume-mode {
        background: #263d52;
        color: #7dcfff;
    }
    #btn-manual.resume-mode:hover {
        background: #304d66;
    }
    #btn-abort {
        background: #4a232b;
        color: #f7768e;
    }
    #btn-abort:hover {
        background: #632d38;
    }
    #step-strip {
        height: 2;
        padding: 0 2;
        background: #1e1e1e;
        color: #a9b1d6;
        border-bottom: solid #33353d;
    }
    #log-view {
        height: 1fr;
        background: #1e1e1e;
        padding: 0 2;
    }
    #studio-pane {
        width: 30;
        background: #1e1e1e;
        border-left: solid #33353d;
        padding: 0 1;
    }
    #studio-pane.compact {
        width: 26;
    }
    #studio-pane.hidden {
        display: none;
    }
    #studio-actions {
        height: 2;
        padding: 0 1;
        align: left middle;
        background: #1e1e1e;
        border-bottom: solid #33353d;
    }
    #studio-actions Button {
        min-width: 4;
        height: 1;
        margin: 0 1 0 0;
        padding: 0 1;
        border: none;
        background: #292e42;
        color: #c0caf5;
        text-style: bold;
    }
    #studio-actions Button:hover {
        background: #363c54;
    }
    #btn-studio-open {
        background: #223447;
        color: #7dcfff;
    }
    #btn-studio-open:hover {
        background: #2c455e;
    }
    #btn-studio-refresh {
        background: #292e42;
        color: #a9b1d6;
    }
    #studio-list {
        height: 1fr;
        background: #1e1e1e;
        border: none;
        padding: 0;
    }
    Footer {
        height: 2;
        background: #1e1e1e;
        color: #6b7089;
        border-top: solid #33353d;
    }
    FooterKey {
        background: #1e1e1e;
    }
    FooterKey .footer-key--key {
        background: #1e1e1e;
        color: #7aa2f7;
        text-style: bold;
    }
    FooterKey .footer-key--description {
        background: #1e1e1e;
        color: #8e94b2;
    }
    """

    BINDINGS = [
        Binding("r", "run_selected", "Run"),
        Binding("c", "continue_handover", "Continue"),
        Binding("m", "toggle_manual", "Manual"),
        Binding("x", "abort_run", "Abort"),
        Binding("d", "toggle_debug", "Debug"),
        Binding("f", "toggle_follow", "Follow"),
        Binding("b", "toggle_sound", "Sound"),
        Binding("s", "focus_studio", "Studio"),
        Binding("o", "open_studio_item", "Open"),
        Binding("u", "open_studio_home", "Web"),
        Binding("g", "refresh_studio", "Rescan"),
        Binding("v", "toggle_studio_pane", "Pane", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, *, studio_enabled: bool = True, studio_port: int = DEFAULT_STUDIO_PORT) -> None:
        super().__init__()
        self.theme = "tokyo-night"
        self.snapshot = TelemetrySnapshot()
        self.show_debug = False
        self.auto_follow = True
        self.sound = True
        self.log_buffer: deque[LogEntry] = deque(maxlen=2000)
        self.steps_seen: list[str] = []

        # Mission & step selection state
        self.selected_mission: tuple[str, Path] | None = None
        self.mission_steps: list[str] = []
        self.selected_step: str | None = None

        # Active process & manual override state
        self.active_proc: subprocess.Popen | None = None
        self.active_name: str | None = None
        self.active_path: Path | None = None
        self.awaiting_handover = False
        self.manual_override = False
        self.manual_resume_mission: tuple[str, Path] | None = None
        self.manual_resume_step: str | None = None
        self._manual_stop_requested = False

        # Craft Studio server & launcher state
        self.studio_enabled = studio_enabled
        self.studio_port = studio_port
        self.studio_status = "starting" if studio_enabled else "off"
        self.studio_items: list[StudioEntry] = []
        self.selected_studio_item: StudioEntry | None = None
        self._studio_sig: tuple[str, ...] = ()
        self._studio_lock = threading.RLock()
        self._studio_proc: subprocess.Popen | None = None
        self._studio_owned = False
        self._studio_atexit_registered = False
        self._studio_booting = False
        self._studio_reprobing = False
        self._studio_discovering = False
        self._shutting_down = threading.Event()
        self._shutdown_requested = False

        self._tail_path: Path | None = None
        self._tail_offset = 0
        self._missions_sig: tuple[str, ...] = ()
        self._steps_sig: tuple[str, ...] = ()
        self._telemetry: TelemetryWorker | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="status-bar")
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Static(id="vessel-card")
                yield Static("MISSIONS", classes="section-title")
                yield ListView(id="mission-list")
                yield Static("STEPS (select start / resume)", id="steps-title", classes="section-title")
                yield ListView(id="step-list")
            with Vertical(id="main-pane"):
                with Horizontal(id="control-bar"):
                    yield Button("▶ Run", id="btn-run")
                    yield Button("✓ Continue", id="btn-continue", disabled=True)
                    yield Button("✋ Take Control", id="btn-manual", disabled=True)
                    yield Button("✕ Abort & Safe", id="btn-abort")
                yield Static(id="step-strip")
                yield RichLog(id="log-view", auto_scroll=True, wrap=True, highlight=False)
            with Vertical(id="studio-pane"):
                yield Static("STUDIO · FLIGHTS & CRAFTS", id="studio-title", classes="section-title")
                with Horizontal(id="studio-actions"):
                    yield Button("↗ Open Studio", id="btn-studio-open")
                    yield Button("↻", id="btn-studio-refresh")
                yield ListView(id="studio-list")
        yield Footer(show_command_palette=False, compact=True)

    def on_mount(self) -> None:
        self._apply_responsive_layout(self.size.width)
        self._refresh_missions(force=True)
        self._start_studio_discovery(force=True)
        self._render_status()
        self._render_vessel()
        self._render_steps_strip()
        self._sync_controls()
        if self.studio_enabled:
            with self._studio_lock:
                self._studio_booting = True
            threading.Thread(target=self._start_studio_server, daemon=True, name="studio-boot").start()
        self._telemetry = TelemetryWorker(lambda snap: self.call_from_thread(self._on_snapshot, snap))
        self._telemetry.start()
        self.set_interval(0.35, self._poll_latest_log)
        self.set_interval(1.5, self._refresh_missions)
        self.set_interval(5.0, self._poll_studio)

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout(event.size.width)

    def _apply_responsive_layout(self, width: int) -> None:
        compact = width < 124
        self.query_one("#sidebar", Vertical).set_class(compact, "compact")
        self.query_one("#studio-pane", Vertical).set_class(compact, "compact")

    def _is_shutting_down(self) -> bool:
        return self._shutdown_requested or self._shutting_down.is_set()

    def on_unmount(self) -> None:
        self._shutdown_requested = True
        self._shutting_down.set()
        if self._telemetry:
            self._telemetry.stop_event.set()
        self._stop_proc()
        self.shutdown_studio()

    def _is_running(self) -> bool:
        return self.active_proc is not None and self.active_proc.poll() is None

    def _mc_log(self, level: str, msg: str) -> None:
        self._append_entry(LogEntry(raw="", level=level, ts=time.strftime("%H:%M:%S"), tag="mc", msg=msg))

    def _studio_log(self, level: str, msg: str) -> None:
        self._append_entry(LogEntry(raw="", level=level, ts=time.strftime("%H:%M:%S"), tag="studio", msg=msg))

    def _start_studio_server(self) -> None:
        try:
            if self._is_shutting_down():
                return
            port = self.studio_port
            existing = _check_studio_health(port, timeout=0.6)
            if existing is not None:
                self._safe_ui_call(
                    self._on_studio_state,
                    "reused",
                    f"Connected to existing Craft Studio at http://127.0.0.1:{port}",
                )
                return

            if not STUDIO_SERVER_SCRIPT.is_file():
                self._safe_ui_call(
                    self._on_studio_state,
                    "error",
                    f"Studio server script not found: {STUDIO_SERVER_SCRIPT}",
                )
                return

            with self._studio_lock:
                if self._is_shutting_down():
                    return
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                log_fh = STUDIO_LOG_PATH.open("w", encoding="utf-8", buffering=1)
                try:
                    proc = subprocess.Popen(
                        [PYTHON, str(STUDIO_SERVER_SCRIPT), "--host", "127.0.0.1", "--port", str(port)],
                        cwd=str(ROOT),
                        stdout=subprocess.DEVNULL,
                        stderr=log_fh,
                        start_new_session=True,
                    )
                except OSError as exc:
                    self._safe_ui_call(
                        self._on_studio_state,
                        "error",
                        f"Failed to spawn Craft Studio: {exc}",
                    )
                    return
                finally:
                    try:
                        log_fh.close()
                    except Exception:
                        pass
                self._studio_proc = proc
                self._studio_owned = True
                if not self._studio_atexit_registered:
                    atexit.register(self.shutdown_studio)
                    self._studio_atexit_registered = True

            # Wait for /api/health to come online (up to ~15s for cold PartConfigIndex load)
            deadline = time.monotonic() + 15.0
            while not self._is_shutting_down() and time.monotonic() < deadline:
                rc = proc.poll()
                if rc is not None:
                    self._safe_ui_call(
                        self._on_studio_state,
                        "error",
                        f"Craft Studio exited early (code {rc}); see logs/studio_server.log",
                    )
                    return
                if _check_studio_health(port, timeout=0.4) is not None:
                    self._safe_ui_call(
                        self._on_studio_state,
                        "live",
                        f"Craft Studio live at http://127.0.0.1:{port}",
                    )
                    return
                self._shutting_down.wait(0.25)

            if not self._is_shutting_down():
                if _check_studio_health(port, timeout=0.5) is not None:
                    self._safe_ui_call(
                        self._on_studio_state,
                        "live",
                        f"Craft Studio live at http://127.0.0.1:{port}",
                    )
                elif proc.poll() is None:
                    self._safe_ui_call(
                        self._on_studio_state,
                        "starting",
                        f"Craft Studio still initializing on :{port} (see logs/studio_server.log)",
                    )
        finally:
            with self._studio_lock:
                self._studio_booting = False

    def _safe_ui_call(self, fn, *args) -> None:
        if self._is_shutting_down():
            return
        try:
            self.call_from_thread(fn, *args)
        except Exception:
            pass

    def _on_studio_state(self, status: str, msg: str = "") -> None:
        if status in ("live", "reused") and self.studio_status == status:
            return
        self.studio_status = status
        self._render_status()
        if msg:
            lvl = "WARN" if status == "error" else "INFO"
            self._studio_log(lvl, msg)

    def shutdown_studio(self) -> None:
        """Terminate our managed Studio server subprocess if we spawned it (never kills reused servers)."""
        self._shutdown_requested = True
        self._shutting_down.set()
        with self._studio_lock:
            proc = self._studio_proc
            owned = self._studio_owned
            self._studio_proc = None
            self._studio_owned = False

        if owned and proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass

    def _poll_studio(self) -> None:
        self._start_studio_discovery(force=False, log_result=False)
        if self.studio_enabled and self._studio_owned and self._studio_proc is not None:
            rc = self._studio_proc.poll()
            if rc is not None and self.studio_status != "error":
                self._on_studio_state("error", f"Craft Studio server stopped unexpectedly (exit {rc}).")
            elif rc is None and self.studio_status == "starting" and not self._studio_booting:
                self._start_studio_health_reprobe()

    def _start_studio_health_reprobe(self) -> None:
        with self._studio_lock:
            if self._studio_reprobing or self._is_shutting_down():
                return
            self._studio_reprobing = True

        def _worker() -> None:
            try:
                if self._is_shutting_down():
                    return
                if _check_studio_health(self.studio_port, timeout=0.6) is not None:
                    with self._studio_lock:
                        status = "live" if self._studio_owned else "reused"
                    self._safe_ui_call(
                        self._on_studio_state,
                        status,
                        f"Craft Studio live at http://127.0.0.1:{self.studio_port}",
                    )
            finally:
                with self._studio_lock:
                    self._studio_reprobing = False

        threading.Thread(target=_worker, daemon=True, name="studio-reprobe").start()

    def _start_studio_discovery(self, *, force: bool = False, log_result: bool = False) -> None:
        with self._studio_lock:
            if self._studio_discovering or self._is_shutting_down():
                return
            self._studio_discovering = True

        def _worker() -> None:
            try:
                if self._is_shutting_down():
                    return
                items = discover_studio_items()
                self._safe_ui_call(self._apply_studio_items, items, force, log_result)
            finally:
                with self._studio_lock:
                    self._studio_discovering = False

        threading.Thread(target=_worker, daemon=True, name="studio-discover").start()

    def _apply_studio_items(
        self,
        items: list[StudioEntry],
        force: bool = False,
        log_result: bool = False,
    ) -> tuple[int, int, int, int]:
        sig = tuple(f"{e.key}:{e.badge}:{e.name}:{int(e.mtime)}" for e in items)
        flights_n = sum(1 for e in items if e.kind == "flight")
        drafts_n = sum(1 for e in items if e.kind == "draft")
        sph_n = sum(1 for e in items if e.editor == "SPH")
        vab_n = sum(1 for e in items if e.editor == "VAB")
        if force or sig != self._studio_sig:
            self._studio_sig = sig
            self.studio_items = items

            lv = self.query_one("#studio-list", ListView)
            prev_key = self.selected_studio_item.key if self.selected_studio_item else None
            lv.clear()
            if not items:
                self.selected_studio_item = None
                lv.append(ListItem(Label("No flights, drafts or crafts")))
            else:
                highlight_idx = 0
                matched: StudioEntry | None = None
                for idx, entry in enumerate(items):
                    lv.append(StudioItem(entry))
                    if prev_key is not None and entry.key == prev_key:
                        highlight_idx = idx
                        matched = entry
                self.selected_studio_item = matched or items[0]
                lv.index = highlight_idx
        if log_result:
            self._studio_log(
                "INFO",
                f"Rescanned: {flights_n} flight(s), {drafts_n} draft(s), {sph_n} SPH, {vab_n} VAB craft(s).",
            )
        return flights_n, drafts_n, sph_n, vab_n

    def _open_studio_url(self, url: str) -> None:
        if not self.studio_enabled and _check_studio_health(self.studio_port, timeout=0.3) is None:
            self._studio_log(
                "WARN",
                f"Studio server is off (--no-studio). Start tools/studio_server.py to view {url}",
            )
            return
        ok, method = _open_in_browser(url)
        if ok:
            self._studio_log("INFO", f"Opened {url}")
        else:
            self._studio_log("INFO", f"URL ready (Ctrl+Click): {url} (no browser launcher: {method})")

    def _refresh_missions(self, force: bool = False) -> None:
        missions = discover_missions()
        sel_key = self.selected_mission[0] if self.selected_mission else None
        sig = tuple(
            f"{p.stem}:{self.active_name == p.stem}:{self.manual_override and self.manual_resume_mission and self.manual_resume_mission[0] == p.stem}:{sel_key == p.stem}"
            for _, p in missions
        )
        if not force and sig == self._missions_sig:
            return
        self._missions_sig = sig

        lv = self.query_one("#mission-list", ListView)
        lv.clear()
        if not missions:
            self.selected_mission = None
            self.mission_steps = []
            self.selected_step = None
            lv.append(ListItem(Label("No active missions in missions/")))
            self._refresh_step_list(force=True)
            self._sync_controls()
            return

        # Keep current selection if still present, otherwise auto-select newest mission.
        valid_paths = {p.stem: (p.stem, p) for _, p in missions}
        if self.selected_mission is None or self.selected_mission[0] not in valid_paths:
            self.selected_mission = (missions[0][1].stem, missions[0][1])
            self.selected_step = None

        highlight_idx = 0
        for idx, (label, path) in enumerate(missions):
            if self.active_name == path.stem:
                badge = " [RUN]"
            elif self.manual_override and self.manual_resume_mission and self.manual_resume_mission[0] == path.stem:
                badge = " [MANUAL]"
            else:
                badge = ""
            lv.append(MissionItem(path.stem, f"▶ {label}{badge}", path))
            if self.selected_mission and self.selected_mission[0] == path.stem:
                highlight_idx = idx
        lv.index = highlight_idx
        self._refresh_step_list(force=True)
        self._sync_controls()

    def _refresh_step_list(self, force: bool = False) -> None:
        if self.selected_mission is None:
            steps: list[str] = []
        else:
            steps = extract_mission_steps(self.selected_mission[1])
        self.mission_steps = steps

        if steps and (self.selected_step is None or self.selected_step.lower() not in {s.lower() for s in steps}):
            self.selected_step = steps[0]
        elif not steps:
            self.selected_step = None

        seen_lower = [s.lower() for s in self.steps_seen]
        active_lower = seen_lower[-1] if seen_lower else None
        is_same_as_active = bool(
            self.selected_mission
            and (
                (self.active_name == self.selected_mission[0])
                or (self.manual_resume_mission and self.manual_resume_mission[0] == self.selected_mission[0])
            )
        )
        sig = tuple(
            f"{s}:{is_same_as_active}:{active_lower}:{len(seen_lower)}:{self.manual_override}:{self.selected_step}"
            for s in steps
        )
        if not force and sig == self._steps_sig:
            return
        self._steps_sig = sig

        lv = self.query_one("#step-list", ListView)
        lv.clear()
        if not steps:
            lv.append(ListItem(Label("No steps detected")))
            return

        highlight_idx = 0
        for idx, step in enumerate(steps):
            sl = step.lower()
            if is_same_as_active and sl == active_lower:
                icon = "⏸" if self.manual_override else ("●" if self._is_running() else "✓")
            elif is_same_as_active and sl in seen_lower:
                icon = "✓"
            else:
                icon = "○"
            lv.append(StepItem(step, f"{icon} {idx + 1:2d}. {step}"))
            if self.selected_step and sl == self.selected_step.lower():
                highlight_idx = idx
        lv.index = highlight_idx

    def _sync_controls(self) -> None:
        running = self._is_running()
        btn_run = self.query_one("#btn-run", Button)
        btn_cont = self.query_one("#btn-continue", Button)
        btn_man = self.query_one("#btn-manual", Button)

        # Run button
        has_mission = self.selected_mission is not None
        btn_run.disabled = running or not has_mission
        if has_mission and self.selected_step and self.mission_steps and self.selected_step != self.mission_steps[0]:
            btn_run.label = f"▶ From {self.selected_step}"
        else:
            btn_run.label = "▶ Run"

        # Continue handover button
        btn_cont.disabled = not (running and self.awaiting_handover)
        if running and self.awaiting_handover:
            btn_cont.add_class("ready")
            btn_cont.label = "✓ Continue (ENTER)"
        else:
            btn_cont.remove_class("ready")
            btn_cont.label = "✓ Continue"

        # Manual override <-> Give Back button
        if running:
            btn_man.disabled = False
            btn_man.remove_class("resume-mode")
            btn_man.label = "✋ Take Control"
        elif self.manual_override and self.manual_resume_mission is not None:
            btn_man.disabled = False
            btn_man.add_class("resume-mode")
            resume_step = self.selected_step or self.manual_resume_step
            btn_man.label = f"▶ Give Back ({resume_step})" if resume_step else "▶ Give Back"
        else:
            btn_man.disabled = True
            btn_man.remove_class("resume-mode")
            btn_man.label = "✋ Take Control"

    def _on_snapshot(self, snap: TelemetrySnapshot) -> None:
        self.snapshot = snap
        self._render_status()
        self._render_vessel()

    def _render_status(self) -> None:
        s = self.snapshot
        t = Text()
        if s.connected:
            t.append("● KSP", style="bold #9ece6a")
            t.append(f"  {s.scene:<8s}", style="bold #c0caf5")
            warp_style = "#e0af68" if s.warp_label != "1x" else "#565f89"
            t.append(f"  {s.warp_label:<7s}", style=warp_style)
            t.append(" │ ", style="#292e42")
            t.append("Funds ", style="#565f89")
            t.append(f"{s.funds:,.0f}", style="#e0af68")
            t.append("   Sci ", style="#565f89")
            t.append(f"{s.science:.1f}", style="#7dcfff")
            t.append("   Rep ", style="#565f89")
            t.append(f"{s.reputation:.0f}", style="#bb9af7")
        else:
            t.append("○ KSP OFFLINE", style="bold #f7768e")
            t.append("   waiting for kRPC :50000", style="#565f89")
        if self.manual_override:
            t.append("   │ ", style="#292e42")
            t.append("MANUAL OVERRIDE", style="bold #e0af68")
        t.append("   │ ", style="#292e42")
        if self.studio_status in ("live", "reused"):
            t.append("● ", style="bold #9ece6a")
            t.append(f"STUDIO :{self.studio_port}", style="bold #7dcfff")
        elif self.studio_status == "starting":
            t.append(f"◐ STUDIO :{self.studio_port}", style="#e0af68")
        elif self.studio_status == "error":
            t.append("✕ STUDIO ERR", style="bold #f7768e")
        else:
            t.append("○ STUDIO OFF", style="#565f89")
        self.query_one("#status-bar", Static).update(t)

    def _render_vessel(self) -> None:
        s = self.snapshot
        t = Text()
        t.append("VESSEL\n", style="bold #7aa2f7")
        if not s.connected or s.scene != "FLIGHT":
            msg = "No active flight vessel" if s.connected else "Connect KSP for live telemetry"
            t.append(msg, style="#565f89")
            self.query_one("#vessel-card", Static).update(t)
            return

        t.append(f"{s.vessel_name}\n", style="bold #c0caf5")
        t.append(f"{s.body_name} · {s.biome} ({s.situation})\n\n", style="#a9b1d6")
        t.append(f"Alt   {format_alt(s.alt_m):>8s}  Ap {format_alt(s.ap_m):>8s}\n", style="#c0caf5")
        t.append(f"Radar {format_alt(s.radar_m):>8s}  Pe {format_alt(s.pe_m):>8s}\n", style="#c0caf5")
        t.append(f"Vspd  {s.vspd:+7.1f}  Hs {s.hspd:7.1f}\n", style="#a9b1d6")
        t.append(f"Stage {s.stage:<3d} Inc {s.inc_deg:5.1f}°  Crew {s.crew_count}\n", style="#a9b1d6")

        t.append("dV    ", style="#565f89")
        if s.stage_dv is None or s.total_dv is None:
            t.append(f"-- ({s.dv_err or 'KER n/a'})\n", style="#565f89")
        else:
            dv_style = "#9ece6a" if s.stage_dv >= 400 else ("#e0af68" if s.stage_dv >= 150 else "#f7768e")
            t.append(f"{s.stage_dv:,.0f} m/s", style=f"bold {dv_style}")
            t.append(f" (tot {s.total_dv:,.0f})\n", style="#565f89")

        if s.stored_exps > 0:
            t.append(f"Sci   {s.stored_exps} stored experiment(s)\n", style="#7dcfff")

        ec_pct = (s.ec / s.ec_max * 100.0) if s.ec_max > 0 else 0.0
        ec_bar, ec_col = _bar(ec_pct)
        t.append("EC   [", style="#565f89")
        t.append(ec_bar, style=ec_col)
        t.append(f"] {s.ec:.0f}/{s.ec_max:.0f}\n", style="#a9b1d6")

        sig_bar, sig_col = _bar(s.signal_pct)
        t.append("Sig  [", style="#565f89")
        t.append(sig_bar, style=sig_col)
        t.append(f"] {s.signal_pct:.0f}%", style="#a9b1d6")
        self.query_one("#vessel-card", Static).update(t)

    def _render_steps_strip(self) -> None:
        t = Text()
        flt = "DEBUG" if self.show_debug else "INFO"
        flw = "ON" if self.auto_follow else "OFF"
        snd = "ON" if self.sound else "OFF"
        if self.manual_override:
            t.append(f"⏸ MANUAL ({self.manual_resume_step or 'ready'})  ", style="bold #e0af68")
        elif self.steps_seen:
            recent = self.steps_seen[-5:]
            for i, step in enumerate(recent):
                is_last = i == len(recent) - 1
                if is_last and self._is_running():
                    t.append(f"● {step}  ", style="bold #7dcfff")
                else:
                    t.append(f"✓ {step}  ", style="#9ece6a")
        else:
            t.append("Idle  ", style="#565f89")
        t.append(f"│ {flt}  Follow:{flw}  Sound:{snd}", style="#565f89")
        self.query_one("#step-strip", Static).update(t)

    def _append_entry(self, entry: LogEntry) -> None:
        self.log_buffer.append(entry)
        sm = STEP_RE.match(entry.msg)
        if sm:
            step = sm.group(1)
            if not self.steps_seen or self.steps_seen[-1] != step:
                self.steps_seen.append(step)
            self._render_steps_strip()
            self._refresh_step_list()
        if entry.level == "DEBUG" and not self.show_debug:
            return
        self.query_one("#log-view", RichLog).write(render_log_entry(entry))

    def _rebuild_log_view(self) -> None:
        view = self.query_one("#log-view", RichLog)
        view.clear()
        for entry in self.log_buffer:
            if entry.level == "DEBUG" and not self.show_debug:
                continue
            view.write(render_log_entry(entry))

    def _poll_latest_log(self) -> None:
        latest = LOGS_DIR / "latest.log"
        if not latest.exists():
            return
        try:
            resolved = latest.resolve()
        except OSError:
            return
        if resolved != self._tail_path:
            self._tail_path = resolved
            self._tail_offset = 0
            self.log_buffer.clear()
            self.steps_seen.clear()
            self.query_one("#log-view", RichLog).clear()
            self._render_steps_strip()
            self._refresh_step_list()
        try:
            with resolved.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(self._tail_offset)
                new_lines = f.readlines()
                self._tail_offset = f.tell()
            for raw in new_lines:
                self._append_entry(parse_log_line(raw))
        except OSError:
            pass

    def _run_mission(self, name: str, path: Path, from_step: str | None = None) -> None:
        if self._is_running():
            self._mc_log("WARN", "A mission is already running (use Take Control or Abort first).")
            return

        extra_args = ["--from", from_step] if from_step else []
        self.active_name = name
        self.active_path = path
        self.awaiting_handover = False
        self.manual_override = False
        self._manual_stop_requested = False
        self._refresh_missions(force=True)
        self._render_status()
        self._render_steps_strip()
        self._sync_controls()

        cmd = [PYTHON, "-u", str(path.relative_to(ROOT)), *extra_args]
        step_note = f" from '{from_step}'" if from_step else ""
        self._mc_log("INFO", f"Starting {name}{step_note}...")

        env = dict(os.environ)
        env["NO_COLOR"] = "1"
        self.active_proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )

        def _reader(proc: subprocess.Popen) -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                if "PLAYER ACTION REQUIRED" in line or "Press ENTER" in line:
                    self.call_from_thread(self._prompt_handover, line.strip())
            rc = proc.wait()
            self.call_from_thread(self._on_proc_exit, name, rc)

        threading.Thread(target=_reader, args=(self.active_proc,), daemon=True).start()

    def _prompt_handover(self, msg: str) -> None:
        self.awaiting_handover = True
        self._sync_controls()
        if self.sound:
            beep(1, tone="alert")
        self._mc_log("WARN", msg)

    def _on_proc_exit(self, name: str, rc: int) -> None:
        was_manual = self._manual_stop_requested
        self._manual_stop_requested = False
        self.active_proc = None
        self.active_name = None
        self.active_path = None
        self.awaiting_handover = False

        if was_manual:
            self.manual_override = True
            self._mc_log("WARN", f"Manual control active (paused at '{self.manual_resume_step or 'start'}'). Click Give Back to resume.")
        else:
            lvl = "INFO" if rc == 0 else "WARN"
            self._mc_log(lvl, f"{name} finished (exit {rc}).")
            if self.sound:
                beep(1, tone="done" if rc == 0 else "alert")

        self._refresh_missions(force=True)
        self._refresh_step_list(force=True)
        self._start_studio_discovery(force=False, log_result=False)
        self._render_status()
        self._render_steps_strip()
        self._sync_controls()

    def _stop_proc(self) -> None:
        proc = self.active_proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    # --- UI Events ---

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        item = event.item
        if isinstance(item, MissionItem):
            if self.selected_mission is None or self.selected_mission[0] != item.mission_key:
                self.selected_mission = (item.mission_key, item.mission_path)
                self.selected_step = None
                self._refresh_step_list(force=True)
                self._sync_controls()
        elif isinstance(item, StepItem):
            self.selected_step = item.step_name
            self._sync_controls()
        elif isinstance(item, StudioItem):
            self.selected_studio_item = item.entry

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if isinstance(item, MissionItem):
            self.selected_mission = (item.mission_key, item.mission_path)
            self.selected_step = None
            self._refresh_step_list(force=True)
            self._sync_controls()
            self.query_one("#step-list", ListView).focus()
        elif isinstance(item, StepItem):
            self.selected_step = item.step_name
            self._sync_controls()
            if not self._is_running():
                self.action_run_selected()
        elif isinstance(item, StudioItem):
            self.selected_studio_item = item.entry
            self._open_studio_url(item.entry.url(self.studio_port))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-run":
            self.action_run_selected()
        elif bid == "btn-continue":
            self.action_continue_handover()
        elif bid == "btn-manual":
            self.action_toggle_manual()
        elif bid == "btn-abort":
            self.action_abort_run()
        elif bid == "btn-studio-open":
            self.action_open_studio_home()
        elif bid == "btn-studio-refresh":
            self.action_refresh_studio()

    # --- Actions ---

    def action_run_selected(self) -> None:
        if self._is_running() or self.selected_mission is None:
            return
        key, path = self.selected_mission
        from_step = self.selected_step
        if from_step and self.mission_steps and from_step == self.mission_steps[0]:
            from_step = None
        self._run_mission(key, path, from_step=from_step)

    def action_continue_handover(self) -> None:
        if not (self._is_running() and self.awaiting_handover and self.active_proc and self.active_proc.stdin):
            return
        try:
            self.active_proc.stdin.write("\n")
            self.active_proc.stdin.flush()
        except OSError:
            return
        self.awaiting_handover = False
        self._sync_controls()
        self._mc_log("INFO", "Operator confirmed handover — continuing mission.")

    def action_toggle_manual(self) -> None:
        if self._is_running():
            # Take manual control: cleanly disarm via SIGINT and remember last step for 1-click resume.
            last_step = self.steps_seen[-1].lower() if self.steps_seen else None
            matched_step = next((s for s in self.mission_steps if s.lower() == last_step), last_step)
            if self.active_name and self.active_path:
                self.manual_resume_mission = (self.active_name, self.active_path)
            self.manual_resume_step = matched_step
            if matched_step:
                self.selected_step = matched_step
            self._manual_stop_requested = True
            self._mc_log("WARN", f"Taking manual control (disarming MechJeb at step '{matched_step or 'current'}')...")
            threading.Thread(target=self._stop_proc, daemon=True).start()
        elif self.manual_override and self.manual_resume_mission is not None:
            # Give control back at the currently selected step (defaults to interrupted step).
            key, path = self.manual_resume_mission
            resume_step = self.selected_step or self.manual_resume_step
            self.selected_mission = (key, path)
            self._run_mission(key, path, from_step=resume_step)

    def action_abort_run(self) -> None:
        self.manual_override = False
        self.manual_resume_mission = None
        self.manual_resume_step = None
        self._manual_stop_requested = False
        running = self._is_running()
        self._mc_log("ERROR", "ABORT & SAFE triggered — stopping mission and disarming vessel...")

        def _do_abort() -> None:
            if running:
                self._stop_proc()
            ok, msg = _disarm_vessel_krpc()
            self.call_from_thread(self._mc_log, "WARN" if ok else "ERROR", msg)
            self.call_from_thread(self._sync_controls)
            self.call_from_thread(self._render_status)
            self.call_from_thread(self._render_steps_strip)

        threading.Thread(target=_do_abort, daemon=True).start()

    def action_toggle_debug(self) -> None:
        self.show_debug = not self.show_debug
        self._render_steps_strip()
        self._rebuild_log_view()

    def action_toggle_follow(self) -> None:
        self.auto_follow = not self.auto_follow
        self.query_one("#log-view", RichLog).auto_scroll = self.auto_follow
        self._render_steps_strip()

    def action_toggle_sound(self) -> None:
        self.sound = not self.sound
        if self.sound:
            beep(1, tone="tick")
        self._render_steps_strip()

    def action_focus_studio(self) -> None:
        pane = self.query_one("#studio-pane", Vertical)
        if pane.has_class("hidden"):
            pane.remove_class("hidden")
        self.query_one("#studio-list", ListView).focus()

    def action_toggle_studio_pane(self) -> None:
        pane = self.query_one("#studio-pane", Vertical)
        pane.toggle_class("hidden")

    def action_open_studio_item(self) -> None:
        if self.selected_studio_item is not None:
            self._open_studio_url(self.selected_studio_item.url(self.studio_port))
        else:
            self.action_open_studio_home()

    def action_open_studio_home(self) -> None:
        self._open_studio_url(f"http://127.0.0.1:{self.studio_port}/")

    def action_refresh_studio(self) -> None:
        self._start_studio_discovery(force=True, log_result=True)
        if self.studio_enabled and self.studio_status not in ("live", "reused"):
            self._start_studio_health_reprobe()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OOPS Mission Control TUI with integrated Craft Studio.")
    parser.add_argument(
        "--no-studio",
        action="store_true",
        help="Do not auto-start the local OOPS Craft Studio server.",
    )
    parser.add_argument(
        "--studio-port",
        type=int,
        default=DEFAULT_STUDIO_PORT,
        help=f"Port for the OOPS Craft Studio HTTP server (default: {DEFAULT_STUDIO_PORT}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = MissionControlApp(
        studio_enabled=not args.no_studio,
        studio_port=args.studio_port,
    )

    def _handle_term(signum, _frame) -> None:
        app._shutdown_requested = True
        raise SystemExit(128 + signum)

    prev_term = signal.signal(signal.SIGTERM, _handle_term)
    prev_hup = signal.signal(signal.SIGHUP, _handle_term) if hasattr(signal, "SIGHUP") else None
    try:
        app.run()
    finally:
        app._shutdown_requested = True
        app._shutting_down.set()
        if app._telemetry is not None:
            app._telemetry.stop_event.set()
        app._stop_proc()
        app.shutdown_studio()
        signal.signal(signal.SIGTERM, prev_term)
        if prev_hup is not None and hasattr(signal, "SIGHUP"):
            signal.signal(signal.SIGHUP, prev_hup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
