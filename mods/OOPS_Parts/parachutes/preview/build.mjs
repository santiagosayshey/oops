import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const mcNodeModules = '/home/schau/code/ksp/mc/web/node_modules';
const require = createRequire(import.meta.url);
const esbuild = require(path.join(mcNodeModules, 'esbuild'));

const result = await esbuild.build({
  entryPoints: [path.join(__dirname, 'src/main.js')],
  bundle: true,
  format: 'iife',
  minify: true,
  write: false,
  target: ['es2020'],
  nodePaths: [mcNodeModules],
  logLevel: 'info',
});

const jsBundle = result.outputFiles[0].text;
// Escape closing script tags safely if any appear inside string literals
const safeJs = jsBundle.replace(/<\/script>/gi, '<\\/script>');

const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>OOPS PRS Canopy Physics Preview</title>
<style>
  :root {
    --bg-panel: rgba(13, 18, 26, 0.84);
    --bg-btn: rgba(28, 37, 50, 0.88);
    --bg-btn-hover: rgba(45, 58, 76, 0.95);
    --border: rgba(148, 163, 184, 0.22);
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --orange: #f97316;
    --green: #22c55e;
    --red: #ef4444;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%; overflow: hidden;
    background: #0b111a; color: var(--text);
    font-family: var(--sans); font-size: 12px;
    user-select: none; -webkit-user-select: none;
  }
  #viewport { position: fixed; inset: 0; }
  #viewport canvas { display: block; width: 100%; height: 100%; }

  .panel {
    position: fixed;
    background: var(--bg-panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    backdrop-filter: blur(10px);
    -webkit-backdrop-filter: blur(10px);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.42);
    z-index: 10;
  }

  /* Top-Left Telemetry HUD */
  #hud {
    top: 12px; left: 12px;
    width: 318px;
    padding: 10px 12px;
  }
  .hud-head {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; margin-bottom: 8px;
    border-bottom: 1px solid var(--border); padding-bottom: 7px;
  }
  .hud-title {
    font-weight: 700; font-size: 12px; letter-spacing: 0.04em;
    text-transform: uppercase; color: #f8fafc;
  }
  .led-badge {
    display: inline-flex; align-items: center; gap: 5px;
    font-family: var(--mono); font-size: 10px; font-weight: 600;
    padding: 2px 7px; border-radius: 99px;
    background: rgba(15, 23, 42, 0.85); border: 1px solid var(--border);
  }
  .led-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: #f97316;
  }
  .phase-row {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 8px; gap: 6px;
  }
  #hud-phase {
    font-family: var(--mono); font-size: 11px; font-weight: 700;
    color: var(--accent); letter-spacing: 0.03em;
  }
  #hud-time {
    font-family: var(--mono); font-size: 11px; color: var(--muted);
  }
  .telem-grid {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
  }
  .telem-cell {
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 6px; padding: 5px 6px;
  }
  .telem-lbl {
    font-size: 9px; text-transform: uppercase; letter-spacing: 0.05em;
    color: var(--muted); margin-bottom: 2px;
  }
  .telem-val {
    font-family: var(--mono); font-size: 12px; font-weight: 700; color: #f8fafc;
    display: flex; align-items: center; gap: 4px;
  }
  .tag {
    font-size: 8.5px; font-weight: 700; padding: 1px 4px; border-radius: 3px;
    letter-spacing: 0.03em;
  }
  .tag-ok { background: rgba(34, 197, 94, 0.22); color: #4ade80; }
  .tag-bad { background: rgba(239, 68, 68, 0.28); color: #f87171; }
  .tag-idle { background: rgba(148, 163, 184, 0.15); color: var(--muted); }

  /* Top-Center Mode Status Ribbon */
  #hud-mode-banner {
    position: fixed; top: 12px; left: 50%; transform: translateX(-50%);
    padding: 6px 14px; border-radius: 99px;
    background: rgba(14, 116, 144, 0.3);
    border: 1px solid rgba(56, 189, 248, 0.45);
    color: #e0f2fe; font-size: 11px; font-weight: 600;
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
    z-index: 10; white-space: nowrap; pointer-events: none;
  }
  #hud-mode-banner.stock-mode {
    background: rgba(185, 28, 28, 0.34);
    border-color: rgba(248, 113, 113, 0.55);
    color: #fee2e2;
  }

  /* Top-Right Scenario & A/B Switcher */
  #switcher {
    top: 12px; right: 12px;
    padding: 10px 12px; width: 308px;
    display: flex; flex-direction: column; gap: 8px;
  }
  .sec-lbl {
    font-size: 9.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.06em; color: var(--muted); margin-bottom: 4px;
  }
  .seg-row {
    display: flex; gap: 4px;
  }
  button {
    font-family: var(--sans); font-size: 11px; font-weight: 600;
    color: var(--text); background: var(--bg-btn);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 6px 8px; cursor: pointer; transition: 0.12s ease;
  }
  button:hover:not(:disabled) { background: var(--bg-btn-hover); border-color: rgba(148, 163, 184, 0.45); }
  button:disabled { opacity: 0.38; cursor: not-allowed; }
  button.active {
    background: rgba(56, 189, 248, 0.22);
    border-color: var(--accent); color: #e0f2fe;
  }
  .seg-row button { flex: 1; text-align: center; }
  button.ab-oops.active {
    background: rgba(34, 197, 94, 0.24); border-color: #4ade80; color: #dcfce7;
  }
  button.ab-stock.active {
    background: rgba(239, 68, 68, 0.26); border-color: #f87171; color: #fee2e2;
  }
  button.btn-cut {
    background: rgba(220, 38, 38, 0.24); border-color: rgba(248, 113, 113, 0.55); color: #fecaca;
  }
  button.btn-cut:hover:not(:disabled) { background: rgba(220, 38, 38, 0.42); }

  /* Bottom Control Dock */
  #dock {
    bottom: 12px; left: 50%; transform: translateX(-50%);
    padding: 9px 12px;
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    max-width: calc(100vw - 24px);
  }
  .dock-group {
    display: flex; align-items: center; gap: 5px;
    padding-right: 12px; border-right: 1px solid var(--border);
  }
  .dock-group:last-child { padding-right: 0; border-right: none; }
  .dock-lbl {
    font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.05em;
    color: var(--muted); margin-right: 2px; font-weight: 700;
  }
  .pill-note {
    font-family: var(--mono); font-size: 10.5px; color: var(--muted);
    padding: 4px 8px; background: rgba(15, 23, 42, 0.6); border-radius: 6px;
    border: 1px solid var(--border);
  }

  /* Pattern Swatches inside Right Panel */
  #pattern-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 4px;
  }
  .pat-btn {
    display: flex; align-items: center; gap: 6px;
    padding: 5px 7px; font-size: 10.5px; text-align: left;
  }
  .swatch {
    width: 13px; height: 13px; border-radius: 3px; flex-shrink: 0;
    border: 1px solid rgba(255,255,255,0.28);
  }
  .chk-row {
    display: flex; align-items: center; justify-content: space-between;
    padding-top: 2px; gap: 8px;
  }
  .chk-lbl {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 11px; color: var(--text); cursor: pointer;
  }
  .hint-keys {
    font-family: var(--mono); font-size: 9.5px; color: var(--muted);
    text-align: right; white-space: nowrap;
  }
  @media (max-width: 1020px) {
    #hud-mode-banner { display: none; }
  }
