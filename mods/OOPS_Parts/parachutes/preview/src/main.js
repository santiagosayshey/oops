import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { createPatternLibrary, PATTERNS } from './textures.js';
import { buildEnvironment } from './environment.js';
import { ParachuteSimulation } from './physics.js';

const CAMERA_PRESETS = {
  capsule: {
    orbit: { offset: new THREE.Vector3(29, 13, 19), targetOffset: new THREE.Vector3(0, 0, 0) },
    chase: { offset: new THREE.Vector3(0, -14, 24), targetOffset: new THREE.Vector3(0, 2, 0) },
    top: { offset: new THREE.Vector3(0.5, 34, 6), targetOffset: new THREE.Vector3(0, 4, 0) },
    side: { offset: new THREE.Vector3(34, 1.5, 0), targetOffset: new THREE.Vector3(0, 0, 0) },
  },
  spaceplane: {
    orbit: { offset: new THREE.Vector3(28, 12, -26), targetOffset: new THREE.Vector3(0, 0, -4) },
    chase: { offset: new THREE.Vector3(0, 10.5, -42), targetOffset: new THREE.Vector3(0, 0.5, 2) },
    top: { offset: new THREE.Vector3(0.5, 42, -16), targetOffset: new THREE.Vector3(0, 0, -6) },
    side: { offset: new THREE.Vector3(36, 4.2, -10), targetOffset: new THREE.Vector3(0, -0.4, -5) },
  },
};

const LED_HUD_STYLES = {
  STOWED: { bg: '#374151', shadow: 'none', text: 'OFF' },
  ACTIVE: { bg: '#f97316', shadow: '0 0 8px #f97316', text: 'ARMED' },
  SEMIDEPLOYED: { bg: '#38bdf8', shadow: '0 0 8px #38bdf8', text: 'SEMI' },
  DEPLOYED: { bg: '#22c55e', shadow: '0 0 9px #22c55e', text: 'FULL' },
  CUT: { bg: '#4b5563', shadow: 'none', text: 'CUT' },
};

