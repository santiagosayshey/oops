"""Mission context manager: logging, kRPC lifecycle, CLI resume, step staging, and safe disarm."""

from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import select
import sys
try:
    import termios
except ImportError:  # pragma: no cover - non-POSIX fallback
    termios = None  # type: ignore[assignment]

from .connection import FlightContext, connect
from .log import countdown as _countdown, get_logger, play_jingle, setup_logging, teardown_logging
from .photo import convert_mission_screenshots, take_screenshot
from .recorder import FlightRecorder, clear_guidance_status, infer_phase, record_event, record_sample
from .specs import MissionContract
from . import warp


def _drain_stdin() -> None:
    """Discard any stale buffered stdin bytes before blocking on a handover prompt."""
    try:
        fd = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return
    try:
        if sys.stdin.isatty():
            if termios is not None:
                termios.tcflush(fd, termios.TCIFLUSH)
            return
        while select.select([fd], [], [], 0.0)[0]:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
    except (OSError, ValueError):
        pass


def _wait_for_enter() -> None:
    """Block until a fresh newline arrives (uses raw fd reads on pipes so BufferedReader never hoards stale bytes)."""
    prompt = "Press ENTER when ready to continue... "
    try:
        fd = sys.stdin.fileno()
        is_tty = sys.stdin.isatty()
    except (AttributeError, OSError, ValueError):
        input(prompt)
        return
    if is_tty:
        input(prompt)
        return
    sys.stdout.write(prompt)
    sys.stdout.flush()
    while True:
        ch = os.read(fd, 1)
        if not ch:
            raise EOFError("EOF when waiting for operator handover")
        if ch == b"\n":
            return


class MissionAbort(RuntimeError):
    """Raised when a mission intentionally aborts after disarming flight control."""


class _StepContext:
    """Boolean-and-context-manager step guard supporting deterministic end-of-step stage shedding."""

    def __init__(self, active: bool, craft=None, top_stage: str | int | None = None) -> None:
        self.active = active
        self.craft = craft
        self.top_stage = top_stage

    def __bool__(self) -> bool:
        return self.active

    def __enter__(self) -> bool:
        return self.active

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self.active and exc_type is None and self.craft is not None and self.top_stage is not None:
            self.craft.shed(self.top_stage)
        return False


