#!/usr/bin/env python3
"""OOPS Mission Control — Textual TUI with persistent kRPC push streams, live logs, and tools."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Input, Label, ListItem, ListView, RichLog, Static, TabbedContent, TabPane

from fsw import FlightContext, beep, connect
from fsw.connection import format_alt

ROOT = Path(__file__).resolve().parent
PYTHON = str(ROOT / ".venv" / "bin" / "python")
LOGS_DIR = ROOT / "logs"

LOG_LINE_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}\s+)?(\d{2}:\d{2}:\d{2})\s+(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\s+\[([^\]]+)\]\s*(.*)$"
)
STEP_RE = re.compile(r"^===\s+(.+?)\s+===$")


@dataclass(frozen=True)
class ContractInfo:
    title: str
    state: str
    funds_comp: float
    sci_comp: float


@dataclass(frozen=True)
class TelemetrySnapshot:
    connected: bool = False
    scene: str = "OFFLINE"
    warp_label: str = "1x"
    funds: float = 0.0
    science: float = 0.0
    reputation: float = 0.0
    active_contracts: int = 0
    contracts: tuple[ContractInfo, ...] = field(default_factory=tuple)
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


@dataclass(frozen=True)
class LogEntry:
    raw: str
    level: str  # DEBUG | INFO | WARN | ERROR | RAW
    ts: str = ""
    tag: str = ""
    msg: str = ""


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


def discover_missions() -> list[tuple[str, Path, str]]:
    missions_dir = ROOT / "missions"
    found: list[tuple[float, str, Path, str]] = []
    if missions_dir.is_dir():
        for path in missions_dir.glob("*.py"):
            if path.name.startswith("_"):
                continue
            label = path.stem.replace("_", " ").title()
            desc = ""
            try:
                for line in path.read_text(encoding="utf-8").splitlines()[:5]:
                    s = line.strip().strip('"').strip("'")
                    if s and not s.startswith("#!"):
                        desc = s
                        break
            except OSError:
                pass
            found.append((path.stat().st_mtime, label, path, desc))
    found.sort(key=lambda x: x[0], reverse=True)
    return [(label, path, desc) for _, label, path, desc in found]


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


class TelemetryWorker(threading.Thread):
    """Persistent kRPC connection using native push streams (rate=2 Hz) for live TUI telemetry."""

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

        # Persistent career/scene streams pushed by kRPC at 2 Hz.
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
        last_contracts_t = 0.0
        cached_contracts: tuple[ContractInfo, ...] = ()
        active_count = 0

        def _clear_flight_streams() -> None:
            nonlocal tracked_vessel_id
            for st in flight_streams.values():
                try:
                    st.remove()
                except Exception:
                    pass
            flight_streams.clear()
            tracked_vessel_id = None

        try:
            while not self.stop_event.is_set():
                scene_obj = s_scene()
                scene = scene_obj.name if scene_obj else "unknown"
                now = time.monotonic()

                if now - last_contracts_t >= 4.0:
                    try:
                        cm = sc.contract_manager
                        act = list(cm.active_contracts)
                        off = list(cm.offered_contracts)
                        active_count = len(act)
                        items: list[ContractInfo] = []
                        for c in act:
                            items.append(ContractInfo(c.title, "ACTIVE", c.funds_completion, c.science_completion))
                        for c in off[:12]:
                            items.append(ContractInfo(c.title, "OFFERED", c.funds_completion, c.science_completion))
                        cached_contracts = tuple(items)
                        last_contracts_t = now
                    except Exception:
                        pass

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
                    "active_contracts": active_count,
                    "contracts": cached_contracts,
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

                    ec, ec_max = ctx.ec()
                    sig = float(flight_streams["sig"]() or 0.0) * 100.0 if flight_streams["comms"]() else 0.0
                    stg_dv, tot_dv, dv_err = _read_dv(conn, v)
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
                    )
                else:
                    _clear_flight_streams()

                self.on_snapshot(TelemetrySnapshot(**snap_kw))
                self.stop_event.wait(0.75)
        finally:
            _clear_flight_streams()


class ActionItem(ListItem):
    def __init__(self, key: str, label: str, kind: str, path: Path | None = None) -> None:
        super().__init__(Label(label))
        self.action_key = key
        self.action_label = label
        self.kind = kind  # "mission" | "tool"
        self.path = path


class MissionControlApp(App):
    TITLE = "OOPS Mission Control"
    CSS = """
    * {
        scrollbar-color: #3b4261 #1a1b26;
        scrollbar-color-hover: #565f89 #1a1b26;
        scrollbar-color-active: #7aa2f7 #1a1b26;
        scrollbar-background: #1a1b26;
        scrollbar-size-vertical: 1;
        scrollbar-size-horizontal: 1;
    }
    Screen {
        background: #1a1b26;
        color: #c0caf5;
    }
    #status-bar {
        height: 2;
        padding: 0 2;
        content-align: left middle;
        background: #16161e;
        border-bottom: solid #292e42;
    }
    #body {
        height: 1fr;
    }
    #sidebar {
        width: 38;
        background: #16161e;
        border-right: solid #292e42;
        padding: 0 1;
    }
    #vessel-card {
        height: auto;
        padding: 1 1;
        border-bottom: solid #292e42;
    }
    #section-title {
        padding: 1 1 0 1;
        color: #7aa2f7;
        text-style: bold;
    }
    #action-list {
        height: 1fr;
        background: #16161e;
        border: none;
        padding: 0;
    }
    #action-list:focus {
        border: none;
    }
    #action-list > ListItem {
        padding: 0 1;
        background: #16161e;
        color: #a9b1d6;
    }
    #action-list > ListItem:hover {
        background: #1f2335;
        color: #c0caf5;
    }
    #action-list > ListItem.--highlight {
        background: #24283b;
        color: #7aa2f7;
        text-style: bold;
    }
    #cmd-input {
        dock: bottom;
        margin-top: 1;
        background: #1f2335;
        color: #c0caf5;
        border: solid #292e42;
    }
    #cmd-input:focus {
        border: solid #7aa2f7;
    }
    #main-pane {
        width: 1fr;
        background: #1a1b26;
    }
    TabbedContent {
        background: #1a1b26;
    }
    TabbedContent > ContentSwitcher {
        background: #1a1b26;
    }
    Tabs {
        background: #16161e;
        border-bottom: solid #292e42;
    }
    Tab {
        background: #16161e;
        color: #565f89;
        padding: 0 2;
    }
    Tab:hover {
        color: #a9b1d6;
        background: #1f2335;
    }
    Tab.-active {
        color: #c0caf5;
        background: #1a1b26;
        text-style: bold;
    }
    Underline > .underline--bar {
        color: #7aa2f7;
        background: #292e42;
    }
    TabPane {
        padding: 0;
        background: #1a1b26;
    }
    #step-strip {
        height: 1;
        padding: 0 2;
        background: #1f2335;
        color: #a9b1d6;
    }
    #log-view, #contracts-view, #craft-view {
        height: 1fr;
        background: #1a1b26;
        padding: 0 2;
    }
    Footer {
        background: #16161e;
        color: #565f89;
        border-top: solid #292e42;
    }
    Footer > .footer--key {
        background: #16161e;
        color: #7aa2f7;
        text-style: bold;
    }
    Footer > .footer--description {
        background: #16161e;
        color: #a9b1d6;
    }
    Footer > .footer--highlight {
        background: #24283b;
        color: #c0caf5;
    }
    Footer > .footer--highlight-key {
        background: #24283b;
        color: #bb9af7;
        text-style: bold;
    }
    """

    BINDINGS = [
        Binding("1", "tab('tab-logs')", "Logs"),
        Binding("2", "tab('tab-contracts')", "Contracts"),
        Binding("3", "tab('tab-craft')", "Craft"),
        Binding("d", "toggle_debug", "Debug"),
        Binding("f", "toggle_follow", "Follow"),
        Binding("b", "toggle_sound", "Sound"),
        Binding("r", "refresh_all", "Refresh"),
        Binding("x", "abort_run", "Abort"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.snapshot = TelemetrySnapshot()
        self.show_debug = False
        self.auto_follow = True
        self.sound = True
        self.log_buffer: deque[LogEntry] = deque(maxlen=2000)
        self.steps_seen: list[str] = []
        self.active_proc: subprocess.Popen | None = None
        self.active_name: str | None = None
        self.awaiting_handover = False
        self._tail_path: Path | None = None
        self._tail_offset = 0
        self._telemetry: TelemetryWorker | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="status-bar")
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Static(id="vessel-card")
                yield Static("MISSIONS & TOOLS", id="section-title")
                yield ListView(id="action-list")
                yield Input(placeholder="Args (e.g. --from hop_2) or Enter for handover", id="cmd-input")
            with Vertical(id="main-pane"):
                with TabbedContent(initial="tab-logs", id="tabs"):
                    with TabPane("1: Logs", id="tab-logs"):
                        yield Static(id="step-strip")
                        yield RichLog(id="log-view", auto_scroll=True, wrap=True, highlight=False)
                    with TabPane("2: Contracts", id="tab-contracts"):
                        yield RichLog(id="contracts-view", auto_scroll=False, wrap=True, highlight=False)
                    with TabPane("3: Craft Check", id="tab-craft"):
                        yield RichLog(id="craft-view", auto_scroll=False, wrap=True, highlight=False)
        yield Footer()

    def on_mount(self) -> None:
        self.theme = "tokyo-night"
        self._populate_actions()
        self._render_status()
        self._render_vessel()
        self._render_steps()
        self._refresh_craft_check()
        self._telemetry = TelemetryWorker(lambda snap: self.call_from_thread(self._on_snapshot, snap))
        self._telemetry.start()
        self.set_interval(0.35, self._poll_latest_log)

    def on_unmount(self) -> None:
        if self._telemetry:
            self._telemetry.stop_event.set()
        self._stop_proc()

    def _populate_actions(self) -> None:
        lv = self.query_one("#action-list", ListView)
        lv.clear()
        for label, path, _ in discover_missions():
            badge = " [RUN]" if self.active_name == path.stem else ""
            lv.append(ActionItem(path.stem, f"▶ {label}{badge}", "mission", path))
        for key, label in (
            ("inspect_craft", "⚙ Inspect Craft (VAB)"),
            ("parts", "⚙ Parts (--next)"),
            ("auto_science", "⚙ Auto-Science Monitor"),
            ("launch_orbit", "⚙ Launch to Orbit"),
        ):
            badge = " [RUN]" if self.active_name == key else ""
            lv.append(ActionItem(key, f"{label}{badge}", "tool"))

    def _on_snapshot(self, snap: TelemetrySnapshot) -> None:
        self.snapshot = snap
        self._render_status()
        self._render_vessel()
        self._render_contracts()

    def _render_status(self) -> None:
        s = self.snapshot
        t = Text()
        if s.connected:
            t.append("● KSP ONLINE", style="bold #9ece6a")
            t.append(f"   {s.scene:<8s}", style="bold #c0caf5")
            warp_style = "#e0af68" if s.warp_label != "1x" else "#565f89"
            t.append(f"  Warp {s.warp_label:<7s}", style=warp_style)
            t.append(" │ ", style="#3b4261")
            t.append("Funds ", style="#565f89")
            t.append(f"{s.funds:,.0f}", style="#e0af68")
            t.append("   Sci ", style="#565f89")
            t.append(f"{s.science:.1f}", style="#7dcfff")
            t.append("   Rep ", style="#565f89")
            t.append(f"{s.reputation:.0f}", style="#bb9af7")
            t.append("   Contracts ", style="#565f89")
            t.append(f"{s.active_contracts}", style="#c0caf5")
        else:
            t.append("○ KSP OFFLINE", style="bold #f7768e")
            t.append("   Waiting for kRPC on 127.0.0.1:50000", style="#565f89")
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
        t.append(f"Alt   {format_alt(s.alt_m):>8s}   Ap {format_alt(s.ap_m):>8s}\n", style="#c0caf5")
        t.append(f"Radar {format_alt(s.radar_m):>8s}   Pe {format_alt(s.pe_m):>8s}\n", style="#c0caf5")
        t.append(f"Vspd  {s.vspd:+7.1f}   Hs {s.hspd:7.1f}\n", style="#a9b1d6")
        t.append(f"Stage {s.stage:<3d} Inc {s.inc_deg:5.1f}°\n", style="#a9b1d6")
        t.append("dV    ", style="#565f89")
        if s.stage_dv is None or s.total_dv is None:
            t.append(f"-- ({s.dv_err or 'KER n/a'})\n", style="#565f89")
        else:
            dv_style = "#9ece6a" if s.stage_dv >= 400 else ("#e0af68" if s.stage_dv >= 150 else "#f7768e")
            t.append(f"{s.stage_dv:,.0f} m/s", style=f"bold {dv_style}")
            t.append(f"  (tot {s.total_dv:,.0f})\n", style="#565f89")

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

    def _render_steps(self) -> None:
        t = Text()
        flt = "DEBUG" if self.show_debug else "INFO"
        flw = "ON" if self.auto_follow else "OFF"
        snd = "ON" if self.sound else "OFF"
        if self.steps_seen:
            for i, step in enumerate(self.steps_seen[-6:]):
                is_last = i == len(self.steps_seen[-6:]) - 1
                if is_last:
                    t.append(f"● {step}  ", style="bold #7dcfff")
                else:
                    t.append(f"✓ {step}  ", style="#9ece6a")
        else:
            t.append("Idle  ", style="#565f89")
        t.append(f"│ Filter:{flt}  Follow:{flw}  Sound:{snd}", style="#565f89")
        self.query_one("#step-strip", Static).update(t)

    def _render_contracts(self) -> None:
        view = self.query_one("#contracts-view", RichLog)
        view.clear()
        if not self.snapshot.connected:
            view.write(Text("KSP offline — no contract data.", style="#565f89"))
            return
        if not self.snapshot.contracts:
            view.write(Text("No active or offered contracts loaded yet.", style="#565f89"))
            return
        for section in ("ACTIVE", "OFFERED"):
            rows = [c for c in self.snapshot.contracts if c.state == section]
            if not rows:
                continue
            view.write(Text(f"── {section} ({len(rows)}) ──────────────────────────", style="bold #7aa2f7"))
            for c in rows:
                line = Text()
                line.append(f"  {c.title}", style="#c0caf5")
                rewards = []
                if c.funds_comp > 0:
                    rewards.append(f"{c.funds_comp:,.0f} funds")
                if c.sci_comp > 0:
                    rewards.append(f"{c.sci_comp:.0f} sci")
                if rewards:
                    line.append(f"  ({', '.join(rewards)})", style="#565f89")
                view.write(line)

    def _refresh_craft_check(self, craft_name: str = "") -> None:
        def _worker() -> None:
            cmd = [PYTHON, "tools/inspect_craft.py"] + ([craft_name] if craft_name else [])
            res = subprocess.run(cmd, cwd=str(ROOT), text=True, capture_output=True)
            out = (res.stdout or "") + (res.stderr or "")
            self.call_from_thread(self._set_craft_output, out.strip() or "(no output)")

        threading.Thread(target=_worker, daemon=True).start()

    def _set_craft_output(self, text: str) -> None:
        view = self.query_one("#craft-view", RichLog)
        view.clear()
        for line in text.splitlines():
            style = "#7aa2f7" if line.startswith("===") else ("#e0af68" if "WARN" in line else "#c0caf5")
            view.write(Text(line, style=style))

    def _append_entry(self, entry: LogEntry) -> None:
        self.log_buffer.append(entry)
        sm = STEP_RE.match(entry.msg)
        if sm:
            step = sm.group(1)
            if not self.steps_seen or self.steps_seen[-1] != step:
                self.steps_seen.append(step)
            self._render_steps()
        if entry.level == "DEBUG" and not self.show_debug:
            return
        view = self.query_one("#log-view", RichLog)
        view.write(render_log_entry(entry))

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
            self._render_steps()
        try:
            with resolved.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(self._tail_offset)
                new_lines = f.readlines()
                self._tail_offset = f.tell()
            for raw in new_lines:
                self._append_entry(parse_log_line(raw))
        except OSError:
            pass

    def _run_subprocess(self, name: str, cmd: list[str], self_logged: bool) -> None:
        if self.active_proc is not None and self.active_proc.poll() is None:
            self._append_entry(LogEntry(raw="", level="WARN", ts=time.strftime("%H:%M:%S"), tag="mc", msg="A process is already running (press x to abort)."))
            return

        self.active_name = name
        self.awaiting_handover = False
        self._populate_actions()
        self.query_one("#tabs", TabbedContent).active = "tab-logs"
        self._append_entry(LogEntry(raw="", level="INFO", ts=time.strftime("%H:%M:%S"), tag="mc", msg=f"Running: {' '.join(cmd)}"))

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
                if not self_logged:
                    self.call_from_thread(self._append_entry, parse_log_line(line))
            rc = proc.wait()
            self.call_from_thread(self._on_proc_exit, name, rc)

        threading.Thread(target=_reader, args=(self.active_proc,), daemon=True).start()

    def _prompt_handover(self, msg: str) -> None:
        self.awaiting_handover = True
        inp = self.query_one("#cmd-input", Input)
        inp.placeholder = "HANDOVER: press ENTER here to continue..."
        inp.focus()
        if self.sound:
            beep(1, tone="alert")
        self._append_entry(LogEntry(raw="", level="WARN", ts=time.strftime("%H:%M:%S"), tag="mc", msg=msg))

    def _on_proc_exit(self, name: str, rc: int) -> None:
        self.active_proc = None
        self.active_name = None
        self.awaiting_handover = False
        self.query_one("#cmd-input", Input).placeholder = "Args (e.g. --from hop_2) or Enter for handover"
        self._populate_actions()
        lvl = "INFO" if rc == 0 else "WARN"
        self._append_entry(LogEntry(raw="", level=lvl, ts=time.strftime("%H:%M:%S"), tag="mc", msg=f"{name} finished (exit {rc})."))
        if self.sound:
            beep(1, tone="done" if rc == 0 else "alert")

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

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if not isinstance(item, ActionItem):
            return
        extra = self.query_one("#cmd-input", Input).value.strip()
        extra_args = extra.split() if extra else []

        if item.kind == "mission" and item.path is not None:
            cmd = [PYTHON, "-u", str(item.path.relative_to(ROOT)), *extra_args]
            self._run_subprocess(item.action_key, cmd, self_logged=True)
        elif item.action_key == "inspect_craft":
            self.query_one("#tabs", TabbedContent).active = "tab-craft"
            self._refresh_craft_check(extra)
        elif item.action_key == "parts":
            cmd = [PYTHON, "-u", "tools/parts.py", *(extra_args or ["--next"])]
            self._run_subprocess("parts", cmd, self_logged=False)
        elif item.action_key == "auto_science":
            cmd = [PYTHON, "-u", "tools/auto_science.py", *extra_args]
            self._run_subprocess("auto_science", cmd, self_logged=True)
        elif item.action_key == "launch_orbit":
            cmd = [PYTHON, "-u", "tools/launch_orbit.py", "--yes", *extra_args]
            self._run_subprocess("launch_orbit", cmd, self_logged=True)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if self.awaiting_handover and self.active_proc and self.active_proc.stdin:
            try:
                self.active_proc.stdin.write("\n")
                self.active_proc.stdin.flush()
            except OSError:
                pass
            self.awaiting_handover = False
            event.input.value = ""
            event.input.placeholder = "Args (e.g. --from hop_2) or Enter for handover"
            self._append_entry(LogEntry(raw="", level="INFO", ts=time.strftime("%H:%M:%S"), tag="mc", msg="Operator confirmed handover."))

    def action_tab(self, tab_id: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab_id
        if tab_id == "tab-craft":
            self._refresh_craft_check()

    def action_toggle_debug(self) -> None:
        self.show_debug = not self.show_debug
        self._render_steps()
        self._rebuild_log_view()

    def action_toggle_follow(self) -> None:
        self.auto_follow = not self.auto_follow
        self.query_one("#log-view", RichLog).auto_scroll = self.auto_follow
        self._render_steps()

    def action_toggle_sound(self) -> None:
        self.sound = not self.sound
        if self.sound:
            beep(1, tone="tick")
        self._render_steps()

    def action_refresh_all(self) -> None:
        self._populate_actions()
        self._refresh_craft_check(self.query_one("#cmd-input", Input).value.strip())

    def action_abort_run(self) -> None:
        if self.active_proc is not None and self.active_proc.poll() is None:
            self._append_entry(LogEntry(raw="", level="WARN", ts=time.strftime("%H:%M:%S"), tag="mc", msg="Sending SIGINT to active process..."))
            self._stop_proc()


def main() -> int:
    MissionControlApp().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