function init() {
  const container = document.getElementById('viewport');
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(48, window.innerWidth / window.innerHeight, 0.25, 4200);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.maxDistance = 240;
  controls.minDistance = 6;
  controls.maxPolarAngle = Math.PI * 0.495;

  const env = buildEnvironment(scene);
  const patternLib = createPatternLibrary();
  const sim = new ParachuteSimulation(scene, patternLib);

  let playing = true;
  let speedMult = 1.0;
  let activePreset = 'orbit';
  let userDragging = false;

  const prevFocus = new THREE.Vector3();
  const curFocus = new THREE.Vector3();
  const focusDelta = new THREE.Vector3();

  controls.addEventListener('start', () => {
    userDragging = true;
  });
  controls.addEventListener('end', () => {
    userDragging = false;
  });

  function applyCameraPreset(presetName, snap = true) {
    activePreset = presetName;
    const map = CAMERA_PRESETS[sim.scenario] || CAMERA_PRESETS.capsule;
    const cfg = map[presetName] || map.orbit;
    sim.getFocusPoint(curFocus);
    const desiredTarget = curFocus.clone().add(cfg.targetOffset);
    const desiredPos = desiredTarget.clone().add(cfg.offset);
    if (desiredPos.y < 1.0) desiredPos.y = 1.0;

    if (snap) {
      controls.target.copy(desiredTarget);
      camera.position.copy(desiredPos);
      prevFocus.copy(curFocus);
      controls.update();
    }
    syncUI();
  }

  // ---- UI Element References ----
  const elScenarioBtns = document.querySelectorAll('[data-scenario]');
  const elModeBtns = document.querySelectorAll('[data-mode]');
  const elSpeedBtns = document.querySelectorAll('[data-speed]');
  const elCountBtns = document.querySelectorAll('[data-count]');
  const elCamBtns = document.querySelectorAll('[data-cam]');
  const elFadeBtns = document.querySelectorAll('[data-fade]');
  const elPatternSelect = document.getElementById('pattern-grid');
  const elBtnPlay = document.getElementById('btn-play');
  const elBtnRestart = document.getElementById('btn-restart');
  const elBtnCut = document.getElementById('btn-cut');
  const elChkDebug = document.getElementById('chk-debug');
  const elCountGroup = document.getElementById('chute-count-group');
  const elCountNote = document.getElementById('chute-count-note');

  // HUD readouts
  const hudPhase = document.getElementById('hud-phase');
  const hudLedDot = document.getElementById('hud-led-dot');
  const hudLedText = document.getElementById('hud-led-text');
  const hudSpeed = document.getElementById('hud-speed');
  const hudHeight = document.getElementById('hud-height');
  const hudQ = document.getElementById('hud-q');
  const hudSpread = document.getElementById('hud-spread');
  const hudSpreadTag = document.getElementById('hud-spread-tag');
  const hudDroop = document.getElementById('hud-droop');
  const hudTime = document.getElementById('hud-time');
  const hudModeBanner = document.getElementById('hud-mode-banner');

  // Populate canopy pattern swatch buttons
  for (const p of PATTERNS) {
    const btn = document.createElement('button');
    btn.className = 'pat-btn';
    btn.dataset.pattern = p.id;
    btn.innerHTML = `<span class="swatch" style="background:linear-gradient(135deg,${p.primary} 50%,${p.secondary} 50%)"></span><span>${p.label}</span>`;
    btn.addEventListener('click', () => {
      sim.setPattern(p.id);
      syncUI();
    });
    elPatternSelect.appendChild(btn);
  }
  const elPatBtns = document.querySelectorAll('[data-pattern]');

  function syncUI() {
    elScenarioBtns.forEach((b) => b.classList.toggle('active', b.dataset.scenario === sim.scenario));
    elModeBtns.forEach((b) => b.classList.toggle('active', b.dataset.mode === sim.mode));
    elSpeedBtns.forEach((b) => b.classList.toggle('active', parseFloat(b.dataset.speed) === speedMult));
    elCountBtns.forEach((b) => b.classList.toggle('active', parseInt(b.dataset.count, 10) === sim.chuteCount));
    elCamBtns.forEach((b) => b.classList.toggle('active', b.dataset.cam === activePreset));
    elFadeBtns.forEach((b) => b.classList.toggle('active', b.dataset.fade === sim.fadeDurationMode));
    elPatBtns.forEach((b) => b.classList.toggle('active', b.dataset.pattern === sim.patternId));

    elBtnPlay.textContent = playing ? 'Pause' : 'Play';
    elBtnPlay.classList.toggle('active', !playing);

    const isCapsule = sim.scenario === 'capsule';
    elCountGroup.style.display = isCapsule ? 'flex' : 'none';
    elCountNote.style.display = isCapsule ? 'none' : 'inline-flex';

    hudModeBanner.textContent =
      sim.mode === 'oops'
        ? 'OOPS PROCEDURAL — Repulsion · Gravity Droop · Ground-Drape Collapse'
        : 'STOCK KSP — Overlapping Canopies · Rigid Rollout · 1-Frame Cut Poof';
    hudModeBanner.classList.toggle('stock-mode', sim.mode === 'stock');
  }

  function updateHUD() {
    const t = sim.telemetry;
    hudPhase.textContent = t.phaseLabel;
    hudSpeed.textContent = `${t.speedMs.toFixed(1)} m/s`;
    hudHeight.textContent = `${t.heightM.toFixed(1)} m`;
    hudQ.textContent = t.qPa >= 1000 ? `${(t.qPa / 1000).toFixed(2)} kPa` : `${t.qPa.toFixed(0)} Pa`;
    hudSpread.textContent = `${t.spreadDeg.toFixed(1)}°`;
    hudDroop.textContent = `${t.droopDeg.toFixed(1)}°`;
    hudTime.textContent = `T+${t.simTime.toFixed(1)}s`;

    const led = LED_HUD_STYLES[t.deployState] || LED_HUD_STYLES.STOWED;
    hudLedDot.style.background = led.bg;
    hudLedDot.style.boxShadow = led.shadow;
    hudLedText.textContent = led.text;

    if (t.deployState === 'SEMIDEPLOYED' || t.deployState === 'DEPLOYED') {
      if (t.clipping) {
        hudSpreadTag.textContent = 'CLIPPING';
        hudSpreadTag.className = 'tag tag-bad';
      } else {
        hudSpreadTag.textContent = 'CLEAR';
        hudSpreadTag.className = 'tag tag-ok';
      }
    } else {
      hudSpreadTag.textContent = '—';
      hudSpreadTag.className = 'tag tag-idle';
    }

    elBtnCut.disabled = !t.canCutNow;
  }

  // ---- Event Listeners ----
  elScenarioBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.scenario;
      if (next === sim.scenario) return;
      sim.setScenario(next);
      env.setScenarioMode(next);
      playing = true;
      applyCameraPreset(next === 'spaceplane' ? 'side' : 'orbit', true);
    });
  });

  elModeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      sim.setMode(btn.dataset.mode);
      if (!playing) {
        // Advance a tiny visual step so A/B toggle updates immediately even while paused
        sim.step(0.0001);
        updateHUD();
      }
      syncUI();
    });
  });

  elSpeedBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      speedMult = parseFloat(btn.dataset.speed);
      syncUI();
    });
  });

  elCountBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      sim.setChuteCount(parseInt(btn.dataset.count, 10));
      playing = true;
      applyCameraPreset(activePreset, true);
    });
  });

  elCamBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      applyCameraPreset(btn.dataset.cam, true);
    });
  });

  elFadeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      sim.setFadeDurationMode(btn.dataset.fade);
      syncUI();
    });
  });

  elBtnPlay.addEventListener('click', () => {
    playing = !playing;
    syncUI();
  });

  elBtnRestart.addEventListener('click', () => {
    sim.reset();
    playing = true;
    applyCameraPreset(activePreset, true);
  });

  elBtnCut.addEventListener('click', () => {
    sim.triggerCut();
    if (!playing) {
      sim.step(0.0001);
      updateHUD();
    }
  });

  elChkDebug.addEventListener('change', () => {
    sim.setShowDebug(elChkDebug.checked);
    if (!playing) sim.step(0.0001);
  });

  window.addEventListener('keydown', (ev) => {
    if (ev.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(ev.target.tagName)) return;
    if (ev.code === 'Space') {
      ev.preventDefault();
      playing = !playing;
      syncUI();
    } else if (ev.key === 'r' || ev.key === 'R') {
      sim.reset();
      playing = true;
      applyCameraPreset(activePreset, true);
    } else if (ev.key === 'x' || ev.key === 'X') {
      sim.triggerCut();
    } else if (ev.key === 'c' || ev.key === 'C') {
      sim.setMode(sim.mode === 'oops' ? 'stock' : 'oops');
      syncUI();
    }
  });

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  // Initial setup
  env.setScenarioMode(sim.scenario);
  applyCameraPreset('orbit', true);
  updateHUD();

  // Fixed-substep animation loop for rock-solid spring-damper stability at all speeds (0.25x .. 2x)
  let lastWall = performance.now();
  const MAX_SUBSTEP = 1 / 90;

  function animate(now) {
    requestAnimationFrame(animate);
    const rawDt = Math.min(0.05, Math.max(0, (now - lastWall) / 1000));
    lastWall = now;

    if (playing) {
      let rem = rawDt * speedMult;
      while (rem > 1e-6) {
        const stepDt = Math.min(MAX_SUBSTEP, rem);
        sim.step(stepDt);
        rem -= stepDt;
      }
    }

    // Smooth camera tracking of moving craft while preserving user orbit freedom!
    sim.getFocusPoint(curFocus);
    focusDelta.subVectors(curFocus, prevFocus);
    if (focusDelta.lengthSq() > 1e-9) {
      controls.target.add(focusDelta);
      camera.position.add(focusDelta);
      if (camera.position.y < 0.85) camera.position.y = 0.85;
      prevFocus.copy(curFocus);
    }

    // Keep shadow frustum centered on craft
    env.trackShadowTarget(sim.craftPos);

    controls.update();
    renderer.render(scene, camera);
    updateHUD();
  }

  requestAnimationFrame(animate);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
