# Prometheus 1 FT-1B — Post-Flight Debrief

## 1. Outcome & Cost
- **Result:** Uncrewed `1.0 km` clampless Launch Pad hop ran `7` flight iterations (`0` crew lost, `104`-LOC script) with `1` clean upright landing: **Run 3** (`23:48:39`, `pitch=90.0 deg`, `-1.48 m/s` vertical, `4.90 m/s` closing, `1.8 g`, `33/33` parts, `61.5 m` miss, `1,017 m/s` Δv / `342/750 MP` left).
- **Final Run 7 (`01:30:28`):** Landed `29/29` parts intact (`-1.48 m/s` vertical, `0.4–0.6 deg` vertical hold, `2.0 g`, zero descent loop stalls, `1,004 m/s` Δv / `664/750 MP` left) but tripped the `5.0 m/s` closing-speed gate at `5.12 m/s` (`87.4 m` miss).
- **Program Decision:** Operator elected to shelve custom propulsive booster landing testing here rather than sink further debugging time into KSP gimbal/RPC tuning.
- **Window & Craft:** `UT 301,017,113` -> `301,021,602` (`22:07–01:31`). `VAB/Prometheus 1 FT-1` lightened mid-campaign from `157.1 t` / `33` parts (`1,544 m/s` live SL Δv, `TWR 1.79`) to `156.2 t` / `29` parts (`1,556 m/s` live KER SL / `1,552 m/s` offline, `TWR 1.80`; `3->3` `Fuji`, `AF-50F` flaps).

## 2. Planned vs Actual Δv
| Phase | Planned | Actual (Runs 2–7) | Residual | Notes |
|---|---:|---:|---:|---|
| `CLIMB` + `BOOST` (3 eng) | `~190 m/s` | `190–191 m/s` | `1,353–1,366 m/s` | Clean vertical ascent to `~553 m` MECO (`+94 m/s`) |
| `COAST` (0 eng) | `0 m/s` | `0 m/s` | `1,357–1,371 m/s` | `993–1,002 m` foot apex; forward `AF-50F` flaps |
| `BRAKING` (3 eng) | `~220–240 m/s` | `~225–260 m/s` | `~1,105–1,132 m/s` | Ignition `688–698 m` (`-75 m/s`); legs out `313–319 m` |
| `TERMINAL` (3 eng) | `~90–120 m/s` | `~95–125 m/s` | `983–1,062 m/s` | Run 3 `1,017 m/s` left; Run 7 `1,004 m/s` left |
| **Total Hop (`1,544–1,556 m/s` pad)** | **`~500–550 m/s`** | **`482–573 m/s`** | **`983–1,062 m/s`** | Run 3 `527 m/s`, Run 7 `552 m/s` (Run 1 `270 m/s` crash) |

## 3. Anomalies & Workarounds
1. **Run 1 (`22:07:37`) — `2.36 s` pre-ignition RPC stall -> `-66 m/s` impact:** `~400` serial RPCs executed before the first throttle write under `adaptiveRateControl=True`, dropping from `523 m` (`-82.7 m/s`) to `314 m` (`-102.2 m/s`) before thrust built (`20.4 g` peak, `5.8 m` miss, tipped `-5.9 deg`). Fixed via 2-RPC same-tick ignition, kRPC stream bundle, cached handles, O(1) CoM tracking, `lead_time_s`, and `recorder.py` 1-RPC early-out.
2. **Runs 2–4 (`23:46:31`, `23:48:39`, `23:50:46`) — `16–28 deg` final-approach swing:** `0.50 s` `Fuji` gimbal lag (`gimbalResponseSpeed = 2`), aggressive default kRPC `AutoPilot`, `record_sample()` `160–660 ms` stalls (peaking `880 ms` in `BRAKING`), and low-altitude `25 deg` tilt cap drove lateral swings (`10.85 m/s` Run 2, `7.77 m/s` Run 4). **Run 3** still recovered to `0.7 deg` error and landed upright (`90.0 deg`, `61.5 m` miss, `33/33` parts).
3. **Runs 5–6 (`00:36:54`, `00:39:02`) — ramp tip-over & `5 m` stall:** Lag-tuned `AutoPilot` nailed Run 5 touchdown (`-1.50 m/s` vertical, `1.84 m/s` total, `1.7 g`, `29/29` parts), but `22.1 m` miss put legs on the Launch Pad side ramp and tipped (operator exited during settle). Run 6 hit a `660 ms` stall at `15 m` and a `340 ms` recorder stall at `5.0 m`, spiking error to `12.9 deg` (`6.96 m/s` closing, `47.8 m` miss, `29/29` parts).
4. **Run 7 (`01:30:28`) — `BRAKING` gimbal starvation:** Zero loop stalls across descent and rock-steady `0.4–0.6 deg` vertical `TERMINAL` hold (`-1.48 m/s` vertical), but `_GIMBAL_LIMIT_BRAKING = 0.35` starved steering torque from `152 -> 46 m`, growing a `14.0 deg` error and `8.0 m/s` sideways slide -> `5.12 m/s` closing (`87.4 m` miss, `29/29` parts intact).

## 4. Calibrated Constants & Follow-ups
- **Frozen test craft:** `VAB/Prometheus 1 FT-1` (`29` parts, `156.2 t` wet / `101.6 t` dry, launch clamps and lower `4× RQ-5-A` removed, `CoM-feet 19.2 m`, `664/750 MP` left in Run 7).
- **Verified timings & actuators:** `ALR_Deploy = 4.00 s` (`320 m` trigger deployed reliably at `313–319 m` foot height / `9.7–9.8 s` to go); `cryoengine-fuji-1` `gimbalResponseSpeed = 2` (`0.50 s` lag).
- **If resumed later:** Keep `Engine.gimbal_limit = 1.0` throughout `BRAKING` (never clamp to `0.35`; only reduce in `TERMINAL`), and target flat terrain off the elevated pad ramps (`KSC LZ-1`).

## 5. FSW, Mission & Pipeline Refinements
- **Reusable infrastructure landed:** Streamed/cached descent controller (`fsw/booster.py`, `fsw/pdg.py`), `320 m` default leg trigger (`fsw/craft.py`), 1-RPC early-out throttle (`fsw/recorder.py`), millisecond file timestamps (`fsw/log.py`) with parser updates (`mc/server/runner.py`, `tools/status.py`), and `tests/test_pdg_booster.py` (`42` booster tests; `232/232` full suite passing).
- **Pipeline note:** Stopping after `7` runs avoided sunk-cost tuning; the latency watchdog, recorder early-out, and `fsw/pdg.py` primitives remain directly reusable for airless and Duna propulsive landings.
