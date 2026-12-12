#!/usr/bin/env python3
"""Generate self-contained interactive OOPS Mission Control Audio & Flight Event Showcase HTML."""

from __future__ import annotations

import base64
import io
import json
import math
from pathlib import Path
import struct
import wave

SR = 44100


def _synth_voice(
    dur_s: float,
    freq: float | tuple[float, float],
    gain: float = 0.3,
    harmonics: tuple[tuple[float, float], ...] = ((1.0, 1.0),),
    attack_s: float = 0.008,
    decay_tau: float | None = None,
    release_s: float = 0.025,
    start_s: float = 0.0,
) -> tuple[int, list[float]]:
    n = max(1, int(SR * dur_s))
    offset = int(SR * start_s)
    f0, f1 = freq if isinstance(freq, tuple) else (freq, freq)
    samples = [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / SR
        frac = i / max(1, n - 1)
        f_cur = f0 * ((f1 / f0) ** frac) if (f0 > 0 and f1 > 0 and f0 != f1) else f0
        phase += 2.0 * math.pi * f_cur / SR

        env = 1.0
        if attack_s > 0 and t < attack_s:
            env *= t / attack_s
        if decay_tau is not None and decay_tau > 0:
            env *= math.exp(-max(0.0, t - attack_s) / decay_tau)
        rem = dur_s - t
        if release_s > 0 and rem < release_s:
            env *= max(0.0, rem / release_s)

        val = 0.0
        for mult, amp in harmonics:
            val += amp * math.sin(phase * mult)
        norm = sum(a for _, a in harmonics) or 1.0
        samples[i] = gain * env * (val / norm)
    return offset, samples


def _mix_to_wav(voices: list[tuple[int, list[float]]], tail_pad_s: float = 0.04) -> tuple[bytes, list[float]]:
    total = max((off + len(s) for off, s in voices), default=1) + int(SR * tail_pad_s)
    buf = [0.0] * total
    for off, s in voices:
        for i, v in enumerate(s):
            buf[off + i] += v
    peak = max((abs(x) for x in buf), default=1.0)
    scale = min(1.0, 0.88 / peak) if peak > 0.88 else 1.0

    frames = bytearray()
    for x in buf:
        val = int(max(-32767, min(32767, 32767 * x * scale)))
        frames.extend(struct.pack("<h", val))

    bins = 48
    step = max(1, len(buf) // bins)
    peaks = []
    for b in range(bins):
        seg = buf[b * step : (b + 1) * step]
        peaks.append(round(min(1.0, max((abs(v) * scale for v in seg), default=0.0) * 1.15), 3))

    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(frames)
    return bio.getvalue(), peaks


PURE = ((1.0, 1.0),)
BELL = ((1.0, 1.0), (2.0, 0.32), (3.0, 0.14), (4.0, 0.06))
WARM = ((1.0, 1.0), (2.0, 0.45), (3.0, 0.18))
BRASS = ((1.0, 1.0), (2.0, 0.65), (3.0, 0.35), (4.0, 0.18))
CHIRP = ((1.0, 1.0), (2.0, 0.22), (5.0, 0.08))
MARIMBA = ((1.0, 1.0), (4.0, 0.25))


def _v(start_s, dur_s, freq, gain=0.35, harmonics=PURE, attack_s=0.006, decay_tau=None, release_s=0.02):
    return _synth_voice(dur_s, freq, gain, harmonics, attack_s, decay_tau, release_s, start_s)


EVENTS = [
    {
        "id": "countdown_tick",
        "name": "Countdown Tick (T-10..T-4)",
        "when": "Each second from T-10 down to T-4 on pad countdown",
        "phase": "pad",
        "styles": {
            "A": {
                "label": "NASA 1 kHz Pip",
                "desc": "Clean 1000 Hz mission-clock pip",
                "voices": [_v(0.0, 0.075, 1000.0, 0.40, PURE, 0.004, 0.08, 0.015)],
            },
            "B": {
                "label": "Warm Marimba Pulse",
                "desc": "Soft hollow woody countdown pulse (A4)",
                "voices": [_v(0.0, 0.11, 440.0, 0.45, MARIMBA, 0.003, 0.045, 0.02)],
            },
            "C": {
                "label": "Crisp Telemetry Blip",
                "desc": "Short high-precision digital tick (1320 Hz)",
                "voices": [_v(0.0, 0.055, 1320.0, 0.36, CHIRP, 0.002, 0.03, 0.01)],
            },
        },
    },
    {
        "id": "ignition",
        "name": "Main Engine Start (T-3)",
        "when": "T-3 hold-down liquid engine ignition while clamps stay latched",
        "phase": "ignition",
        "styles": {
            "A": {
                "label": "Quindar Start + Low Lock",
                "desc": "Double low-register ignition confirmation (660 Hz -> 880 Hz)",
                "voices": [
                    _v(0.0, 0.12, 660.0, 0.38, WARM, 0.005, 0.10, 0.015),
                    _v(0.14, 0.24, 880.0, 0.42, WARM, 0.005, 0.18, 0.03),
                ],
            },
            "B": {
                "label": "Engine Spool Swell",
                "desc": "Warm rising fifth power-up swell (A3 -> E4)",
                "voices": [
                    _v(0.0, 0.42, (220.0, 330.0), 0.36, BRASS, 0.04, None, 0.06),
                    _v(0.05, 0.37, (330.0, 440.0), 0.24, WARM, 0.04, None, 0.06),
                ],
            },
            "C": {
                "label": "Triple Arming Chirp",
                "desc": "Rapid 3-step telemetry arming ramp",
                "voices": [
                    _v(0.00, 0.06, 740.0, 0.32, CHIRP, 0.002, 0.04, 0.01),
                    _v(0.08, 0.06, 880.0, 0.34, CHIRP, 0.002, 0.04, 0.01),
                    _v(0.16, 0.14, 1108.7, 0.38, CHIRP, 0.002, 0.10, 0.02),
                ],
            },
        },
    },
    {
        "id": "liftoff",
        "name": "Liftoff (T-0)",
        "when": "Clamp release & liftoff from Kerbin / Mun / Minmus",
        "phase": "liftoff",
        "styles": {
            "A": {
                "label": "Quindar 2525 Hz + Go Tone",
                "desc": "Classic Apollo Quindar intro chirp + crisp 1320 Hz Go",
                "voices": [
                    _v(0.00, 0.18, 2525.0, 0.26, PURE, 0.004, None, 0.015),
                    _v(0.21, 0.32, 1320.0, 0.36, WARM, 0.008, 0.24, 0.04),
                ],
            },
            "B": {
                "label": "Ascending Fifth Chord",
                "desc": "Bold C5-G5-C6 launch chord swell",
                "voices": [
                    _v(0.00, 0.48, 523.25, 0.30, BRASS, 0.015, 0.32, 0.06),
                    _v(0.05, 0.45, 783.99, 0.28, BRASS, 0.015, 0.30, 0.06),
                    _v(0.11, 0.42, 1046.5, 0.26, BELL, 0.012, 0.28, 0.06),
                ],
            },
            "C": {
                "label": "Launch Fanfare Arpeggio",
                "desc": "Snappy 3-note ascending telemetry fanfare",
                "voices": [
                    _v(0.00, 0.09, 659.25, 0.32, CHIRP, 0.003, 0.07, 0.015),
                    _v(0.09, 0.09, 987.77, 0.34, CHIRP, 0.003, 0.07, 0.015),
                    _v(0.18, 0.26, 1318.5, 0.38, BELL, 0.004, 0.20, 0.04),
                ],
            },
        },
    },
    {
        "id": "staging_fairing",
        "name": "Stage Sep / Fairing Jettison",
        "when": "Booster separation or 55 km clamshell fairing pop",
        "phase": "fairing",
        "styles": {
            "A": {
                "label": "Quindar Confirm (2475 Hz)",
                "desc": "Single crisp Apollo Quindar outro confirmation beep",
                "voices": [_v(0.0, 0.16, 2475.0, 0.25, PURE, 0.004, None, 0.015)],
            },
            "B": {
                "label": "Clean Release Chime",
                "desc": "Light mechanical 2-note chime (E5 -> A5)",
                "voices": [
                    _v(0.00, 0.12, 659.25, 0.30, BELL, 0.003, 0.07, 0.02),
                    _v(0.09, 0.24, 880.00, 0.34, BELL, 0.003, 0.14, 0.04),
                ],
            },
            "C": {
                "label": "Staccato Double-Chirp",
                "desc": "Quick crisp separation telemetry double-tap",
                "voices": [
                    _v(0.00, 0.055, 1174.66, 0.34, CHIRP, 0.002, 0.035, 0.01),
                    _v(0.075, 0.09, 1567.98, 0.36, CHIRP, 0.002, 0.06, 0.015),
                ],
            },
        },
    },
    {
        "id": "orbit_burn",
        "name": "Orbit Achieved / Burn Complete",
        "when": "Circularization, orbital capture, or maneuver node completion",
        "phase": "orbit",
        "styles": {
            "A": {
                "label": "Telemetry Trill + Lock",
                "desc": "Short NASA-style dual-tone orbital lock confirm",
                "voices": [
                    _v(0.00, 0.08, 1200.0, 0.30, PURE, 0.004, 0.06, 0.01),
                    _v(0.09, 0.08, 1600.0, 0.30, PURE, 0.004, 0.06, 0.01),
                    _v(0.18, 0.24, 2000.0, 0.28, PURE, 0.004, 0.18, 0.03),
                ],
            },
            "B": {
                "label": "Ascending Major Triad",
                "desc": "Warm C5-E5-G5-C6 glass chime",
                "voices": [
                    _v(0.00, 0.22, 523.25, 0.28, BELL, 0.005, 0.14, 0.03),
                    _v(0.08, 0.22, 659.25, 0.28, BELL, 0.005, 0.14, 0.03),
                    _v(0.16, 0.24, 783.99, 0.30, BELL, 0.005, 0.16, 0.03),
                    _v(0.24, 0.42, 1046.5, 0.32, BELL, 0.005, 0.28, 0.06),
                ],
            },
            "C": {
                "label": "3-Note Sonar Ping",
                "desc": "Clean crisp 3-ping orbital confirmation",
                "voices": [
                    _v(0.00, 0.10, 880.0, 0.32, CHIRP, 0.003, 0.06, 0.015),
                    _v(0.11, 0.10, 1108.7, 0.32, CHIRP, 0.003, 0.06, 0.015),
                    _v(0.22, 0.24, 1318.5, 0.35, CHIRP, 0.003, 0.16, 0.03),
                ],
            },
        },
    },
    {
        "id": "soi_entry",
        "name": "SOI Entry",
        "when": "Crossing Sphere of Influence boundary (Mun, Minmus, Duna, Kerbin)",
        "phase": "soi",
        "styles": {
            "A": {
                "label": "Deep-Space Radar Sweep",
                "desc": "Smooth upward frequency glide (440 -> 880 Hz)",
                "voices": [_v(0.0, 0.45, (440.0, 880.0), 0.32, PURE, 0.02, 0.35, 0.06)],
            },
            "B": {
                "label": "Ethereal Open Fifth",
                "desc": "Ambient D4+A4 -> D5 celestial chime",
                "voices": [
                    _v(0.00, 0.65, 293.66, 0.24, BELL, 0.03, 0.42, 0.10),
                    _v(0.04, 0.61, 440.00, 0.24, BELL, 0.03, 0.40, 0.10),
                    _v(0.18, 0.55, 587.33, 0.28, BELL, 0.02, 0.36, 0.10),
                ],
            },
            "C": {
                "label": "2-Tone Beacon Shift",
                "desc": "Subtle low-to-high navigation handoff",
                "voices": [
                    _v(0.00, 0.14, 587.33, 0.30, WARM, 0.005, 0.10, 0.02),
                    _v(0.15, 0.28, 880.00, 0.32, WARM, 0.005, 0.20, 0.04),
                ],
            },
        },
    },
    {
        "id": "docking",
        "name": "Hard Dock Confirmed",
        "when": "Docking latches lock onto Hestia 1 or target craft",
        "phase": "dock",
        "styles": {
            "A": {
                "label": "Hard-Capture Lock Cadence",
                "desc": "Low mechanical thump + crisp confirmation pip",
                "voices": [
                    _v(0.00, 0.12, (180.0, 110.0), 0.45, WARM, 0.003, 0.06, 0.02),
                    _v(0.15, 0.18, 1046.5, 0.30, PURE, 0.004, 0.14, 0.02),
                ],
            },
            "B": {
                "label": "Resolving 4th->5th Lock",
                "desc": "Warm reassuring G4 -> C5+E5 harmonic resolution",
                "voices": [
                    _v(0.00, 0.16, 392.00, 0.32, WARM, 0.006, 0.12, 0.02),
                    _v(0.15, 0.42, 523.25, 0.30, BELL, 0.006, 0.28, 0.06),
                    _v(0.15, 0.42, 659.25, 0.24, BELL, 0.006, 0.28, 0.06),
                ],
            },
            "C": {
                "label": "Latch Double-Thump + Ping",
                "desc": "Dual soft-capture / hard-capture clicks + ping",
                "voices": [
                    _v(0.00, 0.07, 220.0, 0.38, MARIMBA, 0.002, 0.03, 0.01),
                    _v(0.09, 0.07, 260.0, 0.40, MARIMBA, 0.002, 0.03, 0.01),
                    _v(0.19, 0.22, 1318.5, 0.32, CHIRP, 0.003, 0.14, 0.03),
                ],
            },
        },
    },
    {
        "id": "touchdown",
        "name": "Touchdown / Splashdown",
        "when": "Safe landing on Mun/Minmus or Kerbin parachute splashdown",
        "phase": "touchdown",
        "styles": {
            "A": {
                "label": "NASA Mission-Complete Chime",
                "desc": "Classic 3-note clean landing confirmation",
                "voices": [
                    _v(0.00, 0.12, 880.0, 0.30, WARM, 0.004, 0.09, 0.02),
                    _v(0.13, 0.12, 1108.7, 0.32, WARM, 0.004, 0.09, 0.02),
                    _v(0.26, 0.38, 1318.5, 0.35, BELL, 0.005, 0.26, 0.05),
                ],
            },
            "B": {
                "label": "Triumphant 4-Note Cadence",
                "desc": "Warm full C5-E5-G5-C6 resolving chord",
                "voices": [
                    _v(0.00, 0.18, 523.25, 0.28, WARM, 0.005, 0.12, 0.02),
                    _v(0.11, 0.18, 659.25, 0.28, WARM, 0.005, 0.12, 0.02),
                    _v(0.22, 0.20, 783.99, 0.30, WARM, 0.005, 0.14, 0.02),
                    _v(0.34, 0.55, 1046.5, 0.32, BELL, 0.006, 0.38, 0.08),
                    _v(0.34, 0.55, 523.25, 0.22, WARM, 0.006, 0.38, 0.08),
                ],
            },
            "C": {
                "label": "Rising Telemetry Fanfare",
                "desc": "Crisp bright D5-F#5-A5-D6 touchdown trill",
                "voices": [
                    _v(0.00, 0.08, 587.33, 0.30, CHIRP, 0.003, 0.05, 0.01),
                    _v(0.08, 0.08, 739.99, 0.30, CHIRP, 0.003, 0.05, 0.01),
                    _v(0.16, 0.08, 880.00, 0.32, CHIRP, 0.003, 0.05, 0.01),
                    _v(0.24, 0.36, 1174.66, 0.36, BELL, 0.004, 0.26, 0.05),
                ],
            },
        },
    },
    {
        "id": "handover",
        "name": "Player Handover (Action Required)",
        "when": "wait_for_player checkpoint (EVA, docking port pick, stage switch)",
        "phase": "handover",
        "styles": {
            "A": {
                "label": "Quindar Intro + Outro",
                "desc": "Authentic Apollo 2525 Hz -> 2475 Hz CAPCOM call",
                "voices": [
                    _v(0.00, 0.16, 2525.0, 0.24, PURE, 0.004, None, 0.015),
                    _v(0.24, 0.16, 2475.0, 0.24, PURE, 0.004, None, 0.015),
                ],
            },
            "B": {
                "label": "Calm Cabin Bell",
                "desc": "Gentle two-tone cabin chime (A5 -> E5)",
                "voices": [
                    _v(0.00, 0.26, 880.0, 0.32, BELL, 0.005, 0.18, 0.04),
                    _v(0.22, 0.34, 659.25, 0.32, BELL, 0.005, 0.24, 0.05),
                ],
            },
            "C": {
                "label": "Soft Dual-Tone Pager",
                "desc": "Crisp attentive 2-pulse telemetry alert",
                "voices": [
                    _v(0.00, 0.09, 783.99, 0.32, CHIRP, 0.003, 0.07, 0.015),
                    _v(0.13, 0.14, 1046.5, 0.34, CHIRP, 0.003, 0.10, 0.02),
                ],
            },
        },
    },
    {
        "id": "abort_warn",
        "name": "Warning / Mission Abort",
        "when": "Safety abort, burnout mid-maneuver, or lost signal alert",
        "phase": "abort",
        "styles": {
            "A": {
                "label": "Master Caution Dual-Tone",
                "desc": "Aviation/spacecraft alternating 800/600 Hz master alarm",
                "voices": [
                    _v(0.00, 0.13, 800.0, 0.36, WARM, 0.004, None, 0.01),
                    _v(0.14, 0.13, 600.0, 0.36, WARM, 0.004, None, 0.01),
                    _v(0.28, 0.13, 800.0, 0.36, WARM, 0.004, None, 0.01),
                    _v(0.42, 0.16, 600.0, 0.36, WARM, 0.004, None, 0.02),
                ],
            },
            "B": {
                "label": "Descending Minor Third",
                "desc": "Urgent but non-jarring F5 -> D5 warning chime",
                "voices": [
                    _v(0.00, 0.16, 698.46, 0.34, BRASS, 0.005, 0.12, 0.02),
                    _v(0.18, 0.28, 587.33, 0.36, BRASS, 0.005, 0.22, 0.04),
                ],
            },
            "C": {
                "label": "Rapid Triple Klaxon",
                "desc": "Sharp 3-pulse telemetry caution beep",
                "voices": [
                    _v(0.00, 0.08, 660.0, 0.36, BRASS, 0.003, 0.06, 0.01),
                    _v(0.11, 0.08, 660.0, 0.36, BRASS, 0.003, 0.06, 0.01),
                    _v(0.22, 0.14, 523.25, 0.38, BRASS, 0.003, 0.10, 0.02),
                ],
            },
        },
    },
]


def build_html(out_path: Path) -> None:
    audio_map: dict[str, dict[str, dict]] = {}
    for ev in EVENTS:
        audio_map[ev["id"]] = {}
        for style_key, sdata in ev["styles"].items():
            wav_bytes, peaks = _mix_to_wav(sdata["voices"])
            b64 = base64.b64encode(wav_bytes).decode("ascii")
            audio_map[ev["id"]][style_key] = {
                "label": sdata["label"],
                "desc": sdata["desc"],
                "uri": f"data:audio/wav;base64,{b64}",
                "peaks": peaks,
            }

    events_meta = [
        {"id": e["id"], "name": e["name"], "when": e["when"], "phase": e["phase"]}
        for e in EVENTS
    ]

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OOPS Mission Control — Audio &amp; Flight Event Showcase</title>
<style>
  :root {{
    --bg: #161822;
    --panel: #1f2335;
    --panel-hi: #292e42;
    --border: #3b4261;
    --text: #c0caf5;
    --muted: #737aa2;
    --blue: #7aa2f7;
    --cyan: #7dcfff;
    --green: #9ece6a;
    --amber: #e0af68;
    --red: #f7768e;
    --purple: #bb9af7;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px 28px 48px;
    background: var(--bg);
    color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    line-height: 1.45;
  }}
  .wrap {{ max-width: 1220px; margin: 0 auto; }}
  header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
    margin-bottom: 18px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
  }}
  h1 {{ margin: 0; font-size: 22px; color: var(--blue); letter-spacing: 0.4px; }}
  .sub {{ margin: 2px 0 0; color: var(--muted); font-size: 13px; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  button {{
    cursor: pointer;
    border: 1px solid var(--border);
    background: var(--panel-hi);
    color: var(--text);
    padding: 7px 13px;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 600;
    transition: all 0.14s ease;
  }}
  button:hover {{ border-color: var(--blue); color: #fff; background: #323854; }}
  button.primary {{ background: #263d52; border-color: var(--cyan); color: var(--cyan); }}
  button.primary:hover {{ background: #2f4d68; }}
  button.active-style {{ background: #2b3556; border-color: var(--blue); color: var(--blue); }}
  button.go {{ background: #274030; border-color: var(--green); color: var(--green); }}
  button.go:hover {{ background: #31523d; }}

  .stage-card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px 12px;
    margin-bottom: 22px;
  }}
  .stage-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 8px;
  }}
  .now-playing {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 13px;
    color: var(--cyan);
    min-height: 20px;
  }}
  svg#mission-svg {{
    width: 100%;
    height: auto;
    display: block;
    border-radius: 8px;
    background: radial-gradient(ellipse at 50% 115%, #1d2b4f 0%, #141724 58%, #0f111a 100%);
    border: 1px solid #2b3048;
  }}
  .node-g {{ cursor: pointer; }}
  .node-g circle.hit {{ fill: #1f2335; stroke: #565f89; stroke-width: 2; transition: all 0.15s; }}
  .node-g:hover circle.hit {{ stroke: var(--cyan); fill: #2a3352; }}
  .node-g.playing circle.hit {{ stroke: var(--green); fill: #263f34; stroke-width: 3; }}
  .node-g text.lbl {{ fill: #c0caf5; font-size: 11px; font-weight: 600; text-anchor: middle; pointer-events: none; }}
  .node-g text.sublbl {{ fill: #737aa2; font-size: 9.5px; text-anchor: middle; pointer-events: none; }}

  @keyframes pulseRing {{
    0% {{ r: 14; opacity: 0.95; stroke-width: 3; }}
    100% {{ r: 44; opacity: 0; stroke-width: 0.5; }}
  }}
  @keyframes flickerPlume {{
    0%, 100% {{ transform: scaleY(1) scaleX(1); opacity: 0.95; }}
    50% {{ transform: scaleY(1.28) scaleX(0.88); opacity: 0.72; }}
  }}
  @keyframes fairingLeft {{
    0% {{ transform: translate(0, 0) rotate(0deg); opacity: 1; }}
    100% {{ transform: translate(-24px, 14px) rotate(-32deg); opacity: 0.15; }}
  }}
  @keyframes fairingRight {{
    0% {{ transform: translate(0, 0) rotate(0deg); opacity: 1; }}
    100% {{ transform: translate(24px, 14px) rotate(32deg); opacity: 0.15; }}
  }}
  @keyframes rocketRise {{
    0% {{ transform: translate(0, 0); }}
    100% {{ transform: translate(18px, -48px) rotate(12deg); }}
  }}
  @keyframes chuteFloat {{
    0% {{ transform: translate(0, -28px); opacity: 0.3; }}
    35% {{ opacity: 1; }}
    100% {{ transform: translate(0, 8px); opacity: 1; }}
  }}
  @keyframes dockSlide {{
    0% {{ transform: translate(-26px, 0); }}
    100% {{ transform: translate(0, 0); }}
  }}
  @keyframes warnFlash {{
    0%, 100% {{ opacity: 0.15; }}
    25%, 75% {{ opacity: 1; }}
  }}
  .anim-pulse {{ animation: pulseRing 0.95s ease-out forwards; }}
  .anim-plume {{ transform-box: fill-box; transform-origin: center top; animation: flickerPlume 0.14s ease-in-out infinite; }}
  .anim-fairing-l {{ transform-box: fill-box; transform-origin: center; animation: fairingLeft 1.1s ease-out forwards; }}
  .anim-fairing-r {{ transform-box: fill-box; transform-origin: center; animation: fairingRight 1.1s ease-out forwards; }}
  .anim-rise {{ transform-box: fill-box; transform-origin: center; animation: rocketRise 1.2s ease-in forwards; }}
  .anim-chute {{ transform-box: fill-box; transform-origin: center; animation: chuteFloat 1.3s ease-out forwards; }}
  .anim-dock {{ transform-box: fill-box; transform-origin: center; animation: dockSlide 1.0s ease-out forwards; }}
  .anim-warn {{ animation: warnFlash 0.65s ease-in-out 2; }}

  .grid {{ display: grid; gap: 12px; }}
  .ev-row {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 12px 14px;
    display: grid;
    grid-template-columns: 230px repeat(3, 1fr);
    gap: 10px;
    align-items: center;
  }}
  @media (max-width: 960px) {{
    .ev-row {{ grid-template-columns: 1fr; }}
  }}
  .ev-title {{ font-weight: 700; color: var(--text); font-size: 14px; }}
  .ev-when {{ font-size: 12px; color: var(--muted); margin-top: 3px; }}
  .style-card {{
    background: #1a1d2c;
    border: 1px solid #2f354e;
    border-radius: 7px;
    padding: 9px 10px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    transition: border-color 0.14s, background 0.14s;
  }}
  .style-card.selected {{
    border-color: var(--green);
    background: #1d2829;
  }}
  .style-card.playing-card {{
    border-color: var(--cyan);
    box-shadow: 0 0 0 1px var(--cyan);
  }}
  .sc-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
  }}
  .badge {{
    font-size: 10.5px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    background: #292e42;
    color: var(--blue);
  }}
  .badge.B {{ color: var(--purple); }}
  .badge.C {{ color: var(--cyan); }}
  .sc-label {{ font-size: 12.5px; font-weight: 600; color: var(--text); flex: 1; }}
  .sc-desc {{ font-size: 11px; color: var(--muted); }}
  .sc-actions {{ display: flex; align-items: center; gap: 6px; margin-top: 2px; }}
  .btn-play {{ padding: 4px 10px; font-size: 12px; }}
  .btn-pick {{ padding: 4px 9px; font-size: 11.5px; background: transparent; }}
  .style-card.selected .btn-pick {{ background: #274030; border-color: var(--green); color: var(--green); }}
  .wave {{ width: 100%; height: 22px; display: block; }}

  .summary-box {{
    margin-top: 22px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 14px 16px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }}
  .summary-text {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12.5px;
    color: var(--green);
    word-break: break-word;
    flex: 1;
  }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>OOPS Mission Control — Audio &amp; Flight Event Showcase</h1>
      <p class="sub">Exact Python WAV synthesis (same engine as <code>fsw/log.py</code>). Click any flight node or play button to audition.</p>
    </div>
    <div class="toolbar">
      <button id="btn-all-A" onclick="selectAllStyle('A')">All A: NASA / Quindar</button>
      <button id="btn-all-B" onclick="selectAllStyle('B')">All B: Warm Sci-Fi</button>
      <button id="btn-all-C" onclick="selectAllStyle('C')">All C: Crisp Telemetry</button>
      <button class="primary" onclick="playCountdownSequence()">Demo T-5..T-0 Sequence</button>
      <button class="go" onclick="playFullFlightDemo()">Play Full Flight Demo</button>
    </div>
  </header>

  <section class="stage-card">
    <div class="stage-head">
      <div style="font-size:13px;font-weight:700;color:var(--blue)">INTERACTIVE MISSION FLIGHT PROFILE (click any node to trigger animation + selected sound)</div>
      <div class="now-playing" id="now-playing">Ready — click any event node or Play button.</div>
    </div>
    <svg id="mission-svg" viewBox="0 0 1120 330" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="atmoGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#7dcfff" stop-opacity="0.0" />
          <stop offset="65%" stop-color="#7aa2f7" stop-opacity="0.16" />
          <stop offset="100%" stop-color="#3d59a1" stop-opacity="0.45" />
        </linearGradient>
        <linearGradient id="plumeGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#fff3b0" />
          <stop offset="45%" stop-color="#ff9e64" />
          <stop offset="100%" stop-color="#f7768e" stop-opacity="0" />
        </linearGradient>
      </defs>

      <g fill="#a9b1d6" opacity="0.45">
        <circle cx="80" cy="40" r="1.1"/><circle cx="190" cy="28" r="1.4"/><circle cx="310" cy="52" r="1"/>
        <circle cx="445" cy="24" r="1.3"/><circle cx="585" cy="48" r="1.1"/><circle cx="710" cy="22" r="1.5"/>
        <circle cx="840" cy="36" r="1"/><circle cx="965" cy="26" r="1.4"/><circle cx="1060" cy="54" r="1.2"/>
        <circle cx="260" cy="110" r="0.9"/><circle cx="635" cy="118" r="1"/><circle cx="905" cy="105" r="0.9"/>
      </g>

      <path d="M 0 282 Q 560 220 1120 282 L 1120 330 L 0 330 Z" fill="url(#atmoGrad)" />
      <path d="M 0 296 Q 560 242 1120 296 L 1120 330 L 0 330 Z" fill="#1b263b" stroke="#415a77" stroke-width="1.5" />
      <text x="560" y="316" fill="#565f89" font-size="11" font-weight="700" text-anchor="middle" letter-spacing="2">KERBIN SURFACE &amp; ATMOSPHERE (70 km)</text>

      <path d="M 88 265 C 120 170, 210 92, 340 82 L 660 82 C 790 82, 875 110, 935 162 C 975 198, 995 232, 1005 268"
            fill="none" stroke="#3b4261" stroke-width="2.5" stroke-dasharray="6 5" />
      <ellipse cx="520" cy="82" rx="185" ry="26" fill="none" stroke="#7aa2f7" stroke-width="1.2" opacity="0.3" stroke-dasharray="3 4"/>
      <circle cx="655" cy="82" r="44" fill="none" stroke="#bb9af7" stroke-width="1.4" stroke-dasharray="4 4" opacity="0.55" />
      <circle cx="655" cy="82" r="10" fill="#565f89" opacity="0.45" />

      <g id="pad-scene" transform="translate(88, 268)">
        <rect x="-24" y="0" width="48" height="6" rx="2" fill="#565f89" />
        <line x1="-14" y1="0" x2="-10" y2="-16" stroke="#e0af68" stroke-width="2" />
        <line x1="14" y1="0" x2="10" y2="-16" stroke="#e0af68" stroke-width="2" />
        <g id="svg-rocket">
          <polygon id="svg-plume" points="-5,0 5,0 0,24" fill="url(#plumeGrad)" opacity="0" />
          <rect x="-4" y="-28" width="8" height="28" rx="2" fill="#c0caf5" />
          <polygon points="-4,-28 4,-28 0,-38" fill="#7dcfff" />
          <polygon points="-4,-5 -9,0 -4,0" fill="#f7768e" />
          <polygon points="4,-5 9,0 4,0" fill="#f7768e" />
        </g>
      </g>

      <g id="fairing-scene" transform="translate(268, 94)" opacity="0.75">
        <path id="svg-fair-l" d="M -2,-12 C -11,-10 -12,6 -10,12 L -2,12 Z" fill="#a9b1d6" stroke="#565f89" stroke-width="1"/>
        <path id="svg-fair-r" d="M 2,-12 C 11,-10 12,6 10,12 L 2,12 Z" fill="#a9b1d6" stroke="#565f89" stroke-width="1"/>
        <rect x="-2.5" y="-5" width="5" height="14" fill="#7dcfff" rx="1"/>
      </g>

      <g id="dock-scene" transform="translate(805, 88)">
        <rect x="6" y="-4" width="24" height="8" rx="2" fill="#7aa2f7" />
        <rect x="14" y="-18" width="6" height="36" rx="1" fill="#3d59a1" stroke="#7dcfff" stroke-width="0.8"/>
        <circle cx="6" cy="0" r="2.5" fill="#9ece6a" />
        <g id="svg-athena">
          <polygon points="-14,-4 -4,-4 0,-2 0,2 -4,4 -14,4" fill="#e0af68" />
          <rect x="-20" y="-3" width="6" height="6" fill="#c0caf5" />
        </g>
      </g>

      <g id="chute-scene" transform="translate(1005, 250)">
        <g id="svg-chute-rig">
          <path d="M -22,-30 Q -14,-44 -6,-30 Z" fill="#f7768e" opacity="0.85"/>
          <path d="M -8,-33 Q 0,-47 8,-33 Z" fill="#e0af68" opacity="0.9"/>
          <path d="M 6,-30 Q 14,-44 22,-30 Z" fill="#f7768e" opacity="0.85"/>
          <line x1="-14" y1="-30" x2="0" y2="-10" stroke="#a9b1d6" stroke-width="0.8"/>
          <line x1="0" y1="-33" x2="0" y2="-10" stroke="#a9b1d6" stroke-width="0.8"/>
          <line x1="14" y1="-30" x2="0" y2="-10" stroke="#a9b1d6" stroke-width="0.8"/>
          <polygon points="-7,-10 7,-10 10,0 -10,0" fill="#c0caf5"/>
          <rect x="-10" y="0" width="20" height="3" rx="1" fill="#565f89"/>
        </g>
      </g>

      <circle id="svg-pulse" cx="-100" cy="-100" r="14" fill="none" stroke="#9ece6a" stroke-width="2.5" opacity="0"/>
      <rect id="svg-warn-overlay" x="0" y="0" width="1120" height="330" fill="#f7768e" opacity="0" pointer-events="none"/>

      <g class="node-g" data-ev="countdown_tick" transform="translate(88, 224)" onclick="triggerNode('countdown_tick', 88, 224)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">T-10</text>
        <text y="-20" class="lbl">Countdown</text><text y="-9" class="sublbl">T-10..T-4</text>
      </g>
      <g class="node-g" data-ev="ignition" transform="translate(152, 180)" onclick="triggerNode('ignition', 152, 180)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">T-3</text>
        <text y="-20" class="lbl">Ignition</text><text y="-9" class="sublbl">Clamps Hold</text>
      </g>
      <g class="node-g" data-ev="liftoff" transform="translate(208, 134)" onclick="triggerNode('liftoff', 208, 134)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">T-0</text>
        <text y="-20" class="lbl">Liftoff</text><text y="-9" class="sublbl">Clamp Release</text>
      </g>
      <g class="node-g" data-ev="staging_fairing" transform="translate(335, 82)" onclick="triggerNode('staging_fairing', 335, 82)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">SEP</text>
        <text y="28" class="lbl">Stage / Fairing</text><text y="40" class="sublbl">55 km Pop</text>
      </g>
      <g class="node-g" data-ev="orbit_burn" transform="translate(495, 82)" onclick="triggerNode('orbit_burn', 495, 82)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">ORB</text>
        <text y="28" class="lbl">Orbit / Burn</text><text y="40" class="sublbl">Circularize</text>
      </g>
      <g class="node-g" data-ev="soi_entry" transform="translate(655, 82)" onclick="triggerNode('soi_entry', 655, 82)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">SOI</text>
        <text y="28" class="lbl">SOI Entry</text><text y="40" class="sublbl">Mun / Minmus</text>
      </g>
      <g class="node-g" data-ev="docking" transform="translate(805, 132)" onclick="triggerNode('docking', 805, 132)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">DCK</text>
        <text y="28" class="lbl">Hard Dock</text><text y="40" class="sublbl">Hestia 1</text>
      </g>
      <g class="node-g" data-ev="touchdown" transform="translate(1005, 198)" onclick="triggerNode('touchdown', 1005, 198)">
        <circle class="hit" r="14"/><text y="4" class="lbl" style="font-size:10px">TDN</text>
        <text y="-20" class="lbl">Touchdown</text><text y="-9" class="sublbl">Chutes / Land</text>
      </g>
      <g class="node-g" data-ev="handover" transform="translate(450, 218)" onclick="triggerNode('handover', 450, 218)">
        <circle class="hit" r="14" style="stroke:#e0af68"/><text y="4" class="lbl" style="font-size:10px;fill:#e0af68">HND</text>
        <text y="28" class="lbl" style="fill:#e0af68">Handover</text><text y="40" class="sublbl">wait_for_player</text>
      </g>
      <g class="node-g" data-ev="abort_warn" transform="translate(620, 218)" onclick="triggerNode('abort_warn', 620, 218)">
        <circle class="hit" r="14" style="stroke:#f7768e"/><text y="4" class="lbl" style="font-size:10px;fill:#f7768e">ABT</text>
        <text y="28" class="lbl" style="fill:#f7768e">Warn / Abort</text><text y="40" class="sublbl">Master Caution</text>
      </g>
    </svg>
  </section>

  <section class="grid" id="audition-grid"></section>

  <section class="summary-box">
    <div style="width:100%;font-size:12px;color:var(--muted);font-weight:700">YOUR SELECTED MIX (copy &amp; paste back into chat to wire into <code>fsw/log.py</code>)</div>
    <div class="summary-text" id="summary-text"></div>
    <button class="go" onclick="copySelection()">Copy Mix</button>
  </section>
</div>

<script>
const EVENTS = {json.dumps(events_meta)};
const AUDIO = {json.dumps(audio_map)};

const NODE_COORDS = {{
  countdown_tick: [88, 224],
  ignition: [152, 180],
  liftoff: [208, 134],
  staging_fairing: [335, 82],
  orbit_burn: [495, 82],
  soi_entry: [655, 82],
  docking: [805, 132],
  touchdown: [1005, 198],
  handover: [450, 218],
  abort_warn: [620, 218],
}};

const selected = {{}};
EVENTS.forEach(e => selected[e.id] = "A");

let currentAudio = null;

function playSound(evId, styleKey) {{
  const item = AUDIO[evId][styleKey];
  if (currentAudio) {{
    try {{ currentAudio.pause(); }} catch (e) {{}}
  }}
  const a = new Audio(item.uri);
  currentAudio = a;
  a.play();

  const evMeta = EVENTS.find(e => e.id === evId);
  document.getElementById("now-playing").textContent =
    `Playing [${{styleKey}}] ${{evMeta.name}} — ${{item.label}}`;

  document.querySelectorAll(".playing-card").forEach(el => el.classList.remove("playing-card"));
  const card = document.getElementById(`card-${{evId}}-${{styleKey}}`);
  if (card) card.classList.add("playing-card");

  document.querySelectorAll(".node-g.playing").forEach(el => el.classList.remove("playing"));
  const node = document.querySelector(`.node-g[data-ev="${{evId}}"]`);
  if (node) node.classList.add("playing");

  const [cx, cy] = NODE_COORDS[evId] || [560, 120];
  triggerSvgAnimation(evId, cx, cy);

  a.onended = () => {{
    if (card) card.classList.remove("playing-card");
    if (node) node.classList.remove("playing");
  }};
}}

function triggerSvgAnimation(evId, cx, cy) {{
  const pulse = document.getElementById("svg-pulse");
  pulse.setAttribute("cx", cx);
  pulse.setAttribute("cy", cy);
  const color = evId === "abort_warn" ? "#f7768e" : (evId === "handover" ? "#e0af68" : (evId === "soi_entry" ? "#bb9af7" : "#9ece6a"));
  pulse.setAttribute("stroke", color);
  pulse.classList.remove("anim-pulse");
  void pulse.offsetWidth;
  pulse.classList.add("anim-pulse");

  const plume = document.getElementById("svg-plume");
  const rocket = document.getElementById("svg-rocket");
  const fl = document.getElementById("svg-fair-l");
  const fr = document.getElementById("svg-fair-r");
  const athena = document.getElementById("svg-athena");
  const chute = document.getElementById("svg-chute-rig");
  const warn = document.getElementById("svg-warn-overlay");

  [rocket, fl, fr, athena, chute, warn].forEach(el => {{
    el.classList.remove("anim-rise", "anim-fairing-l", "anim-fairing-r", "anim-dock", "anim-chute", "anim-warn");
  }});
  plume.classList.remove("anim-plume");
  plume.setAttribute("opacity", "0");

  void rocket.offsetWidth;

  if (evId === "ignition") {{
    plume.setAttribute("opacity", "0.95");
    plume.classList.add("anim-plume");
    setTimeout(() => {{ plume.classList.remove("anim-plume"); plume.setAttribute("opacity", "0"); }}, 1400);
  }} else if (evId === "liftoff") {{
    plume.setAttribute("opacity", "0.95");
    plume.classList.add("anim-plume");
    rocket.classList.add("anim-rise");
    setTimeout(() => {{
      rocket.classList.remove("anim-rise");
      plume.classList.remove("anim-plume");
      plume.setAttribute("opacity", "0");
    }}, 1400);
  }} else if (evId === "staging_fairing") {{
    fl.classList.add("anim-fairing-l");
    fr.classList.add("anim-fairing-r");
    setTimeout(() => {{ fl.classList.remove("anim-fairing-l"); fr.classList.remove("anim-fairing-r"); }}, 1300);
  }} else if (evId === "docking") {{
    athena.classList.add("anim-dock");
    setTimeout(() => athena.classList.remove("anim-dock"), 1200);
  }} else if (evId === "touchdown") {{
    chute.classList.add("anim-chute");
    setTimeout(() => chute.classList.remove("anim-chute"), 1500);
  }} else if (evId === "abort_warn") {{
    warn.classList.add("anim-warn");
    setTimeout(() => warn.classList.remove("anim-warn"), 1400);
  }}
}}

function triggerNode(evId, cx, cy) {{
  playSound(evId, selected[evId]);
}}

function pickStyle(evId, styleKey) {{
  selected[evId] = styleKey;
  ["A", "B", "C"].forEach(k => {{
    const el = document.getElementById(`card-${{evId}}-${{k}}`);
    if (el) el.classList.toggle("selected", k === styleKey);
  }});
  updateSummary();
}}

function selectAllStyle(styleKey) {{
  EVENTS.forEach(e => pickStyle(e.id, styleKey));
  ["A", "B", "C"].forEach(k => {{
    document.getElementById(`btn-all-${{k}}`).classList.toggle("active-style", k === styleKey);
  }});
}}

function updateSummary() {{
  const parts = EVENTS.map(e => `${{e.id}}=${{selected[e.id]}}`);
  document.getElementById("summary-text").textContent = parts.join(", ");
}}

function copySelection() {{
  const txt = document.getElementById("summary-text").textContent;
  navigator.clipboard.writeText(txt).then(() => {{
    document.getElementById("now-playing").textContent = "Copied selection to clipboard.";
  }});
}}

function playCountdownSequence() {{
  const seq = [
    [0, "countdown_tick", "T-5"],
    [900, "countdown_tick", "T-4"],
    [1800, "ignition", "T-3 — MAIN ENGINE START (clamps holding)"],
    [2700, "countdown_tick", "T-2 — Thrust nominal"],
    [3600, "countdown_tick", "T-1 — Release armed"],
    [4500, "liftoff", "T-0 — LIFTOFF"],
  ];
  seq.forEach(([ms, evId, msg]) => {{
    setTimeout(() => {{
      playSound(evId, selected[evId]);
      document.getElementById("now-playing").textContent = `Sequence: ${{msg}} [${{selected[evId]}}]`;
    }}, ms);
  }});
}}

function playFullFlightDemo() {{
  const seq = [
    [0, "countdown_tick"],
    [850, "ignition"],
    [1900, "liftoff"],
    [3400, "staging_fairing"],
    [4700, "orbit_burn"],
    [6200, "soi_entry"],
    [7700, "docking"],
    [9200, "handover"],
    [10700, "touchdown"],
  ];
  seq.forEach(([ms, evId]) => {{
    setTimeout(() => playSound(evId, selected[evId]), ms);
  }});
}}

function makeWaveSvg(peaks, color) {{
  const bars = peaks.map((p, i) => {{
    const h = Math.max(2, p * 20);
    const y = (22 - h) / 2;
    return `<rect x="${{i * 4}}" y="${{y.toFixed(1)}}" width="2.4" height="${{h.toFixed(1)}}" rx="1" fill="${{color}}" opacity="0.78"/>`;
  }}).join("");
  return `<svg class="wave" viewBox="0 0 ${{peaks.length * 4}} 22" preserveAspectRatio="none">${{bars}}</svg>`;
}}

function renderGrid() {{
  const grid = document.getElementById("audition-grid");
  const styleColors = {{ A: "#7aa2f7", B: "#bb9af7", C: "#7dcfff" }};
  const styleNames = {{ A: "A · NASA", B: "B · Sci-Fi", C: "C · Telemetry" }};

  grid.innerHTML = EVENTS.map(ev => {{
    const cards = ["A", "B", "C"].map(k => {{
      const d = AUDIO[ev.id][k];
      return `
        <div class="style-card ${{selected[ev.id] === k ? 'selected' : ''}}" id="card-${{ev.id}}-${{k}}">
          <div class="sc-top">
            <span class="badge ${{k}}">${{styleNames[k]}}</span>
            <span class="sc-label">${{d.label}}</span>
          </div>
          <div class="sc-desc">${{d.desc}}</div>
          ${{makeWaveSvg(d.peaks, styleColors[k])}}
          <div class="sc-actions">
            <button class="btn-play" onclick="playSound('${{ev.id}}','${{k}}')">▶ Play</button>
            <button class="btn-pick" onclick="pickStyle('${{ev.id}}','${{k}}')">✓ Select</button>
          </div>
        </div>
      `;
    }}).join("");
    return `
      <div class="ev-row">
        <div>
          <div class="ev-title">${{ev.name}}</div>
          <div class="ev-when">${{ev.when}}</div>
        </div>
        ${{cards}}
      </div>
    `;
  }}).join("");
  selectAllStyle("A");
}}

renderGrid();
</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"Wrote {out_path} ({out_path.stat().st_size / 1024:.1f} KiB)")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    build_html(root / "assets" / "sounds" / "jingle_showcase.html")
