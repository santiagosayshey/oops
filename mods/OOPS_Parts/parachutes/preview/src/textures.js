import * as THREE from 'three';

export const PATTERNS = [
  { id: 'orange', label: 'Orange / White', primary: '#d95a2b', secondary: '#eae7df' },
  { id: 'apollo', label: 'Apollo Ringsail', primary: '#c83e28', secondary: '#efece4' },
  { id: 'duna', label: 'Duna Binary', primary: '#c43a24', secondary: '#f1eee7' },
  { id: 'checker', label: 'Kevlar Checker', primary: '#e06c1f', secondary: '#262a31' },
];

function drawRipstopWeave(ctx, w, h, alpha = 0.075) {
  ctx.save();
  ctx.strokeStyle = `rgba(20, 24, 30, ${alpha})`;
  ctx.lineWidth = 1;
  const step = 12;
  ctx.beginPath();
  for (let x = 0; x <= w; x += step) {
    ctx.moveTo(x + 0.5, 0);
    ctx.lineTo(x + 0.5, h);
  }
  for (let y = 0; y <= h; y += step) {
    ctx.moveTo(0, y + 0.5);
    ctx.lineTo(w, y + 0.5);
  }
  ctx.stroke();

  // Subtle highlight threads every 4th cell for authentic ripstop nylon sheen
  ctx.strokeStyle = `rgba(255, 255, 255, ${alpha * 0.65})`;
  ctx.beginPath();
  for (let x = 0; x <= w; x += step * 4) {
    ctx.moveTo(x + 1.5, 0);
    ctx.lineTo(x + 1.5, h);
  }
  for (let y = 0; y <= h; y += step * 4) {
    ctx.moveTo(0, y + 1.5);
    ctx.lineTo(w, y + 1.5);
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * Radial canopy UV texture:
 *   u in [0, 1] -> azimuth around 16 gores
 *   v in [0, 1] -> radial 0 (apex vent) to 1 (outer skirt hem)
 */
function makeDiskPatternTexture(patternId) {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  const nGores = 16;
  const goreW = size / nGores;

  const WARM_WHITE = '#ece9e1';
  const ORANGE = '#d95a2b';
  const APOLLO_RED = '#c83e28';
  const DUNA_RED = '#c43a24';
  const HIVIS_ORANGE = '#e06c1f';
  const CHARCOAL = '#262b33';

  if (patternId === 'orange') {
    for (let g = 0; g < nGores; g++) {
      ctx.fillStyle = g % 2 === 0 ? ORANGE : WARM_WHITE;
      ctx.fillRect(g * goreW, 0, goreW + 0.5, size);
    }
    // Reinforced dark charcoal vent ring & band trim
    ctx.fillStyle = CHARCOAL;
    ctx.fillRect(0, 0, size, size * 0.14);
    ctx.fillStyle = '#333840';
    ctx.fillRect(0, size * 0.74, size, size * 0.045);
    ctx.fillRect(0, size * 0.96, size, size * 0.04);
  } else if (patternId === 'apollo') {
    // Warm-white crown with bold vermilion outer skirt band + 3 tracking gores
    ctx.fillStyle = WARM_WHITE;
    ctx.fillRect(0, 0, size, size);

    // 3 tracking gores evenly spaced
    const tracking = new Set([0, 5, 11]);
    for (let g = 0; g < nGores; g++) {
      if (tracking.has(g)) {
        ctx.fillStyle = APOLLO_RED;
        ctx.fillRect(g * goreW, size * 0.14, goreW + 0.5, size * 0.86);
      }
    }
    // Bold vermilion outer ring on skirt band and upper disk trim
    ctx.fillStyle = APOLLO_RED;
    ctx.fillRect(0, size * 0.62, size, size * 0.15);
    ctx.fillRect(0, size * 0.82, size, size * 0.18);
    // Thin dark accent band & vent collar
    ctx.fillStyle = '#2d3138';
    ctx.fillRect(0, 0, size, size * 0.12);
    ctx.fillStyle = WARM_WHITE;
    ctx.fillRect(0, size * 0.82, size, size * 0.03);
  } else if (patternId === 'duna') {
    // Mars 2020 Perseverance inspired asymmetric concentric binary pattern
    ctx.fillStyle = WARM_WHITE;
    ctx.fillRect(0, 0, size, size);

    // 4 concentric rings with deterministic binary encoding ("OOPS DUNA 2026" style)
    const rings = [
      { v0: 0.14, v1: 0.34, bits: 0b1011001011010011 },
      { v0: 0.34, v1: 0.56, bits: 0b0110110010110101 },
      { v0: 0.56, v1: 0.77, bits: 0b1101001110011010 },
      { v0: 0.82, v1: 0.98, bits: 0b1110101101011100 },
    ];
    for (const ring of rings) {
      const y0 = ring.v0 * size;
      const h = (ring.v1 - ring.v0) * size;
      for (let g = 0; g < nGores; g++) {
        const bit = (ring.bits >> g) & 1;
        ctx.fillStyle = bit ? DUNA_RED : WARM_WHITE;
        ctx.fillRect(g * goreW, y0, goreW + 0.5, h + 0.5);
      }
      // Subtle ring seam divider
      ctx.fillStyle = 'rgba(30,34,40,0.35)';
      ctx.fillRect(0, y0, size, 2.5);
    }
    ctx.fillStyle = CHARCOAL;
    ctx.fillRect(0, 0, size, size * 0.14);
  } else {
    // Hi-Vis Kevlar Checker: safety orange, warm white, dark Kevlar charcoal
    const rows = 8;
    const rowH = size / rows;
    for (let r = 0; r < rows; r++) {
      for (let g = 0; g < nGores; g++) {
        const idx = (r + g) % 3;
        if (r === 0) {
          ctx.fillStyle = CHARCOAL;
        } else if (r >= 6) {
          ctx.fillStyle = (g + r) % 2 === 0 ? HIVIS_ORANGE : CHARCOAL;
        } else {
          ctx.fillStyle = idx === 0 ? HIVIS_ORANGE : idx === 1 ? CHARCOAL : WARM_WHITE;
        }
        ctx.fillRect(g * goreW, r * rowH, goreW + 0.5, rowH + 0.5);
      }
    }
    // Bold Kevlar reinforcement belt
    ctx.fillStyle = CHARCOAL;
    ctx.fillRect(0, size * 0.73, size, size * 0.05);
  }

  // Ripstop grid + stitched radial load tapes between every gore
  drawRipstopWeave(ctx, size, size, 0.065);
  ctx.fillStyle = 'rgba(28, 32, 38, 0.42)';
  for (let g = 0; g < nGores; g++) {
    ctx.fillRect(g * goreW - 1.5, 0, 3, size);
  }
  // Subtle ambient occlusion gradient toward apex and skirt hem
  const grad = ctx.createLinearGradient(0, 0, 0, size);
  grad.addColorStop(0, 'rgba(0,0,0,0.22)');
  grad.addColorStop(0.25, 'rgba(255,255,255,0.05)');
  grad.addColorStop(0.78, 'rgba(0,0,0,0.04)');
  grad.addColorStop(1, 'rgba(0,0,0,0.18)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Cruciform arm UV texture:
 *   u in [0, 1] -> across arm width (0..1)
 *   v in [0, 1] -> along arm length from crown (0) to trailing scoop tip (1)
 */
function makeCruciformPatternTexture(patternId) {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  const WARM_WHITE = '#ece9e1';
  const ORANGE = '#d95a2b';
  const APOLLO_RED = '#c83e28';
  const DUNA_RED = '#c43a24';
  const HIVIS_ORANGE = '#e06c1f';
  const CHARCOAL = '#262b33';

  if (patternId === 'checker') {
    const cols = 4;
    const rows = 6;
    const cw = size / cols;
    const rh = size / rows;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        if (r === 0) {
          ctx.fillStyle = CHARCOAL;
        } else if ((r + c) % 2 === 0) {
          ctx.fillStyle = HIVIS_ORANGE;
        } else {
          ctx.fillStyle = r % 3 === 1 ? WARM_WHITE : CHARCOAL;
        }
        ctx.fillRect(c * cw, r * rh, cw + 0.5, rh + 0.5);
      }
    }
  } else if (patternId === 'orange') {
    const bands = 5;
    const bh = size / bands;
    for (let b = 0; b < bands; b++) {
      ctx.fillStyle = b % 2 === 0 ? ORANGE : WARM_WHITE;
      ctx.fillRect(0, b * bh, size, bh + 0.5);
    }
  } else if (patternId === 'apollo') {
    ctx.fillStyle = WARM_WHITE;
    ctx.fillRect(0, 0, size, size);
    ctx.fillStyle = APOLLO_RED;
    ctx.fillRect(0, size * 0.62, size, size * 0.34);
    ctx.fillRect(size * 0.35, 0, size * 0.3, size * 0.62);
  } else {
    // Duna binary blocks on cross arm
    ctx.fillStyle = WARM_WHITE;
    ctx.fillRect(0, 0, size, size);
    const cols = 4;
    const rows = 6;
    const mask = [
      [1, 0, 1, 1],
      [0, 1, 1, 0],
      [1, 1, 0, 1],
      [0, 0, 1, 1],
      [1, 0, 1, 0],
      [1, 1, 1, 0],
    ];
    const cw = size / cols;
    const rh = size / rows;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        ctx.fillStyle = mask[r][c] ? DUNA_RED : WARM_WHITE;
        ctx.fillRect(c * cw, r * rh, cw + 0.5, rh + 0.5);
      }
    }
  }

  drawRipstopWeave(ctx, size, size, 0.08);

  // Heavy Kevlar edge binding tape along left/right/tip edges
  ctx.fillStyle = CHARCOAL;
  ctx.fillRect(0, 0, size * 0.065, size);
  ctx.fillRect(size * 0.935, 0, size * 0.065, size);
  ctx.fillRect(0, size * 0.93, size, size * 0.07);
  // Central load tape
  ctx.fillStyle = 'rgba(30, 34, 40, 0.45)';
  ctx.fillRect(size * 0.485, 0, size * 0.03, size);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

export function createPatternLibrary() {
  const lib = {};
  for (const p of PATTERNS) {
    lib[p.id] = {
      disk: makeDiskPatternTexture(p.id),
      cruciform: makeCruciformPatternTexture(p.id),
    };
  }
  return lib;
}

export function createGrassTexture() {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = '#4f6d3c';
  ctx.fillRect(0, 0, size, size);

  // Deterministic organic grass variation + subtle mowed KSC field bands
  for (let i = 0; i < 8; i++) {
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.032)' : 'rgba(0,0,0,0.032)';
    ctx.fillRect(i * (size / 8), 0, size / 8, size);
  }
  let seed = 1337;
  const rand = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
  for (let i = 0; i < 4500; i++) {
    const x = rand() * size;
    const y = rand() * size;
    const r = 1 + rand() * 3.5;
    ctx.fillStyle = rand() > 0.5 ? 'rgba(116,148,74,0.16)' : 'rgba(42,60,30,0.16)';
    ctx.fillRect(x, y, r, r);
  }
  // Subtle crisp engineering survey grid (10m squares)
  ctx.strokeStyle = 'rgba(255,255,255,0.075)';
  ctx.lineWidth = 1.5;
  ctx.strokeRect(0.75, 0.75, size - 1.5, size - 1.5);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(80, 80);
  tex.anisotropy = 8;
  return tex;
}