</style>
</head>
<body>
<div id="viewport"></div>

<div id="hud" class="panel">
  <div class="hud-head">
    <span class="hud-title">OOPS PRS Canopy Physics</span>
    <span class="led-badge" title="Housing 4-State Status LED (spec.md Table 3.3)">
      <span id="hud-led-dot" class="led-dot"></span>
      <span>LED: <span id="hud-led-text">ARMED</span></span>
    </span>
  </div>
  <div class="phase-row">
    <span id="hud-phase">ARMED DESCENT</span>
    <span id="hud-time">T+0.0s</span>
  </div>
  <div class="telem-grid">
    <div class="telem-cell">
      <div class="telem-lbl">Speed</div>
      <div id="hud-speed" class="telem-val">0.0 m/s</div>
    </div>
    <div class="telem-cell">
      <div class="telem-lbl">Height</div>
      <div id="hud-height" class="telem-val">0.0 m</div>
    </div>
    <div class="telem-cell">
      <div class="telem-lbl">Dyn Press q</div>
      <div id="hud-q" class="telem-val">0 Pa</div>
    </div>
    <div class="telem-cell" style="grid-column: span 2;">
      <div class="telem-lbl">Canopy Spread Angle</div>
      <div class="telem-val">
        <span id="hud-spread">0.0°</span>
        <span id="hud-spread-tag" class="tag tag-idle">—</span>
      </div>
    </div>
    <div class="telem-cell">
      <div class="telem-lbl">Droop</div>
      <div id="hud-droop" class="telem-val">0.0°</div>
    </div>
  </div>
