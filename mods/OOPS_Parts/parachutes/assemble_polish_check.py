#!/usr/bin/env python3
"""Assemble `mods/OOPS_Parts/parachutes/renders/p2_04_polish_check.png` via `/usr/bin/ffmpeg`."""

from __future__ import annotations

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.parachutes.assemble_phase2 import (
    FONT_BOLD_CANDIDATES,
    FONT_MONO_CANDIDATES,
    RENDERS_DIR,
    _compose_two_row_sheet,
    _find_font,
)

POLISH_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "out" / "p2_polish_frames"
OUT_SHEET = RENDERS_DIR / "p2_04_polish_check.png"


def main() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    fb = _find_font(FONT_BOLD_CANDIDATES)
    fm = _find_font(FONT_MONO_CANDIDATES)

    _compose_two_row_sheet(
        top_tiles=[
            (POLISH_DIR / "rm1_closed_ReStockWhite.png", "1. RM1 ReStock White (0 deg)", "Full End-Caps · Flush Doors"),
            (POLISH_DIR / "rm1_closed_DarkThermal.png", "2. RM1 Dark Thermal (0 deg)", "Full End-Caps · Flush Doors"),
            (POLISH_DIR / "rm1_closed_BareMetal.png", "3. RM1 Bare 7075 (0 deg)", "Full End-Caps · Flush Doors"),
            (POLISH_DIR / "mi12_closed_flush.png", "4. MI12 Closed Flush (0 deg)", "Hairline Seams · Sapphire LED"),
        ],
        bot_tiles=[
            (POLISH_DIR / "led_sapphire_red.png", "RED · UNSAFE", "Sapphire Dome + Spill"),
            (POLISH_DIR / "led_sapphire_orange.png", "ORANGE · ARMED", "Sapphire Dome + Spill"),
            (POLISH_DIR / "led_sapphire_blue.png", "BLUE · SEMI-DEPLOY", "Sapphire Dome + Spill"),
            (POLISH_DIR / "led_sapphire_green.png", "GREEN · DEPLOYED", "Sapphire Dome + Spill"),
        ],
        out_path=OUT_SHEET,
        banner_title="OOPS PRS Phase 2->3 Polish Verification — Full-Finish End-Caps, Finish-Matched Trim & Deep Sapphire LEDs",
        banner_sub="7/7 Kinematics PASS | Flush 0 deg Seams | Zero MI12 Backplate | Saturated Sapphire Dome + Point-Light Spill",
        total_w=1920,
        top_h=440,
        bot_h=350,
        font_bold=fb,
        font_mono=fm,
    )
    print(f"Assembled {OUT_SHEET}")


if __name__ == "__main__":
    main()