export function createRunwayTexture() {
  // Mapped onto a 46 m wide (U) x 1600 m long (V) runway strip
  const w = 512;
  const h = 4096;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  // Concrete / weathered asphalt base
  ctx.fillStyle = '#3b3f45';
  ctx.fillRect(0, 0, w, h);

  // Concrete slab expansion joints + subtle surface grain
  let seed = 4242;
  const rand = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
  for (let i = 0; i < 9000; i++) {
    const x = rand() * w;
    const y = rand() * h;
    ctx.fillStyle = rand() > 0.5 ? 'rgba(255,255,255,0.035)' : 'rgba(0,0,0,0.05)';
    ctx.fillRect(x, y, 2 + rand() * 4, 2 + rand() * 6);
  }
  ctx.strokeStyle = 'rgba(20, 22, 26, 0.22)';
  ctx.lineWidth = 2;
  for (let y = 0; y < h; y += 64) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }

  // Rubber tire touchdown marks near approach end (y ~ 420..1200)
  for (let i = 0; i < 65; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const x = w * 0.5 + side * (26 + rand() * 44);
    const y = 360 + rand() * 750;
    const len = 70 + rand() * 190;
    const grad = ctx.createLinearGradient(x, y, x, y + len);
    grad.addColorStop(0, 'rgba(12,13,15,0.0)');
    grad.addColorStop(0.2, 'rgba(12,13,15,0.26)');
    grad.addColorStop(1, 'rgba(12,13,15,0.0)');
    ctx.fillStyle = grad;
    ctx.fillRect(x - 3, y, 6, len);
  }

  // Crisp edge lines
  ctx.fillStyle = '#d8dce0';
  ctx.fillRect(22, 40, 8, h - 80);
  ctx.fillRect(w - 30, 40, 8, h - 80);

  // Yellow shoulder warning stripes
  ctx.fillStyle = '#c89b2c';
  ctx.fillRect(6, 40, 6, h - 80);
  ctx.fillRect(w - 12, 40, 6, h - 80);

  // Threshold piano keys (both ends)
  ctx.fillStyle = '#e5e8ec';
  const drawThreshold = (yStart) => {
    for (let i = 0; i < 8; i++) {
      const x = 52 + i * 54;
      if (Math.abs(x + 14 - w / 2) < 22) continue;
      ctx.fillRect(x, yStart, 26, 110);
    }
  };
  drawThreshold(70);
  drawThreshold(h - 180);

  // "09" painted runway number
  ctx.save();
  ctx.fillStyle = '#e5e8ec';
  ctx.font = 'bold 110px monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText('09', w * 0.5, 255);
  ctx.restore();

  // Aiming point blocks (1000 ft / 300 m)
  ctx.fillStyle = '#e5e8ec';
  ctx.fillRect(92, 620, 44, 150);
  ctx.fillRect(w - 136, 620, 44, 150);

  // Centerline dashes
  ctx.fillStyle = '#e8ebef';
  for (let y = 340; y < h - 240; y += 140) {
    ctx.fillRect(w * 0.5 - 6, y, 12, 76);
  }

  // Distance tick markers every 250 m along runway edges
  ctx.fillStyle = 'rgba(232, 235, 239, 0.75)';
  for (let y = 800; y < h - 400; y += 512) {
    ctx.fillRect(42, y, 28, 12);
    ctx.fillRect(w - 70, y, 28, 12);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 16;
  tex.needsUpdate = true;
  return tex;
}
