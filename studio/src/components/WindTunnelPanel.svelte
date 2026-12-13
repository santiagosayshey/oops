<script lang="ts">
  import {
    AlertTriangle,
    Flame,
    Gauge,
    RotateCcw,
    Sliders,
    Wind,
  } from 'lucide-svelte';
  import type {
    AeroBodiesResponse,
    AeroModel,
    AeroResult,
    LiveStickInput,
    PlanetBody,
    StabilityGrade,
    WindTunnelState,
  } from '../lib/types';

  interface Props {
    aeroModel: AeroModel | undefined;
    bodies: AeroBodiesResponse | null;
    windTunnel: WindTunnelState;
    aeroResult: AeroResult | null;
    liveStick: LiveStickInput;
    onToggleWindTunnel: () => void;
    onUpdateState: (patch: Partial<WindTunnelState>) => void;
  }

  let {
    aeroModel,
    bodies,
    windTunnel,
    aeroResult,
    liveStick,
    onToggleWindTunnel,
    onUpdateState,
  }: Props = $props();

  const BODY_ORDER = ['kerbin', 'laythe', 'duna', 'eve', 'tekto'] as const;

  const orderedBodies = $derived.by((): PlanetBody[] => {
    if (!bodies) return [];
    const list: PlanetBody[] = [];
    for (const id of BODY_ORDER) {
      if (bodies.bodies[id]) list.push(bodies.bodies[id]);
    }
    return list;
  });

  const activeBody = $derived.by((): PlanetBody | null => {
    if (!bodies) return null;
    return bodies.bodies[windTunnel.bodyId] ?? bodies.bodies.kerbin ?? null;
  });

  const maxAltM = $derived(activeBody?.atmo_top_m ?? 70000);

  function selectBody(body: PlanetBody): void {
    const clampedAlt = Math.min(windTunnel.altitudeM, body.atmo_top_m);
    onUpdateState({ bodyId: body.id, altitudeM: clampedAlt });
  }

  function applySpeedPreset(kind: 'takeoff' | 'cruise' | 'fast'): void {
    const stall = aeroResult?.stallSpeedMs ?? 55;
    const top = aeroResult?.topSpeedMs ?? 0;
    if (kind === 'takeoff') {
      const v = Math.round(Math.max(40, Math.min(240, stall * 1.18)));
      onUpdateState({ speedMs: v });
    } else if (kind === 'cruise') {
      const v =
        top > 120
          ? Math.round(Math.max(stall * 1.6, Math.min(1200, top * 0.68)))
          : Math.round(Math.max(120, stall * 2.2));
      onUpdateState({ speedMs: Math.min(1200, v) });
    } else {
      const v =
        top > 140
          ? Math.round(Math.min(1200, top * 0.96))
          : 550;
      onUpdateState({ speedMs: Math.min(1200, Math.max(160, v)) });
    }
  }

  function applyAutoTrim(): void {
    if (aeroResult?.trimAoaDeg != null) {
      const clamped = Math.max(-10, Math.min(25, Math.round(aeroResult.trimAoaDeg * 2) / 2));
      onUpdateState({ aoaDeg: clamped });
    }
  }

  function centerTrims(): void {
    onUpdateState({ trimPitch: 0, trimRoll: 0, trimYaw: 0 });
  }

  function formatAlt(m: number): string {
    if (m >= 1000) return `${(m / 1000).toFixed(m >= 10000 ? 1 : 2)} km`;
    return `${Math.round(m)} m`;
  }

  function gradeClasses(grade: StabilityGrade): string {
    switch (grade) {
      case 'STABLE':
        return 'bg-success/15 border-success/45 text-success';
      case 'NIMBLE':
        return 'bg-info/15 border-info/45 text-info';
      case 'SLUGGISH':
        return 'bg-warning/15 border-warning/45 text-warning';
      case 'UNSTABLE':
        return 'bg-error/20 border-error/55 text-error';
      case 'N/A':
        return 'bg-base-300/70 border-base-content/20 text-base-content/55';
    }
  }

  // Envelope SVG geometry: split static curves from live operating dot so WASD stick slew
  // at 144 Hz never rebuilds the 20-point SVG polyline strings.
  const CHART_W = 280;
  const CHART_H = 96;
  const CHART_PAD_L = 28;
  const CHART_PAD_R = 8;
  const CHART_PAD_T = 8;
  const CHART_PAD_B = 18;
  const CHART_PLOT_W = CHART_W - CHART_PAD_L - CHART_PAD_R;
  const CHART_PLOT_H = CHART_H - CHART_PAD_T - CHART_PAD_B;

  const envelopePoints = $derived(aeroResult?.envelopePoints ?? null);
  const stallSpeedMs = $derived(aeroResult?.stallSpeedMs ?? null);

  const chartCurves = $derived.by(() => {
    const pts = envelopePoints;
    if (!pts || pts.length < 2) return null;

    const minV = pts[0].speedMs;
    const maxV = Math.max(minV + 10, pts[pts.length - 1].speedMs);
    let maxForce = 20;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i];
      if (p.thrustKn > maxForce) maxForce = p.thrustKn;
      if (p.dragKn > maxForce) maxForce = p.dragKn;
    }
    maxForce *= 1.12;

    const xOf = (v: number): number =>
      CHART_PAD_L + Math.max(0, Math.min(1, (v - minV) / (maxV - minV))) * CHART_PLOT_W;
    const yOf = (f: number): number =>
      CHART_PAD_T + (1 - Math.max(0, Math.min(1, f / maxForce))) * CHART_PLOT_H;

    const thrustPoints = pts
      .map((p) => `${xOf(p.speedMs).toFixed(1)},${yOf(p.thrustKn).toFixed(1)}`)
      .join(' ');
    const dragPoints = pts
      .map((p) => `${xOf(p.speedMs).toFixed(1)},${yOf(p.dragKn).toFixed(1)}`)
      .join(' ');

    const stallX =
      stallSpeedMs != null && stallSpeedMs >= minV && stallSpeedMs <= maxV
        ? xOf(stallSpeedMs)
        : null;

    return {
      minV,
      maxV,
      maxForce,
      thrustPoints,
      dragPoints,
      stallX,
    };
  });

  const chartDot = $derived.by(() => {
    if (!chartCurves) return null;
    const { minV, maxV, maxForce } = chartCurves;
    const curX =
      CHART_PAD_L +
      Math.max(0, Math.min(1, (windTunnel.speedMs - minV) / (maxV - minV))) * CHART_PLOT_W;
    const curThrustY =
      CHART_PAD_T +
      (1 - Math.max(0, Math.min(1, (aeroResult?.totalThrustKn ?? 0) / maxForce))) * CHART_PLOT_H;
    const curDragY =
      CHART_PAD_T +
      (1 - Math.max(0, Math.min(1, (aeroResult?.totalDragKn ?? 0) / maxForce))) * CHART_PLOT_H;
    return { curX, curThrustY, curDragY };
  });

  // Maneuverability stacked bar helper (normalized to max torque across axes or 100 deg/s²)
  const authRows = $derived.by(() => {
    if (!aeroResult) return [];
    const tb = aeroResult.torqueBreakdown;
    const rows = [
      { label: 'Pitch', accel: aeroResult.pitchAccelDegS2, t: tb.pitch },
      { label: 'Roll', accel: aeroResult.rollAccelDegS2, t: tb.roll },
      { label: 'Yaw', accel: aeroResult.yawAccelDegS2, t: tb.yaw },
    ];
    const maxAccel = Math.max(120, ...rows.map((r) => r.accel));
    return rows.map((r) => {
      const fillPct = Math.min(100, (r.accel / maxAccel) * 100);
      const tot = Math.max(1e-6, r.t.total);
      return {
        ...r,
        aeroPct: (r.t.aero / tot) * fillPct,
        gimbalPct: (r.t.gimbal / tot) * fillPct,
        rwPct: (r.t.rw / tot) * fillPct,
      };
    });
  });

  const isStalled = $derived(
    aeroResult != null &&
      aeroResult.stallSpeedMs != null &&
      windTunnel.speedMs < aeroResult.stallSpeedMs,
  );