</div>

<div id="hud-mode-banner">OOPS PROCEDURAL — Repulsion · Gravity Droop · Ground-Drape Collapse</div>

<div id="switcher" class="panel">
  <div>
    <div class="sec-lbl">Scenario</div>
    <div class="seg-row">
      <button data-scenario="capsule" class="active">Capsule Drop</button>
      <button data-scenario="spaceplane">Spaceplane Rollout</button>
    </div>
  </div>
  <div>
    <div class="sec-lbl">A/B Physics Comparison (Key: C)</div>
    <div class="seg-row">
      <button data-mode="oops" class="ab-oops active">OOPS Procedural</button>
      <button data-mode="stock" class="ab-stock">Stock KSP</button>
    </div>
  </div>
  <div>
    <div class="sec-lbl">Canopy Pattern (B9PartSwitch)</div>
    <div id="pattern-grid"></div>
  </div>
  <div>
    <div class="sec-lbl">Collapse Rest &amp; Fade Timer</div>
    <div class="seg-row">
      <button data-fade="fast" class="active">Fast Preview (4.5s)</button>
      <button data-fade="ksp">KSP Default (14s)</button>
    </div>
  </div>
  <div class="chk-row">
    <label class="chk-lbl">
      <input type="checkbox" id="chk-debug" />
      <span>Vectors &amp; Clearance Rings</span>
    </label>
    <span class="hint-keys">Space · R · X · C</span>
  </div>
</div>

<div id="dock" class="panel">
  <div class="dock-group">
    <button id="btn-play">Pause</button>
    <button id="btn-restart">Restart</button>
    <button id="btn-cut" class="btn-cut" disabled>Trigger Cut Now</button>
  </div>
  <div class="dock-group">
    <span class="dock-lbl">Speed</span>
    <button data-speed="0.25">0.25×</button>
    <button data-speed="0.5">0.5×</button>
    <button data-speed="1" class="active">1×</button>
    <button data-speed="2">2×</button>
  </div>
  <div class="dock-group">
    <span class="dock-lbl">Chutes</span>
    <div id="chute-count-group" style="display:flex;gap:4px;">
      <button data-count="2">2×</button>
      <button data-count="3" class="active">3×</button>
      <button data-count="4">4×</button>
    </div>
    <span id="chute-count-note" class="pill-note" style="display:none;">2× Twin Drag</span>
  </div>
  <div class="dock-group">
    <span class="dock-lbl">Camera</span>
    <button data-cam="orbit" class="active">Orbit</button>
    <button data-cam="chase">Chase</button>
    <button data-cam="top">Canopy Top</button>
    <button data-cam="side">Runway Side</button>
  </div>
</div>

<script>
${safeJs}
</script>
</body>
</html>
`;

const outPath = path.join(__dirname, 'canopy_sim.html');
fs.writeFileSync(outPath, html, 'utf8');
const kb = (Buffer.byteLength(html, 'utf8') / 1024).toFixed(1);
console.log(`Built ${outPath} (${kb} KB, zero external CDN dependencies)`);
