#!/usr/bin/env python3
"""OOPS Mission Control — lightweight terminal UI, launcher, countdowns & auto-logging."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import signal
import subprocess
import sys

from fsw import FlightContext, beep, connect, countdown

ROOT = Path(__file__).resolve().parent
PYTHON = str(ROOT / ".venv" / "bin" / "python")
LOGS_DIR = ROOT / "logs"

BOLD = "\033[1m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
DIM = "\033[2m"
RESET = "\033[0m"


def clear_screen() -> None:
    sys.stdout.write("\033[2J\033[H")
    sys.stdout.flush()


def fetch_telemetry() -> dict[str, str]:
    try:
        with connect(name="OOPS MC Header", handshake_timeout=1.5) as conn:
            ctx = FlightContext(conn)
            sc = ctx.sc
            info = {
                "connected": "YES",
                "scene": ctx.scene,
                "funds": f"{sc.funds:,.0f}",
                "science": f"{sc.science:.1f}",
                "contracts": str(len(sc.contract_manager.active_contracts)),
            }
            if ctx.scene == "flight":
                v = ctx.vessel
                info["vessel"] = f"{v.name} ({v.orbit.body.name} / {v.situation.name})"
                info["status"] = ctx.status_line(f"Stage {v.control.current_stage}")
            return info
    except Exception as exc:
        return {"connected": "NO", "error": str(exc)}


def prompt_val(label: str, default: str) -> str:
    raw = input(f"  {label} [{default}]: ").strip()
    return raw if raw else default


def run_logged(
    name: str,
    cmd: list[str],
    do_countdown: bool = False,
    sound: bool = True,
    self_logged: bool = False,
) -> None:
    print(f"\n{CYAN}>>> Running: {' '.join(cmd)}{RESET}")
    if do_countdown:
        countdown(5, label=name.upper(), sound=sound)

    if self_logged:
        print(f"{DIM}>>> Mission manages its own DEBUG log in logs/latest.log (Ctrl+C returns to Mission Control){RESET}")
        proc = subprocess.Popen(cmd, cwd=str(ROOT))
        try:
            rc = proc.wait()
            print(f"\n{GREEN if rc == 0 else YELLOW}>>> Finished (exit {rc}). Log saved to logs/latest.log{RESET}")
            if sound:
                beep(1, tone="done" if rc == 0 else "alert")
        except KeyboardInterrupt:
            print(f"\n{YELLOW}>>> Returning to Mission Control menu...{RESET}")
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        input(f"\n{DIM}Press ENTER to return to Mission Control...{RESET}")
        return

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS_DIR / f"{stamp}_{safe}.log"
    latest_path = LOGS_DIR / "latest.log"
    try:
        if latest_path.exists() or latest_path.is_symlink():
            latest_path.unlink()
        latest_path.symlink_to(log_path.name)
    except OSError:
        pass

    print(f"{DIM}>>> Logging to: {log_path} (Ctrl+C returns to Mission Control){RESET}")

    with open(log_path, "w", encoding="utf-8") as lf:
        lf.write(f"=== OOPS MISSION LOG: {name} ({datetime.now().isoformat(timespec='seconds')}) ===\n")
        lf.write(f"CMD: {' '.join(cmd)}\n\n")
        lf.flush()

        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                lf.write(line)
                lf.flush()
            rc = proc.wait()
            print(f"\n{GREEN if rc == 0 else YELLOW}>>> Finished (exit {rc}). Log saved to logs/latest.log{RESET}")
            if sound:
                beep(1, tone="done" if rc == 0 else "alert")
        except KeyboardInterrupt:
            print(f"\n{YELLOW}>>> Returning to Mission Control menu...{RESET}")
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    input(f"\n{DIM}Press ENTER to return to Mission Control...{RESET}")


def discover_missions() -> list[tuple[str, Path, str]]:
    """Auto-discover mission scripts in missions/*.py (newest modified first)."""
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
    found.sort(key=lambda item: item[0], reverse=True)
    return [(label, path, desc) for _, label, path, desc in found]


def render_menu(sound: bool, missions: list[tuple[str, Path, str]]) -> None:
    clear_screen()
    t = fetch_telemetry()
    print(f"{BOLD}{CYAN}╔══════════════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{BOLD}{CYAN}║              OOPS MISSION CONTROL  —  kRPC 0.8 + MechJeb             ║{RESET}")
    print(f"{BOLD}{CYAN}╚══════════════════════════════════════════════════════════════════════╝{RESET}")
    if t.get("connected") == "YES":
        print(
            f"  {GREEN}● KSP ONLINE{RESET} | Scene: {BOLD}{t['scene']}{RESET} | "
            f"Funds: {YELLOW}{t['funds']}{RESET} | Sci: {CYAN}{t['science']}{RESET} | "
            f"Active Contracts: {t['contracts']}"
        )
        if "vessel" in t:
            print(f"  Vessel : {BOLD}{t['vessel']}{RESET}")
            print(f"  Telem  : {t['status']}")
    else:
        print(f"  {RED}○ KSP OFFLINE{RESET} {DIM}(Load into a save to connect kRPC on 127.0.0.1:50000){RESET}")

    print(f"\n{BOLD}  MISSIONS (missions/*.py){RESET}")
    for idx, (label, path, desc) in enumerate(missions, start=1):
        short_desc = f" — {desc[:44]}" if desc else ""
        print(f"    {idx}. {label:<22} {DIM}({path.name}{short_desc}){RESET}")
    print(f"\n{BOLD}  UTILITIES (tools/){RESET}")
    print("    o. Launch to Orbit               (tools/launch_orbit.py)")
    print("    s. Auto-Science Monitor          (tools/auto_science.py)")
    print("    c. Live Career Status & Contracts (tools/status.py)")
    print("    i. Pre-Flight VAB Craft Check    (tools/inspect_craft.py)")
    print("    p. Part & Tech-Tree Checker      (tools/parts.py)")
    print(f"    b. Toggle Countdown Beeps        [{'ON' if sound else 'OFF'}]")
    print("    r. Refresh Telemetry             q. Quit")
    print()


def main() -> int:
    sound = True
    while True:
        missions = discover_missions()
        render_menu(sound, missions)
        try:
            choice = input(f"{BOLD}  Select> {RESET}").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting OOPS Mission Control.")
            return 0

        if choice == "q":
            return 0
        if choice in ("", "r"):
            continue
        if choice == "b":
            sound = not sound
            if sound:
                beep(1, tone="tick")
            continue

        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(missions):
                label, path, _ = missions[idx]
                extra = input(f"  Extra CLI args for {path.name} (blank = defaults, e.g. --from land): ").strip()
                cmd = [PYTHON, "-u", str(path.relative_to(ROOT))] + (extra.split() if extra else [])
                uses_mission = "Mission(" in path.read_text(encoding="utf-8")
                do_cd = (
                    not uses_mission
                    and "--dry-run" not in extra
                    and "--phase" not in extra
                    and "--from" not in extra
                )
                run_logged(path.stem, cmd, do_countdown=do_cd, sound=sound, self_logged=uses_mission)
            continue

        if choice == "o":
            alt = prompt_val("Target alt (km)", "100")
            inc = prompt_val("Inclination (deg)", "0")
            stop = prompt_val("Autostage stop stage", "2")
            run_logged(
                "launch_orbit",
                [PYTHON, "-u", "tools/launch_orbit.py", "--alt", alt, "--inc", inc, "--stop-stage", stop, "--yes"],
                do_countdown=True,
                sound=sound,
            )
        elif choice == "s":
            mode = prompt_val("Mode (auto/keep/transmit)", "auto")
            min_alt = prompt_val("Min alt (km)", "0")
            run_logged(
                "auto_science",
                [PYTHON, "-u", "tools/auto_science.py", "--mode", mode, "--min-alt", min_alt],
                do_countdown=False,
                sound=sound,
            )
        elif choice == "c":
            run_logged("status", [PYTHON, "-u", "tools/status.py", "--offered"], do_countdown=False, sound=False)
        elif choice == "i":
            craft = prompt_val("Craft name (blank = newest)", "")
            cmd = [PYTHON, "-u", "tools/inspect_craft.py"] + ([craft] if craft else [])
            run_logged("inspect_craft", cmd, do_countdown=False, sound=False)
        elif choice == "p":
            q = prompt_val("Args (e.g. '--next', '--size 1.875', 'engine --unlocked')", "--next")
            cmd = [PYTHON, "-u", "tools/parts.py"] + (q.split() if q else ["--next"])
            run_logged("parts", cmd, do_countdown=False, sound=False)


if __name__ == "__main__":
    raise SystemExit(main())