</script>

{#if !aeroModel}
  <div class="p-4 rounded-lg bg-base-100/60 border border-base-content/10 text-center space-y-1.5">
    <p class="text-xs text-base-content/70">No aerodynamic model available for this vehicle.</p>
    <p class="text-[11px] text-base-content/45">
      Reload the craft or select a vehicle with parts loaded.
    </p>
  </div>
{:else if !bodies || !aeroResult}
  <div class="p-4 rounded-lg bg-base-100/60 border border-base-content/10 flex items-center justify-center gap-2 text-xs font-mono text-base-content/65">
    <span class="loading loading-spinner loading-xs text-info"></span>
    <span>Loading atmosphere tables...</span>
  </div>
{:else}
  <div class="space-y-3">
    <!-- Wind Tunnel Mode Action Header -->
    <div
      class="p-2.5 rounded-lg border flex items-center justify-between gap-2 transition-colors {windTunnel.enabled
        ? 'bg-info/12 border-info/45'
        : 'bg-base-100/80 border-base-content/10'}"
    >
      <div class="min-w-0">
        <div class="flex items-center gap-1.5 text-xs font-semibold">
          <Wind class="w-3.5 h-3.5 {windTunnel.enabled ? 'text-info' : 'text-base-content/60'}" />
          <span>{windTunnel.enabled ? 'Wind Tunnel Active' : '3D Wind Tunnel'}</span>
        </div>
        <div class="text-[10px] font-mono text-base-content/55 truncate">
          {windTunnel.enabled
            ? 'WASD Pitch/Yaw · QE Roll · Space AB'
            : 'Enable live airflow, hinges & WASD'}
        </div>
      </div>
      <button
        type="button"
        class="btn btn-xs shrink-0 gap-1 font-mono {windTunnel.enabled
          ? 'btn-info'
          : 'btn-primary btn-outline'}"
        onclick={onToggleWindTunnel}
      >
        <span>{windTunnel.enabled ? 'Exit' : 'Enter'}</span>
        <kbd class="kbd kbd-xs opacity-75">T</kbd>
      </button>
    </div>

    <!-- Atmosphere / Planet Selector -->
    <div class="p-2.5 rounded-lg bg-base-100/80 border border-base-content/10 space-y-2">
      <div class="flex items-center justify-between">
        <span class="text-[10px] font-mono uppercase tracking-wider text-base-content/55">
          Atmosphere Body
        </span>
        {#if activeBody}
          <span class="text-[10px] font-mono text-base-content/60">
            {(activeBody.gravity_ms2 / 9.80665).toFixed(2)}g · {activeBody.oxygen ? 'O₂' : 'No O₂'}
          </span>
        {/if}
      </div>
      <div class="grid grid-cols-5 gap-1">
        {#each orderedBodies as body (body.id)}
          {@const active = windTunnel.bodyId === body.id}
          <button
            type="button"
            class="px-1 py-1.5 rounded-md border text-center transition-colors cursor-pointer {active
              ? 'bg-base-300 border-info/70 text-base-content shadow-sm'
              : 'bg-base-200/60 border-base-content/8 text-base-content/65 hover:border-base-content/25'}"
            title={body.tagline}
            onclick={() => selectBody(body)}
          >
            <div class="flex items-center justify-center gap-1">
              <span
                class="w-1.5 h-1.5 rounded-full shrink-0"
                style="background: {body.color};"
              ></span>
              <span class="text-[10px] font-semibold truncate">{body.name}</span>
            </div>
            <div class="mt-0.5 text-[9px] font-mono leading-none opacity-75">
              {(body.gravity_ms2 / 9.80665).toFixed(2)}g
            </div>
            <div
              class="mt-0.5 text-[8px] font-mono leading-none {body.oxygen
                ? 'text-info'
                : 'text-warning/85'}"
            >
              {body.oxygen ? 'O₂' : 'No O₂'}
            </div>
          </button>
        {/each}
      </div>

      {#if aeroResult.oxygenFlameout}
        <div
          class="px-2.5 py-1.5 rounded-md bg-error/15 border border-error/45 text-[11px] font-mono text-error flex items-center gap-1.5"
        >
          <AlertTriangle class="w-3.5 h-3.5 shrink-0" />
          <span>NO O₂ — JETS INOP</span>
        </div>
      {/if}
    </div>

    <!-- Environment Controls -->
    <div class="p-2.5 rounded-lg bg-base-100/80 border border-base-content/10 space-y-2.5">
      <!-- Altitude -->
      <div class="space-y-1">
        <div class="flex items-center justify-between text-[11px] font-mono">
          <span class="text-base-content/70 font-sans">Altitude</span>
          <span class="text-base-content">
            {formatAlt(windTunnel.altitudeM)}
            <span class="text-base-content/50">
              · {aeroResult.atmo.pressureAtm.toFixed(2)} atm · {aeroResult.atmo.densityKgM3.toFixed(2)} kg/m³
            </span>
          </span>
        </div>
        <input
          type="range"
          min="0"
          max={maxAltM}
          step="250"
          value={windTunnel.altitudeM}
          aria-label="Altitude meters"
          class="range range-xs range-info w-full"
          oninput={(e) => onUpdateState({ altitudeM: Number(e.currentTarget.value) })}
        />
      </div>

      <!-- Airspeed -->
      <div class="space-y-1">
        <div class="flex items-center justify-between gap-1 text-[11px] font-mono">
          <span class="text-base-content/70 font-sans">Airspeed</span>
          <span class={isStalled ? 'text-error font-semibold' : 'text-base-content'}>
            {Math.round(windTunnel.speedMs)} m/s
            <span class="text-base-content/50 font-normal">
              · M{aeroResult.atmo.mach.toFixed(2)} · q={aeroResult.atmo.qKpa.toFixed(1)} kPa
            </span>
          </span>
        </div>
        <input
          type="range"
          min="10"
          max="1200"
          step="5"
          value={windTunnel.speedMs}
          aria-label="Airspeed meters per second"
          class="range range-xs range-primary w-full"
          oninput={(e) => onUpdateState({ speedMs: Number(e.currentTarget.value) })}
        />
        <div class="flex items-center gap-1 pt-0.5">
          <button
            type="button"
            class="btn btn-xs btn-ghost border border-base-content/12 flex-1 font-mono text-[10px]"
            onclick={() => applySpeedPreset('takeoff')}
          >
            Takeoff
          </button>
          <button
            type="button"
            class="btn btn-xs btn-ghost border border-base-content/12 flex-1 font-mono text-[10px]"
            onclick={() => applySpeedPreset('cruise')}
          >
            Cruise
          </button>
          <button
            type="button"
            class="btn btn-xs btn-ghost border border-base-content/12 flex-1 font-mono text-[10px]"
            onclick={() => applySpeedPreset('fast')}
          >
            Fast
          </button>
        </div>
      </div>

      <!-- Angle of Attack -->
      <div class="space-y-1">
        <div class="flex items-center justify-between gap-2 text-[11px] font-mono">
          <span class="text-base-content/70 font-sans">Angle of Attack</span>
          <div class="flex items-center gap-1.5">
            <span class={windTunnel.aoaDeg > 20 ? 'text-warning font-semibold' : 'text-base-content'}>
              {windTunnel.aoaDeg >= 0 ? '+' : ''}{windTunnel.aoaDeg.toFixed(1)}°
            </span>
            <button
              type="button"
              class="btn btn-xs h-5 min-h-0 px-1.5 font-mono text-[10px] btn-outline border-info/40 text-info"
              disabled={aeroResult.trimAoaDeg == null}
              title="Set AoA to level-flight Trim AoA"
              onclick={applyAutoTrim}
            >
              Auto-Trim
            </button>
          </div>
        </div>
        <input
          type="range"
          min="-10"
          max="25"
          step="0.5"
          value={windTunnel.aoaDeg}
          aria-label="Angle of attack degrees"
          class="range range-xs range-secondary w-full"
          oninput={(e) => onUpdateState({ aoaDeg: Number(e.currentTarget.value) })}
        />
      </div>

      <!-- Fuel Load -->
      <div class="space-y-1">
        <div class="flex items-center justify-between text-[11px] font-mono">
          <span class="text-base-content/70 font-sans">Fuel Load</span>
          <span>
            {Math.round(windTunnel.fuelFrac * 100)}%
            <span class="text-base-content/50">· {aeroResult.massT.toFixed(2)} t</span>
          </span>
        </div>
        <input
          type="range"
          min="0"
          max="100"
          step="5"
          value={Math.round(windTunnel.fuelFrac * 100)}
          aria-label="Fuel load percent"
          class="range range-xs range-warning w-full"
          oninput={(e) => onUpdateState({ fuelFrac: Number(e.currentTarget.value) / 100 })}
        />
      </div>

      <!-- Dry / Wet Afterburner Toggle -->
      {#if aeroResult.hasDualModeEngine}
        <div class="pt-1 border-t border-base-content/8 flex items-center justify-between gap-2">
          <div class="flex items-center gap-1.5 text-xs">
            <Flame
              class="w-3.5 h-3.5 {windTunnel.afterburnerWet
                ? 'text-warning'
                : 'text-base-content/45'}"
            />
            <span class="text-[11px]">Engine Mode</span>
            <kbd class="kbd kbd-xs font-mono opacity-60">Space</kbd>
          </div>
          <div class="join">
            <button
              type="button"
              class="btn btn-xs join-item font-mono text-[10px] {!windTunnel.afterburnerWet
                ? 'btn-primary'
                : 'btn-ghost text-base-content/60'}"
              onclick={() => onUpdateState({ afterburnerWet: false })}
            >
              Dry
            </button>
            <button
              type="button"
              class="btn btn-xs join-item font-mono text-[10px] {windTunnel.afterburnerWet
                ? 'btn-warning'
                : 'btn-ghost text-base-content/60'}"
              onclick={() => onUpdateState({ afterburnerWet: true })}
            >
              Wet AB
            </button>
          </div>
        </div>
      {/if}
    </div>

    <!-- Live Flight Metrics & Stability -->
    <div class="p-2.5 rounded-lg bg-base-100/80 border border-base-content/10 space-y-2.5">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider text-base-content/55">
          <Gauge class="w-3 h-3 text-info" />
          <span>Flight Mechanics</span>
        </div>
        <div class="flex items-center gap-1.5">
          {#if aeroResult.staticMarginM != null}
            <span class="text-[10px] font-mono text-base-content/65">
              SM {aeroResult.staticMarginM >= 0 ? '+' : ''}{aeroResult.staticMarginM.toFixed(2)}m
            </span>
          {/if}
          <span
            class="px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold {gradeClasses(aeroResult.stabilityGrade)}"
          >
            {aeroResult.stabilityGrade}
          </span>
        </div>
      </div>

      {#if aeroResult.wetDryFlipRisk}
        <div
          class="px-2 py-1.5 rounded-md bg-warning/12 border border-warning/40 text-[11px] text-warning flex items-start gap-1.5 leading-snug"
        >
          <AlertTriangle class="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>
            Wet→Dry stability flip: becomes <strong class="font-mono">{aeroResult.dryStabilityGrade}</strong> at 0% fuel.
          </span>
        </div>
      {/if}

      <!-- 3x2 Compact Telemetry Grid -->
      <div class="grid grid-cols-3 gap-1.5 font-mono">
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">Stall</span>
          <span class="text-xs font-semibold {isStalled ? 'text-error' : 'text-base-content'}">
            {aeroResult.stallSpeedMs != null ? `${aeroResult.stallSpeedMs.toFixed(0)} m/s` : '—'}
          </span>
        </div>
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">Trim AoA</span>
          <span class="text-xs font-semibold text-secondary">
            {aeroResult.trimAoaDeg != null ? `${aeroResult.trimAoaDeg.toFixed(1)}°` : 'Stall'}
          </span>
        </div>
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">L / D</span>
          <span class="text-xs font-semibold text-success">
            {aeroResult.ldRatio.toFixed(1)}
          </span>
        </div>
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">Max G</span>
          <span class="text-xs font-semibold text-info">
            {aeroResult.maxPullG.toFixed(1)} G
          </span>
        </div>
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">Top Spd</span>
          <span class="text-xs font-semibold text-primary">
            {aeroResult.topSpeedMs > 0
              ? `${Math.round(aeroResult.topSpeedMs)} (M${aeroResult.topMach.toFixed(1)})`
              : '—'}
          </span>
        </div>
        <div class="px-2 py-1 rounded bg-base-300/70">
          <span class="block text-[9px] font-sans uppercase text-base-content/50">T − D</span>
          <span
            class="text-xs font-semibold {aeroResult.excessThrustKn >= 0
              ? 'text-success'
              : 'text-error'}"
          >
            {aeroResult.excessThrustKn >= 0 ? '+' : ''}{aeroResult.excessThrustKn.toFixed(0)} kN
          </span>
        </div>
      </div>

      <!-- Pitch / Roll / Yaw Maneuverability Stacked Bars -->
      <div class="space-y-1.5 pt-1 border-t border-base-content/8">
        <div class="flex items-center justify-between text-[10px] font-mono">
          <span class="uppercase tracking-wider text-base-content/55">Control Authority</span>
          <span class="text-info">Roll ~{Math.round(aeroResult.estRollRateDegS)}°/s</span>
        </div>

        <div class="space-y-1.5">
          {#each authRows as row (row.label)}
            <div class="space-y-0.5">
              <div class="flex items-center justify-between text-[10px] font-mono">
                <span class="text-base-content/75">{row.label}</span>
                <span class="text-base-content/85">
                  {row.accel.toFixed(0)}°/s²
                  <span class="text-base-content/45">({row.t.total.toFixed(1)} kNm)</span>
                </span>
              </div>
              <div class="h-2 w-full rounded bg-base-300 overflow-hidden flex">
                {#if row.aeroPct > 0.2}
                  <div
                    class="h-full transition-all duration-100"
                    style="width: {row.aeroPct.toFixed(1)}%; background: #7dcfff;"
                    title="Aero: {row.t.aero.toFixed(1)} kNm"
                  ></div>
                {/if}
                {#if row.gimbalPct > 0.2}
                  <div
                    class="h-full transition-all duration-100"
                    style="width: {row.gimbalPct.toFixed(1)}%; background: #e0af68;"
                    title="Gimbal: {row.t.gimbal.toFixed(1)} kNm"
                  ></div>
                {/if}
                {#if row.rwPct > 0.2}
                  <div
                    class="h-full transition-all duration-100"
                    style="width: {row.rwPct.toFixed(1)}%; background: #bb9af7;"
                    title="Reaction Wheel: {row.t.rw.toFixed(1)} kNm"
                  ></div>
                {/if}
              </div>
            </div>
          {/each}
        </div>

        <div class="flex items-center gap-3 text-[9px] font-mono text-base-content/55 pt-0.5">
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-sm" style="background: #7dcfff;"></span>Aero
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-sm" style="background: #e0af68;"></span>Gimbal
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-sm" style="background: #bb9af7;"></span>RW
          </span>
        </div>
      </div>

      <!-- Inline SVG Thrust vs Drag Envelope Chart -->
      {#if chartCurves && chartDot}
        <div class="pt-1.5 border-t border-base-content/8 space-y-1">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="uppercase tracking-wider text-base-content/55">Thrust vs Drag</span>
            <div class="flex items-center gap-2 text-[9px]">
              <span class="text-[#7dcfff]">━ Thrust</span>
              <span class="text-[#f7768e]">━ Drag</span>
              {#if chartCurves.stallX != null}
                <span class="text-[#e0af68]">┆ Stall</span>
              {/if}
            </div>
          </div>

          <svg
            viewBox="0 0 {CHART_W} {CHART_H}"
            class="w-full h-24 rounded bg-base-300/75 border border-base-content/8"
            role="img"
            aria-label="Thrust versus drag speed envelope chart"
          >
            <!-- Grid baselines -->
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T + CHART_PLOT_H}
              x2={CHART_W - CHART_PAD_R}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#3b4261"
              stroke-width="1"
            />
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T}
              x2={CHART_PAD_L}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#3b4261"
              stroke-width="1"
            />
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T + CHART_PLOT_H * 0.5}
              x2={CHART_W - CHART_PAD_R}
              y2={CHART_PAD_T + CHART_PLOT_H * 0.5}
              stroke="#292e42"
              stroke-dasharray="2 3"
              stroke-width="1"
            />

            <!-- Stall speed vertical line -->
            {#if chartCurves.stallX != null}
              <line
                x1={chartCurves.stallX}
                y1={CHART_PAD_T}
                x2={chartCurves.stallX}
                y2={CHART_PAD_T + CHART_PLOT_H}
                stroke="#e0af68"
                stroke-width="1.2"
                stroke-dasharray="3 2"
                opacity="0.85"
              />
            {/if}

            <!-- Drag & Thrust polylines -->
            <polyline
              fill="none"
              stroke="#f7768e"
              stroke-width="1.6"
              stroke-linejoin="round"
              points={chartCurves.dragPoints}
            />
            <polyline
              fill="none"
              stroke="#7dcfff"
              stroke-width="1.8"
              stroke-linejoin="round"
              points={chartCurves.thrustPoints}
            />

            <!-- Current operating speed vertical hair + glowing dots -->
            <line
              x1={chartDot.curX}
              y1={CHART_PAD_T}
              x2={chartDot.curX}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#c0caf5"
              stroke-width="1"
              opacity="0.3"
            />
            <circle cx={chartDot.curX} cy={chartDot.curDragY} r="2.8" fill="#f7768e" />
            <circle
              cx={chartDot.curX}
              cy={chartDot.curThrustY}
              r="3.4"
              fill="#7dcfff"
              stroke="#1a1b26"
              stroke-width="1"
            />

            <!-- Axis labels -->
            <text
              x={CHART_PAD_L - 3}
              y={CHART_PAD_T + 6}
              text-anchor="end"
              fill="#787c99"
              font-size="8"
              font-family="monospace"
            >
              {Math.round(chartCurves.maxForce)}
            </text>
            <text
              x={CHART_PAD_L - 3}
              y={CHART_PAD_T + CHART_PLOT_H}
              text-anchor="end"
              fill="#787c99"
              font-size="8"
              font-family="monospace"
            >
              0
            </text>
            <text
              x={CHART_PAD_L}
              y={CHART_H - 4}
              text-anchor="start"
              fill="#787c99"
              font-size="8"
              font-family="monospace"
            >
              {chartCurves.minV}
            </text>
            <text
              x={CHART_W - CHART_PAD_R}
              y={CHART_H - 4}
              text-anchor="end"
              fill="#787c99"
              font-size="8"
              font-family="monospace"
            >
              {chartCurves.maxV} m/s
            </text>
          </svg>
        </div>
      {/if}
    </div>

    <!-- Stick Trim, Authority Scaling & Visual Toggles -->
    <div class="p-2.5 rounded-lg bg-base-100/80 border border-base-content/10 space-y-2.5">
      <div class="flex items-center justify-between">
        <div class="flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider text-base-content/55">
          <Sliders class="w-3 h-3 text-secondary" />
          <span>Stick &amp; Tuning</span>
        </div>
        <button
          type="button"
          class="btn btn-xs h-5 min-h-0 px-1.5 btn-ghost text-[10px] font-mono gap-1 text-base-content/70 hover:text-primary"
          onclick={centerTrims}
        >
          <RotateCcw class="w-2.5 h-2.5" />
          <span>Center</span>
        </button>
      </div>

      <!-- Pitch / Roll / Yaw Trim Sliders -->
      <div class="space-y-1.5">
        <div class="space-y-0.5">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-base-content/70">Pitch (W/S)</span>
            <span class="text-warning">{Math.round(liveStick.pitch * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimPitch * 100)}
            aria-label="Pitch trim"
            class="range range-xs range-warning w-full"
            oninput={(e) => onUpdateState({ trimPitch: Number(e.currentTarget.value) / 100 })}
          />
        </div>

        <div class="space-y-0.5">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-base-content/70">Roll (Q/E)</span>
            <span class="text-info">{Math.round(liveStick.roll * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimRoll * 100)}
            aria-label="Roll trim"
            class="range range-xs range-info w-full"
            oninput={(e) => onUpdateState({ trimRoll: Number(e.currentTarget.value) / 100 })}
          />
        </div>

        <div class="space-y-0.5">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-base-content/70">Yaw (A/D)</span>
            <span class="text-accent">{Math.round(liveStick.yaw * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimYaw * 100)}
            aria-label="Yaw trim"
            class="range range-xs range-accent w-full"
            oninput={(e) => onUpdateState({ trimYaw: Number(e.currentTarget.value) / 100 })}
          />
        </div>
      </div>

      <!-- Authority & Gimbal Limiter Scaling -->
      <div class="grid grid-cols-2 gap-2 pt-1 border-t border-base-content/8">
        <div class="space-y-0.5">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-base-content/65">Auth</span>
            <span>{windTunnel.authScalePct}%</span>
          </div>
          <input
            type="range"
            min="25"
            max="150"
            step="5"
            value={windTunnel.authScalePct}
            aria-label="Control authority percent"
            class="range range-xs range-primary w-full"
            oninput={(e) => onUpdateState({ authScalePct: Number(e.currentTarget.value) })}
          />
        </div>
        <div class="space-y-0.5">
          <div class="flex items-center justify-between text-[10px] font-mono">
            <span class="text-base-content/65">Gimbal</span>
            <span>{windTunnel.gimbalScalePct}%</span>
          </div>
          <input
            type="range"
            min="0"
            max="100"
            step="5"
            value={windTunnel.gimbalScalePct}
            aria-label="Engine gimbal percent"
            class="range range-xs range-warning w-full"
            oninput={(e) => onUpdateState({ gimbalScalePct: Number(e.currentTarget.value) })}
          />
        </div>
      </div>

      <!-- 3D Visual Layer Checkboxes -->
      <div class="pt-1.5 border-t border-base-content/8 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px]">
        <label class="label cursor-pointer gap-1.5 p-0">
          <input
            type="checkbox"
            class="checkbox checkbox-xs checkbox-info"
            checked={windTunnel.showStreamlines}
            onchange={(e) => onUpdateState({ showStreamlines: e.currentTarget.checked })}
          />
          <span class="text-base-content/80">Streamlines</span>
        </label>
        <label class="label cursor-pointer gap-1.5 p-0">
          <input
            type="checkbox"
            class="checkbox checkbox-xs checkbox-success"
            checked={windTunnel.showVectors}
            onchange={(e) => onUpdateState({ showVectors: e.currentTarget.checked })}
          />
          <span class="text-base-content/80">Forces</span>
        </label>
        <label class="label cursor-pointer gap-1.5 p-0">
          <input
            type="checkbox"
            class="checkbox checkbox-xs checkbox-secondary"
            checked={windTunnel.dynamicAttitude}
            onchange={(e) => onUpdateState({ dynamicAttitude: e.currentTarget.checked })}
          />
          <span class="text-base-content/80">Dynamic Attitude</span>
        </label>
      </div>
    </div>
  </div>
{/if}
