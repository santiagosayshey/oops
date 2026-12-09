"""High-level Mission context manager: logging, kRPC lifecycle, CLI resume, and safe disarm."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .connection import FlightContext, connect
from .log import beep, countdown as _countdown, get_logger, setup_logging, teardown_logging
from . import warp


class MissionAbort(RuntimeError):
    """Raised when a mission intentionally aborts after disarming flight control."""


class Mission:
    """Context manager for player-readable OOPS mission scripts.

    Handles structured logging (INFO to console, DEBUG to logs/latest.log),
    kRPC connection, standard CLI flags (--from, --dry-run, --verbose, --host, --port),
    step-based resuming, and automatic MechJeb disarm on Ctrl+C or abort.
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
    ) -> None:
        self.name = name
        self.host = host
        self.port = port
        self.verbose = verbose
        self.warp = warp
        self.require_mechjeb = require_mechjeb
        self.start_from: str | None = None
        self.dry_run: bool = False
        self.extra_args: list[str] = []

        if parse_cli:
            self._parse_cli()

        self._conn = None
        self.ctx: FlightContext | None = None
        self.log = get_logger("mission")
        self.log_path: Path | None = None
        self._started = self.start_from is None
        self._dry_run_done = False
        self._steps_seen: list[str] = []

    def _parse_cli(self) -> None:
        parser = argparse.ArgumentParser(description=f"{self.name} — OOPS automated mission.")
        parser.add_argument(
            "--from",
            dest="start_from",
            default=None,
            metavar="STEP",
            help="Resume mission starting at a named step (e.g. --from land).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Pre-flight check & configure launch only.")
        parser.add_argument("--no-warp", action="store_true", help="Disable all automated rails/physics warp.")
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
        self.ctx.require_flight(require_mechjeb=self.require_mechjeb)
        self.log.info("Connected to %s -> %s", self.ctx.vessel.name, self.ctx.status_line())
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        exit_code: int | None = None
        try:
            if exc_type is KeyboardInterrupt:
                self.disarm_all()
                self.log.warning("Detached by operator (all MechJeb modules disarmed, throttle cut).")
                return True
            if exc_type is MissionAbort:
                self.disarm_all()
                self.log.error("Mission aborted: %s", exc)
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
                    self.log.info("Mission '%s' finished cleanly.", self.name)
            else:
                self.disarm_all()
                self.log.exception("Unhandled error in mission '%s': %s", self.name, exc)
        finally:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
            teardown_logging()

        if exit_code is not None:
            raise SystemExit(exit_code)
        return False

    def disarm_all(self) -> None:
        """Safely disable all MechJeb autopilots, stop rails warp, and cut throttle."""
        if self.ctx is None:
            return
        ctx = self.ctx
        for action in (
            lambda: setattr(ctx.mj.ascent_guidance, "enabled", False),
            lambda: ctx.mj.maneuver_planner.abort_node_execution(),
            lambda: ctx.mj.landing_guidance.abort_autoland(),
            lambda: setattr(ctx.mj.rendezvous_autopilot, "enabled", False),
            lambda: (
                setattr(ctx.mj.smart_ass, "autopilot_mode", ctx.mj.SmartASSAutopilotMode.off),
                ctx.mj.smart_ass.update(False),
            ),
            lambda: warp.stop(ctx),
            lambda: setattr(ctx.vessel.control, "throttle", 0.0),
        ):
            try:
                action()
            except Exception:
                pass

    def step(self, name: str) -> bool:
        """Return True if the named step should execute (supports --from STEP and --dry-run)."""
        self._steps_seen.append(name)
        if self._dry_run_done:
            return False
        if not self._started:
            assert self.start_from is not None
            if name.lower() == self.start_from.lower():
                self._started = True
                self.log.info("Resuming mission at step '%s'.", name)
            else:
                self.log.debug("Skipping step '%s' (resuming at '%s').", name, self.start_from)
                return False

        self.log.info("=== %s ===", name.upper())
        if self.dry_run:
            self._dry_run_done = True
        return True

    def craft(self, stages: list[str] | None = None):
        """Return a Craft controller bound to the active vessel."""
        from .craft import Craft

        assert self.ctx is not None, "Mission must be entered via 'with Mission(...) as mission:'"
        return Craft(self, stages=stages)

    def countdown(self, seconds: int = 5, label: str = "LAUNCH", sound: bool = True) -> None:
        """Run a countdown unless resuming mid-mission or doing a dry run."""
        if self.dry_run or self.start_from is not None:
            return
        _countdown(seconds=seconds, label=label, sound=sound)

    def wait_for_player(self, prompt: str) -> None:
        """Pause safely for a manual player action and resume on ENTER."""
        if self.ctx is not None:
            warp.stop(self.ctx)
        beep(1, tone="alert")
        self.log.info("PLAYER ACTION REQUIRED: %s", prompt)
        sys.stdout.flush()
        input("Press ENTER when ready to continue... ")