class Mission:
    """Context manager for OOPS mission scripts.

    Handles logging (console INFO + logs/latest.log DEBUG), kRPC connection, CLI flags
    (--from, --dry-run, --no-warp, -v), step resuming, deterministic step shedding, and Ctrl+C disarm.
    """

    def __init__(
        self,
        name: str,
        *,
        host: str | None = None,
        port: int = 50000,
        verbose: bool = False,
        warp: bool = True,
        parse_cli: bool = True,
        require_mechjeb: bool = True,
        contract: MissionContract | None = None,
    ) -> None:
        self.name = name
        self.host = host
        self.port = port
        self.verbose = verbose
        self.warp = warp
        self.require_mechjeb = require_mechjeb
        self.contract = contract
        self.start_from: str | None = None
        self.dry_run: bool = False
        self.extra_args: list[str] = []

        if parse_cli:
            self._parse_cli()

        self._conn = None
        self.ctx: FlightContext | None = None
        self.recorder: FlightRecorder | None = None
        self.log = get_logger("mission")
        self.log_path: Path | None = None
        self._started = self.start_from is None
        self._dry_run_done = False
        self._steps_seen: list[str] = []
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.name).strip("_") or "mission"
        self._run_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_name}"
        self._raw_screenshots: list[Path] = []

    def _parse_cli(self) -> None:
        parser = argparse.ArgumentParser(description=f"{self.name} — OOPS automated mission.")
        parser.add_argument("--from", dest="start_from", default=None, metavar="STEP", help="Resume at STEP.")
        parser.add_argument("--dry-run", action="store_true", help="Pre-flight check & configure launch only.")
        parser.add_argument("--no-warp", action="store_true", help="Disable automated rails/physics warp.")
        parser.add_argument("-v", "--verbose", action="store_true", help="Print DEBUG telemetry to console.")
        parser.add_argument("--host", default=self.host, help="kRPC server IP (default: auto).")
        parser.add_argument("--port", type=int, default=self.port, help="kRPC server port (default: 50000).")
        args, remaining = parser.parse_known_args()
        self.start_from = args.start_from
        self.dry_run = args.dry_run
        self.warp = self.warp and (not args.no_warp)
        self.verbose = self.verbose or args.verbose
        self.host = args.host
        self.port = args.port
        self.extra_args = remaining

    def __enter__(self) -> Mission:
        self.log, self.log_path = setup_logging(self.name, verbose=self.verbose)
        self._conn = connect(name=self.name, host=self.host, port=self.port)
        self.ctx = FlightContext(self._conn, autowarp=self.warp)
        self.recorder = FlightRecorder(self.name, enabled=not self.dry_run)
        self.ctx.recorder = self.recorder
        self.ctx.require_flight(require_mechjeb=self.require_mechjeb)
        self.log.info("Connected to %s -> %s", self.ctx.vessel.name, self.ctx.status_line())
        if self.contract is not None:
            self.log.info("Contract: %s", self.contract.summary())
        self.log.debug("%s", self.ctx.diagnostic_line("CONNECT"))
        if not self.dry_run and self.recorder is not None:
            self.recorder.start(self.ctx, kind="mission")
            self.recorder.sample(self.ctx, infer_phase(self.ctx), kind="mission", force=True)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        exit_code: int | None = None
        try:
            if exc_type is KeyboardInterrupt:
                if self.ctx is not None:
                    record_event(self.ctx, infer_phase(self.ctx), "Operator Detach", category="system")
                self.disarm_all()
                self.log.abort("Detached by operator (all MechJeb modules disarmed, throttle cut).")
                return True
            if exc_type is MissionAbort:
                if self.ctx is not None:
                    self.log.debug("%s", self.ctx.diagnostic_line("ABORT"))
                    record_event(self.ctx, infer_phase(self.ctx), f"Abort: {exc}", category="system")
                self.disarm_all()
                play_jingle("abort_warn")
                self.log.abort("Mission aborted: %s", exc)
                exit_code = 1
            elif exc_type is None:
                if self.start_from is not None and not self._started:
                    self.log.error(
                        "Unknown step '%s' for --from. Available steps: %s",
                        self.start_from,
                        ", ".join(self._steps_seen) or "(none)",
                    )
                    exit_code = 1
                else:
                    if self.ctx is not None:
                        record_sample(self.ctx, infer_phase(self.ctx), force=True)
                    self.log.safe("Mission '%s' finished cleanly.", self.name)
            else:
                if self.ctx is not None:
                    self.log.debug("%s", self.ctx.diagnostic_line("EXCEPTION"))
                self.disarm_all()
                play_jingle("abort_warn")
                self.log.exception("Unhandled error in mission '%s': %s", self.name, exc)
        finally:
            clear_guidance_status()
            if self.recorder is not None:
                try:
                    self.recorder.close()
                except Exception:
                    pass
                self.recorder = None
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
            if self._raw_screenshots:
                convert_mission_screenshots(self._raw_screenshots, self._run_id)
            teardown_logging()

        if exit_code is not None:
            raise SystemExit(exit_code)
        return False

    def disarm_all(self) -> None:
        """Disable all MechJeb autopilots, stop warp, and cut throttle."""
        clear_guidance_status()
        if self.ctx is None:
            return
        ctx = self.ctx
        for action in (
            lambda: ctx.mj.ascent_guidance.abort_timed_launch(),
            lambda: setattr(ctx.mj.ascent_guidance, "enabled", False),
            lambda: ctx.mj.maneuver_planner.abort_node_execution(),
            lambda: ctx.mj.landing_guidance.abort_autoland(),
            lambda: ctx.mj.aircraft_approach.abort(),
            lambda: setattr(ctx.mj.aircraft_autopilot, "enabled", False),
            lambda: setattr(ctx.mj.rendezvous_autopilot, "enabled", False),
            lambda: setattr(ctx.mj.docking_autopilot, "enabled", False),
            lambda: (
                setattr(ctx.mj.smart_ass, "autopilot_mode", ctx.mj.SmartASSAutopilotMode.off),
                ctx.mj.smart_ass.update(False),
            ),
            lambda: setattr(ctx.vessel.auto_pilot, "engaged", False),
            lambda: warp.stop(ctx),
            lambda: setattr(ctx.vessel.control, "throttle", 0.0),
        ):
            try:
                action()
            except Exception:
                pass

    def step(self, name: str, *, craft=None, top_stage: str | int | None = None) -> _StepContext:
        """Gate a named mission step. Use as `if mission.step('x'):` or `with mission.step('x', craft=craft, top_stage='core') as run:`."""
        self._steps_seen.append(name)
        if self._dry_run_done:
            return _StepContext(False)
        if not self._started:
            assert self.start_from is not None
            if name.lower() == self.start_from.lower():
                self._started = True
                self.log.info("Resuming mission at step '%s'.", name)
            else:
                self.log.debug("Skipping step '%s' (resuming at '%s').", name, self.start_from)
                return _StepContext(False)

        self.log.info("=== %s ===", name.upper())
        if self.ctx is not None:
            self.log.debug("%s", self.ctx.diagnostic_line(f"STEP:{name}"))
            step_phase = infer_phase(self.ctx)
            record_sample(self.ctx, step_phase, force=True)
            record_event(self.ctx, step_phase, f"Step: {name}", category="step")
        if self.dry_run:
            self._dry_run_done = True
        return _StepContext(True, craft=craft, top_stage=top_stage)

    def craft(self, stages: list[str] | None = None):
        """Return a Craft controller bound to the active vessel."""
        from .craft import Craft

        assert self.ctx is not None, "Mission must be entered via 'with Mission(...) as mission:'"
        return Craft(self, stages=stages)

    def countdown(self, seconds: int = 10, label: str = "LAUNCH", sound: bool = True) -> None:
        """Run T-N launch countdown with audio cues (auto-skipped on --dry-run or --from resume)."""
        if self.dry_run or self.start_from is not None:
            return
        _countdown(seconds=seconds, label=label, sound=sound)

    def screenshot(self, label: str, *, hide_ui: bool = True, scale: int = 1) -> Path | None:
        """Capture a HUD-free photo op during flight; converted to lossless WebP on mission exit."""
        if self.dry_run or self.ctx is None:
            return None
        path = take_screenshot(
            self.ctx,
            self._run_id,
            len(self._raw_screenshots) + 1,
            label,
            hide_ui=hide_ui,
            scale=scale,
        )
        if path is not None:
            self._raw_screenshots.append(path)
        return path

    def wait_for_player(self, prompt: str, *, next_script: str | None = None) -> None:
        """Stop warp, play handover jingle, and block until operator presses ENTER."""
        if self.ctx is not None:
            warp.stop(self.ctx)
        _drain_stdin()
        play_jingle("handover")
        cleaned = next_script.strip() if isinstance(next_script, str) else ""
        if cleaned:
            self.log.prompt("NEXT SCRIPT: %s", cleaned)
        self.log.prompt("PLAYER ACTION REQUIRED: %s", prompt)
        sys.stdout.flush()
        _wait_for_enter()
