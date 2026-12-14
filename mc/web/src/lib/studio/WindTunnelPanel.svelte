<script lang="ts">
  import {
    AlertTriangle,
    Flame,
    Gauge,
    Loader2,
    RotateCcw,
    Sliders,
  } from 'lucide-svelte';
  import type {
    AeroBodiesResponse,
    AeroModel,
    AeroResult,
    LiveStickInput,
    PlanetBody,
    StabilityGrade,
    WindTunnelState,
  } from './types';

  interface Props {
    aeroModel: AeroModel | undefined;
    bodies: AeroBodiesResponse | null;
    windTunnel: WindTunnelState;
    aeroResult: AeroResult | null;
    liveStick: LiveStickInput;
    onUpdateState: (patch: Partial<WindTunnelState>) => void;
  }

  let {
    aeroModel,
    bodies,
    windTunnel,
    aeroResult,
    liveStick,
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
      const v = top > 140 ? Math.round(Math.min(1200, top * 0.96)) : 550;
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
        return 'bg-[color:var(--status-go-bg)] border-[color:var(--status-go-border)] text-green-300';
      case 'NIMBLE':
        return 'bg-secondary border-zinc-500 text-foreground';
      case 'SLUGGISH':
        return 'bg-[color:var(--status-warn-bg)] border-[color:var(--status-warn-border)] text-amber-200';
      case 'UNSTABLE':
        return 'bg-[color:var(--status-danger-bg)] border-[color:var(--status-danger-border)] text-red-300';
      case 'N/A':
        return 'bg-secondary border-border text-muted-foreground';
    }
  }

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
  <div class="p-4 rounded-md bg-background border border-border text-center space-y-1.5">
    <p class="text-xs text-muted-foreground">No aerodynamic model available for this vehicle.</p>
    <p class="text-[11px] text-zinc-500">
      Reload the craft or select a vehicle with parts loaded.
    </p>
  </div>
{:else if !bodies || !aeroResult}
  <div
    class="p-4 rounded-md bg-background border border-border flex items-center justify-center gap-2 text-xs tabular-mono text-muted-foreground"
  >
    <Loader2 class="w-3.5 h-3.5 animate-spin" />
    <span>Loading atmosphere tables...</span>
  </div>
{:else}
  <div class="space-y-4">
    <!-- Active Wind Tunnel Flight Keybinds -->
    <div
      class="px-3 py-2 rounded-md border border-border bg-background flex items-center justify-between gap-2 text-[11px] tabular-mono text-muted-foreground"
    >
      <span class="truncate">WASD Pitch/Yaw · QE Roll · Space AB</span>
      <span class="shrink-0 inline-flex items-center gap-1 text-zinc-500">
        <kbd class="px-1 py-0.5 rounded-sm text-[10px] border border-border bg-card text-muted-foreground">
          T
        </kbd>
        <span>exit</span>
      </span>
    </div>

    <!-- Atmosphere / Planet Selector -->
    <div class="p-3 rounded-md bg-background border border-border space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          Atmosphere Body
        </span>
        {#if activeBody}
          <span class="text-[11px] tabular-mono text-muted-foreground">
            {(activeBody.gravity_ms2 / 9.80665).toFixed(2)}g · {activeBody.oxygen ? 'O₂' : 'No O₂'}
          </span>
        {/if}
      </div>
      <div class="grid grid-cols-3 gap-1.5">
        {#each orderedBodies as body (body.id)}
          {@const active = windTunnel.bodyId === body.id}
          <button
            type="button"
            class="py-1.5 px-2 rounded-sm border text-left transition-colors cursor-pointer {active
              ? 'bg-primary text-primary-foreground border-primary'
              : 'bg-card border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            title={body.tagline}
            onclick={() => selectBody(body)}
          >
            <div class="flex items-center gap-1.5">
              <span
                class="w-1.5 h-1.5 rounded-full shrink-0"
                style="background: {body.color};"
              ></span>
              <span class="text-[11.5px] font-medium truncate">{body.name}</span>
            </div>
            <div class="mt-0.5 flex items-center justify-between gap-1 text-[10px] tabular-mono leading-none">
              <span class="opacity-80">{(body.gravity_ms2 / 9.80665).toFixed(2)}g</span>
              <span
                class={active
                  ? 'opacity-75'
                  : body.oxygen
                    ? 'text-muted-foreground'
                    : 'text-amber-300'}
              >
                {body.oxygen ? 'O₂' : 'No O₂'}
              </span>
            </div>
          </button>
        {/each}
      </div>

      {#if aeroResult.oxygenFlameout}
        <div
          class="px-2.5 py-1.5 rounded-sm bg-[color:var(--status-danger-bg)] border border-[color:var(--status-danger-border)] text-[11px] tabular-mono text-red-300 flex items-center gap-1.5"
        >
          <AlertTriangle class="w-3.5 h-3.5 shrink-0" />
          <span>NO O₂ — AIR-BREATHING JETS INOP</span>
        </div>
      {/if}
    </div>

    <!-- Environment Controls -->
    <div class="p-3 rounded-md bg-background border border-border space-y-3">
      <!-- Altitude -->
      <div class="space-y-1.5">
        <div class="flex items-center justify-between text-xs">
          <span class="text-muted-foreground">Altitude</span>
          <span class="tabular-mono text-foreground">
            {formatAlt(windTunnel.altitudeM)}
            <span class="text-muted-foreground text-[11px]">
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
          class="wt-slider w-full"
          oninput={(e) => onUpdateState({ altitudeM: Number(e.currentTarget.value) })}
        />
      </div>

      <!-- Airspeed -->
      <div class="space-y-1.5">
        <div class="flex items-center justify-between gap-1 text-xs">
          <span class="text-muted-foreground">Airspeed</span>
          <span class="tabular-mono {isStalled ? 'text-red-300 font-semibold' : 'text-foreground'}">
            {Math.round(windTunnel.speedMs)} m/s
            <span class="text-muted-foreground font-normal text-[11px]">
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
          class="wt-slider w-full"
          oninput={(e) => onUpdateState({ speedMs: Number(e.currentTarget.value) })}
        />
        <div class="grid grid-cols-3 gap-1 pt-0.5">
          <button
            type="button"
            class="h-6 rounded-sm border border-border bg-card hover:bg-secondary text-muted-foreground hover:text-foreground tabular-mono text-[10.5px] cursor-pointer transition-colors"
            onclick={() => applySpeedPreset('takeoff')}
          >
            Takeoff
          </button>
          <button
            type="button"
            class="h-6 rounded-sm border border-border bg-card hover:bg-secondary text-muted-foreground hover:text-foreground tabular-mono text-[10.5px] cursor-pointer transition-colors"
            onclick={() => applySpeedPreset('cruise')}
          >
            Cruise
          </button>
          <button
            type="button"
            class="h-6 rounded-sm border border-border bg-card hover:bg-secondary text-muted-foreground hover:text-foreground tabular-mono text-[10.5px] cursor-pointer transition-colors"
            onclick={() => applySpeedPreset('fast')}
          >
            Fast
          </button>
        </div>
      </div>

      <!-- Angle of Attack -->
      <div class="space-y-1.5">
        <div class="flex items-center justify-between gap-2 text-xs">
          <span class="text-muted-foreground">Angle of Attack</span>
          <div class="flex items-center gap-2">
            <span
              class="tabular-mono {windTunnel.aoaDeg > 20 ? 'text-amber-200 font-semibold' : 'text-foreground'}"
            >
              {windTunnel.aoaDeg >= 0 ? '+' : ''}{windTunnel.aoaDeg.toFixed(1)}°
            </span>
            <button
              type="button"
              class="h-5 px-1.5 rounded-sm border border-border bg-secondary hover:bg-accent text-foreground tabular-mono text-[10px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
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
          class="wt-slider w-full"
          oninput={(e) => onUpdateState({ aoaDeg: Number(e.currentTarget.value) })}
        />
      </div>

      <!-- Fuel Load -->
      <div class="space-y-1.5">
        <div class="flex items-center justify-between text-xs">
          <span class="text-muted-foreground">Fuel Load</span>
          <span class="tabular-mono text-foreground">
            {Math.round(windTunnel.fuelFrac * 100)}%
            <span class="text-muted-foreground text-[11px]">· {aeroResult.massT.toFixed(2)} t</span>
          </span>
        </div>
        <input
          type="range"
          min="0"
          max="100"
          step="5"
          value={Math.round(windTunnel.fuelFrac * 100)}
          aria-label="Fuel load percent"
          class="wt-slider w-full"
          oninput={(e) => onUpdateState({ fuelFrac: Number(e.currentTarget.value) / 100 })}
        />
      </div>

      <!-- Dry / Wet Afterburner Toggle -->
      {#if aeroResult.hasDualModeEngine}
        <div class="pt-2 border-t border-border flex items-center justify-between gap-2">
          <div class="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Flame
              class="w-3.5 h-3.5 {windTunnel.afterburnerWet
                ? 'text-amber-300'
                : 'text-muted-foreground'}"
            />
            <span>Engine Mode</span>
            <kbd class="px-1 py-0.5 rounded-sm border border-border bg-card text-[10px] tabular-mono">
              Space
            </kbd>
          </div>
          <div class="inline-flex rounded-sm border border-border bg-card p-0.5">
            <button
              type="button"
              class="h-6 px-2 rounded-sm tabular-mono text-[10.5px] cursor-pointer transition-colors {!windTunnel.afterburnerWet
                ? 'bg-primary text-primary-foreground font-medium'
                : 'text-muted-foreground hover:text-foreground'}"
              onclick={() => onUpdateState({ afterburnerWet: false })}
            >
              Dry
            </button>
            <button
              type="button"
              class="h-6 px-2 rounded-sm tabular-mono text-[10.5px] cursor-pointer transition-colors {windTunnel.afterburnerWet
                ? 'bg-[color:var(--status-warn)] text-zinc-950 font-semibold'
                : 'text-muted-foreground hover:text-foreground'}"
              onclick={() => onUpdateState({ afterburnerWet: true })}
            >
              Wet AB
            </button>
          </div>
        </div>
      {/if}
    </div>

    <!-- Live Flight Metrics & Stability -->
    <div class="p-3 rounded-md bg-background border border-border space-y-3">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          <Gauge class="w-3.5 h-3.5" />
          <span>Flight Mechanics</span>
        </div>
        <div class="flex items-center gap-1.5">
          {#if aeroResult.staticMarginM != null && aeroResult.stabilityGrade !== 'N/A'}
            <span class="text-[11px] tabular-mono text-muted-foreground">
              SM {aeroResult.staticMarginM >= 0 ? '+' : ''}{aeroResult.staticMarginM.toFixed(2)}m
            </span>
          {/if}
          {#if aeroResult.stabilityGrade === 'N/A'}
            <span
              class="px-1.5 py-0.5 rounded-sm border border-border bg-secondary text-[10.5px] tabular-mono font-medium text-muted-foreground"
            >
              N/A
            </span>
          {:else}
            <span
              class="px-1.5 py-0.5 rounded-sm border text-[10.5px] tabular-mono font-semibold {gradeClasses(aeroResult.stabilityGrade)}"
            >
              {aeroResult.stabilityGrade}
            </span>
          {/if}
        </div>
      </div>

      {#if aeroResult.wetDryFlipRisk && aeroResult.stabilityGrade !== 'N/A' && aeroResult.dryStabilityGrade !== 'N/A'}
        <div
          class="px-2.5 py-1.5 rounded-sm bg-[color:var(--status-warn-bg)] border border-[color:var(--status-warn-border)] text-[11px] text-amber-200 flex items-start gap-1.5 leading-snug"
        >
          <AlertTriangle class="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>
            Wet→Dry stability flip: becomes <strong class="tabular-mono">{aeroResult.dryStabilityGrade}</strong> at 0% fuel.
          </span>
        </div>
      {/if}

      <div class="grid grid-cols-3 gap-1.5">
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">Stall</span>
          <span class="text-xs tabular-mono font-semibold {isStalled ? 'text-red-300' : 'text-foreground'}">
            {aeroResult.stallSpeedMs != null ? `${aeroResult.stallSpeedMs.toFixed(0)} m/s` : '—'}
          </span>
        </div>
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">Trim AoA</span>
          <span class="text-xs tabular-mono font-semibold text-foreground">
            {aeroResult.trimAoaDeg != null
              ? `${aeroResult.trimAoaDeg.toFixed(1)}°`
              : aeroResult.stallSpeedMs == null
                ? '—'
                : 'Stall'}
          </span>
        </div>
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">L / D</span>
          <span class="text-xs tabular-mono font-semibold text-foreground">
            {aeroResult.ldRatio.toFixed(1)}
          </span>
        </div>
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">Max G</span>
          <span class="text-xs tabular-mono font-semibold text-foreground">
            {aeroResult.maxPullG.toFixed(1)} G
          </span>
        </div>
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">Top Spd</span>
          <span class="text-xs tabular-mono font-semibold text-foreground">
            {aeroResult.topSpeedMs > 0
              ? `${Math.round(aeroResult.topSpeedMs)} (M${aeroResult.topMach.toFixed(1)})`
              : '—'}
          </span>
        </div>
        <div class="px-2 py-1.5 rounded-sm bg-card border border-border">
          <span class="block text-[10px] uppercase text-muted-foreground">T − D</span>
          <span
            class="text-xs tabular-mono font-semibold {aeroResult.excessThrustKn >= 0
              ? 'text-green-300'
              : 'text-red-300'}"
          >
            {aeroResult.excessThrustKn >= 0 ? '+' : ''}{aeroResult.excessThrustKn.toFixed(0)} kN
          </span>
        </div>
      </div>

      <!-- Pitch / Roll / Yaw Maneuverability Stacked Bars -->
      <div class="space-y-2 pt-2 border-t border-border">
        <div class="flex items-center justify-between text-[11px] tabular-mono">
          <span class="uppercase tracking-wider text-muted-foreground font-sans font-semibold text-[10.5px]">
            Control Authority
          </span>
          <span class="text-foreground">Roll ~{Math.round(aeroResult.estRollRateDegS)}°/s</span>
        </div>

        <div class="space-y-1.5">
          {#each authRows as row (row.label)}
            <div class="space-y-1">
              <div class="flex items-center justify-between text-[11px] tabular-mono">
                <span class="text-muted-foreground">{row.label}</span>
                <span class="text-foreground">
                  {row.accel.toFixed(0)}°/s²
                  <span class="text-zinc-500">({row.t.total.toFixed(1)} kNm)</span>
                </span>
              </div>
              <div class="h-1.5 w-full rounded-sm bg-secondary overflow-hidden flex border border-border">
                {#if row.aeroPct > 0.2}
                  <div
                    class="h-full transition-all duration-100 bg-zinc-100"
                    style="width: {row.aeroPct.toFixed(1)}%;"
                    title="Aero: {row.t.aero.toFixed(1)} kNm"
                  ></div>
                {/if}
                {#if row.gimbalPct > 0.2}
                  <div
                    class="h-full transition-all duration-100 bg-zinc-400"
                    style="width: {row.gimbalPct.toFixed(1)}%;"
                    title="Gimbal: {row.t.gimbal.toFixed(1)} kNm"
                  ></div>
                {/if}
                {#if row.rwPct > 0.2}
                  <div
                    class="h-full transition-all duration-100 bg-zinc-600"
                    style="width: {row.rwPct.toFixed(1)}%;"
                    title="Reaction Wheel: {row.t.rw.toFixed(1)} kNm"
                  ></div>
                {/if}
              </div>
            </div>
          {/each}
        </div>

        <div class="flex items-center gap-3 text-[10px] tabular-mono text-muted-foreground">
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-xs bg-zinc-100"></span>Aero
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-xs bg-zinc-400"></span>Gimbal
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-xs bg-zinc-600"></span>RW
          </span>
        </div>
      </div>

      <!-- Inline SVG Thrust vs Drag Envelope Chart -->
      {#if chartCurves && chartDot}
        <div class="pt-2 border-t border-border space-y-1.5">
          <div class="flex items-center justify-between text-[10.5px]">
            <span class="uppercase tracking-wider font-semibold text-muted-foreground">
              Thrust vs Drag
            </span>
            <div class="flex items-center gap-2.5 tabular-mono text-[10px] text-muted-foreground">
              <span class="text-foreground">━ Thrust</span>
              <span class="text-red-300">━ Drag</span>
              {#if chartCurves.stallX != null}
                <span class="text-amber-200">┆ Stall</span>
              {/if}
            </div>
          </div>

          <svg
            viewBox="0 0 {CHART_W} {CHART_H}"
            class="w-full h-24 rounded-sm bg-card border border-border"
            role="img"
            aria-label="Thrust versus drag speed envelope chart"
          >
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T + CHART_PLOT_H}
              x2={CHART_W - CHART_PAD_R}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#27272a"
              stroke-width="1"
            />
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T}
              x2={CHART_PAD_L}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#27272a"
              stroke-width="1"
            />
            <line
              x1={CHART_PAD_L}
              y1={CHART_PAD_T + CHART_PLOT_H * 0.5}
              x2={CHART_W - CHART_PAD_R}
              y2={CHART_PAD_T + CHART_PLOT_H * 0.5}
              stroke="#1c1c20"
              stroke-dasharray="2 3"
              stroke-width="1"
            />

            {#if chartCurves.stallX != null}
              <line
                x1={chartCurves.stallX}
                y1={CHART_PAD_T}
                x2={chartCurves.stallX}
                y2={CHART_PAD_T + CHART_PLOT_H}
                stroke="#f59e0b"
                stroke-width="1.2"
                stroke-dasharray="3 2"
                opacity="0.8"
              />
            {/if}

            <polyline
              fill="none"
              stroke="#ef4444"
              stroke-width="1.5"
              stroke-linejoin="round"
              points={chartCurves.dragPoints}
            />
            <polyline
              fill="none"
              stroke="#fafafa"
              stroke-width="1.7"
              stroke-linejoin="round"
              points={chartCurves.thrustPoints}
            />

            <line
              x1={chartDot.curX}
              y1={CHART_PAD_T}
              x2={chartDot.curX}
              y2={CHART_PAD_T + CHART_PLOT_H}
              stroke="#a1a1aa"
              stroke-width="1"
              opacity="0.35"
            />
            <circle cx={chartDot.curX} cy={chartDot.curDragY} r="2.6" fill="#ef4444" />
            <circle
              cx={chartDot.curX}
              cy={chartDot.curThrustY}
              r="3.2"
              fill="#fafafa"
              stroke="#09090b"
              stroke-width="1"
            />

            <text
              x={CHART_PAD_L - 4}
              y={CHART_PAD_T + 6}
              text-anchor="end"
              fill="#71717a"
              font-size="8"
              font-family="monospace"
            >
              {Math.round(chartCurves.maxForce)}
            </text>
            <text
              x={CHART_PAD_L - 4}
              y={CHART_PAD_T + CHART_PLOT_H}
              text-anchor="end"
              fill="#71717a"
              font-size="8"
              font-family="monospace"
            >
              0
            </text>
            <text
              x={CHART_PAD_L}
              y={CHART_H - 4}
              text-anchor="start"
              fill="#71717a"
              font-size="8"
              font-family="monospace"
            >
              {chartCurves.minV}
            </text>
            <text
              x={CHART_W - CHART_PAD_R}
              y={CHART_H - 4}
              text-anchor="end"
              fill="#71717a"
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
    <div class="p-3 rounded-md bg-background border border-border space-y-3">
      <div class="flex items-center justify-between">
        <div class="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          <Sliders class="w-3.5 h-3.5" />
          <span>Stick &amp; Tuning</span>
        </div>
        <button
          type="button"
          class="h-6 px-2 rounded-sm border border-border bg-card hover:bg-secondary text-[10.5px] tabular-mono text-muted-foreground hover:text-foreground inline-flex items-center gap-1 cursor-pointer transition-colors"
          onclick={centerTrims}
        >
          <RotateCcw class="w-3 h-3" />
          <span>Center</span>
        </button>
      </div>

      <div class="space-y-2">
        <div class="space-y-1">
          <div class="flex items-center justify-between text-[11px] tabular-mono">
            <span class="text-muted-foreground">Pitch (W/S)</span>
            <span class="text-foreground">{Math.round(liveStick.pitch * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimPitch * 100)}
            aria-label="Pitch trim"
            class="wt-slider w-full"
            oninput={(e) => onUpdateState({ trimPitch: Number(e.currentTarget.value) / 100 })}
          />
        </div>

        <div class="space-y-1">
          <div class="flex items-center justify-between text-[11px] tabular-mono">
            <span class="text-muted-foreground">Roll (Q/E)</span>
            <span class="text-foreground">{Math.round(liveStick.roll * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimRoll * 100)}
            aria-label="Roll trim"
            class="wt-slider w-full"
            oninput={(e) => onUpdateState({ trimRoll: Number(e.currentTarget.value) / 100 })}
          />
        </div>

        <div class="space-y-1">
          <div class="flex items-center justify-between text-[11px] tabular-mono">
            <span class="text-muted-foreground">Yaw (A/D)</span>
            <span class="text-foreground">{Math.round(liveStick.yaw * 100)}%</span>
          </div>
          <input
            type="range"
            min="-100"
            max="100"
            step="5"
            value={Math.round(windTunnel.trimYaw * 100)}
            aria-label="Yaw trim"
            class="wt-slider w-full"
            oninput={(e) => onUpdateState({ trimYaw: Number(e.currentTarget.value) / 100 })}
          />
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3 pt-2 border-t border-border">
        <div class="space-y-1">
          <div class="flex items-center justify-between text-[11px] tabular-mono">
            <span class="text-muted-foreground">Auth</span>
            <span class="text-foreground">{windTunnel.authScalePct}%</span>
          </div>
          <input
            type="range"
            min="25"
            max="150"
            step="5"
            value={windTunnel.authScalePct}
            aria-label="Control authority percent"
            class="wt-slider w-full"
            oninput={(e) => onUpdateState({ authScalePct: Number(e.currentTarget.value) })}
          />
        </div>
        <div class="space-y-1">
          <div class="flex items-center justify-between text-[11px] tabular-mono">
            <span class="text-muted-foreground">Gimbal</span>
            <span class="text-foreground">{windTunnel.gimbalScalePct}%</span>
          </div>
          <input
            type="range"
            min="0"
            max="100"
            step="5"
            value={windTunnel.gimbalScalePct}
            aria-label="Engine gimbal percent"
            class="wt-slider w-full"
            oninput={(e) => onUpdateState({ gimbalScalePct: Number(e.currentTarget.value) })}
          />
        </div>
      </div>

      <!-- 3D Visual Layer Toggles -->
      <div class="pt-2 border-t border-border flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <label class="inline-flex items-center gap-1.5 cursor-pointer select-none text-foreground">
          <input
            type="checkbox"
            class="accent-zinc-100 w-3.5 h-3.5 rounded-xs cursor-pointer"
            checked={windTunnel.showStreamlines}
            onchange={(e) => onUpdateState({ showStreamlines: e.currentTarget.checked })}
          />
          <span>Streamlines</span>
        </label>
        <label class="inline-flex items-center gap-1.5 cursor-pointer select-none text-foreground">
          <input
            type="checkbox"
            class="accent-zinc-100 w-3.5 h-3.5 rounded-xs cursor-pointer"
            checked={windTunnel.showVectors}
            onchange={(e) => onUpdateState({ showVectors: e.currentTarget.checked })}
          />
          <span>Forces</span>
        </label>
        <label class="inline-flex items-center gap-1.5 cursor-pointer select-none text-foreground">
          <input
            type="checkbox"
            class="accent-zinc-100 w-3.5 h-3.5 rounded-xs cursor-pointer"
            checked={windTunnel.dynamicAttitude}
            onchange={(e) => onUpdateState({ dynamicAttitude: e.currentTarget.checked })}
          />
          <span>Dynamic Attitude</span>
        </label>
      </div>
    </div>
  </div>
{/if}

<style>
  input[type='range'].wt-slider {
    -webkit-appearance: none;
    appearance: none;
    height: 4px;
    border-radius: 999px;
    background: #27272a;
    outline: none;
    cursor: pointer;
  }

  input[type='range'].wt-slider::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    width: 13px;
    height: 13px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #52525b;
    cursor: pointer;
  }

  input[type='range'].wt-slider::-moz-range-thumb {
    width: 13px;
    height: 13px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #52525b;
    cursor: pointer;
  }
</style>
