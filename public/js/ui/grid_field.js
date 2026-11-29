/* ============================================================================
 * KATEGORI        : FRONTEND UI - KANVAS GRID KELISTRIKAN
 * FUNGSI          : Latar belakang interaktif kanvas grid PLN dengan cache statis
 *                   offscreen, animasi ripple klik, sinkronisasi tema, dan idle stop.
 * CARI            : [CARI: kanvas grid pln, animasi latar, reduced motion, tema kanvas]
 * TITIK UBAH UTAMA: redrawPlnGridCanvas, initPlnGridCanvas
 * ============================================================================ */

/**
 * Kanvas Grid Kelistrikan PLN (#pln-grid-field) — ES Module CSP-Safe.
 * Selaras dengan Control Room Manajemen TDC (/dashboard):
 * - Offscreen static grid cache (48px) + node checkerboard
 * - Konduktor kursor halus + gelombang klik kelistrikan PLN
 * - Otomatis adaptif Light/Dark mode (MutationObserver pada data-theme)
 * - Hemat CPU/GPU dengan guard document.hidden, idle stop, & prefers-reduced-motion
 */

let gridRedrawFn = null;

/** Paksa gambar ulang latar grid statis (misal setelah pergantian tema). */
export function redrawPlnGridCanvas() {
  if (typeof gridRedrawFn === 'function') {
    gridRedrawFn();
  }
}

/** Inisialisasi kanvas grid interaktif sekali per sesi beserta observer tema dan visibilitas tab. */
export function initPlnGridCanvas() {
  const canvas = document.getElementById('pln-grid-field');
  if (!canvas || canvas.dataset.hmInit === '1') return;
  canvas.dataset.hmInit = '1';

  const ctx = canvas.getContext('2d', { alpha: true });
  if (!ctx) return;

  const spacing = 48;
  const indRadius = 175;
  let vw = window.innerWidth || document.documentElement.clientWidth || 1280;
  let vh = window.innerHeight || document.documentElement.clientHeight || 720;
  let mx = -9999;
  let my = -9999;
  let lastActiveAt = performance.now();
  let ripples = [];
  let dirty = true;
  let rafId = null;
  let scheduleFrame = () => {};

  const motionQuery = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let reduced = Boolean(motionQuery && motionQuery.matches);
  if (motionQuery && typeof motionQuery.addEventListener === 'function') {
    motionQuery.addEventListener('change', (ev) => {
      reduced = Boolean(ev.matches);
      dirty = true;
      scheduleFrame();
    });
  }

  const bgCanvas = document.createElement('canvas');
  const bgCtx = bgCanvas.getContext('2d');
  let bgThemeKey = '';

  const isDarkTheme = () => document.documentElement.getAttribute('data-theme') === 'dark';

  const rebuildStaticGrid = (isDark) => {
    if (!bgCtx || !vw || !vh) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const nextKey = `${vw}x${vh}@${dpr}:${isDark ? 'd' : 'l'}`;
    if (bgThemeKey === nextKey) return;
    bgThemeKey = nextKey;

    bgCanvas.width = Math.floor(vw * dpr);
    bgCanvas.height = Math.floor(vh * dpr);
    bgCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    bgCtx.clearRect(0, 0, vw, vh);

    const cols = Math.ceil(vw / spacing) + 1;
    const rows = Math.ceil(vh / spacing) + 1;
    bgCtx.lineWidth = 1;
    bgCtx.strokeStyle = isDark ? 'rgba(56, 189, 248, 0.068)' : 'rgba(0, 90, 156, 0.078)';
    bgCtx.beginPath();
    for (let c = 0; c <= cols; c++) {
      const x = c * spacing;
      bgCtx.moveTo(x, 0);
      bgCtx.lineTo(x, vh);
    }
    for (let r = 0; r <= rows; r++) {
      const y = r * spacing;
      bgCtx.moveTo(0, y);
      bgCtx.lineTo(vw, y);
    }
    bgCtx.stroke();

    bgCtx.fillStyle = isDark ? 'rgba(148, 163, 184, 0.18)' : 'rgba(15, 42, 74, 0.14)';
    bgCtx.beginPath();
    for (let r = 0; r <= rows; r++) {
      const y = r * spacing;
      for (let c = 0; c <= cols; c++) {
        if ((c + r) % 2 === 0) {
          bgCtx.rect(c * spacing - 1, y - 1, 2, 2);
        }
      }
    }
    bgCtx.fill();
  };

  const draw = () => {
    try {
      if (!vw || !vh) return;
      const now = performance.now();
      const isDark = isDarkTheme();
      rebuildStaticGrid(isDark);

      ctx.clearRect(0, 0, vw, vh);
      if (bgCanvas.width > 0 && bgCanvas.height > 0) {
        ctx.drawImage(bgCanvas, 0, 0, vw, vh);
      }

      if (ripples.length) {
        ripples = ripples.filter((rp) => (now - rp.start) < 780);
      }

      const cols = Math.ceil(vw / spacing) + 1;
      const rows = Math.ceil(vh / spacing) + 1;
      const hasPointer = mx > -100 && my > -100;

      if (hasPointer || ripples.length) {
        const maxReach = 295;
        let minC = cols;
        let maxC = -1;
        let minR = rows;
        let maxR = -1;

        if (hasPointer) {
          minC = Math.min(minC, Math.max(0, Math.floor((mx - indRadius) / spacing)));
          maxC = Math.max(maxC, Math.min(cols, Math.ceil((mx + indRadius) / spacing)));
          minR = Math.min(minR, Math.max(0, Math.floor((my - indRadius) / spacing)));
          maxR = Math.max(maxR, Math.min(rows, Math.ceil((my + indRadius) / spacing)));
        }
        for (let k = 0; k < ripples.length; k++) {
          const rp = ripples[k];
          minC = Math.min(minC, Math.max(0, Math.floor((rp.x - maxReach) / spacing)));
          maxC = Math.max(maxC, Math.min(cols, Math.ceil((rp.x + maxReach) / spacing)));
          minR = Math.min(minR, Math.max(0, Math.floor((rp.y - maxReach) / spacing)));
          maxR = Math.max(maxR, Math.min(rows, Math.ceil((rp.y + maxReach) / spacing)));
        }

        for (let r = minR; r <= maxR; r++) {
          const y = r * spacing;
          for (let c = minC; c <= maxC; c++) {
            const x = c * spacing;
            let cursorBoost = 0;
            if (hasPointer) {
              const dx = x - mx;
              const dy = y - my;
              if (Math.abs(dx) < indRadius && Math.abs(dy) < indRadius) {
                const dist = Math.hypot(dx, dy);
                if (dist < indRadius) cursorBoost = Math.pow(1 - dist / indRadius, 1.55);
              }
            }
            let rippleBoost = 0;
            for (let k = 0; k < ripples.length; k++) {
              const rp = ripples[k];
              const age = Math.max(0, Math.min(1, (now - rp.start) / 780));
              const dRing = Math.abs(Math.hypot(x - rp.x, y - rp.y) - age * 250);
              if (dRing < 42) rippleBoost = Math.max(rippleBoost, (1 - dRing / 42) * (1 - age));
            }
            const energy = Math.min(1, cursorBoost + rippleBoost);
            if (energy > 0.06) {
              if (cursorBoost > 0.16 && hasPointer) {
                ctx.strokeStyle = isDark
                  ? `rgba(56, 189, 248, ${(0.08 + cursorBoost * 0.24).toFixed(3)})`
                  : `rgba(0, 90, 156, ${(0.08 + cursorBoost * 0.22).toFixed(3)})`;
                ctx.lineWidth = 0.85 + cursorBoost * 0.7;
                ctx.beginPath();
                ctx.moveTo(x, y);
                ctx.lineTo(mx, my);
                ctx.stroke();
              }
              ctx.fillStyle = isDark
                ? `rgba(56, 189, 248, ${(0.28 + energy * 0.56).toFixed(3)})`
                : `rgba(0, 90, 156, ${(0.28 + energy * 0.52).toFixed(3)})`;
              ctx.beginPath();
              ctx.arc(x, y, Math.max(1, 1.6 + energy * 1.9), 0, Math.PI * 2);
              ctx.fill();
              if (energy > 0.48) {
                ctx.strokeStyle = isDark
                  ? `rgba(255, 204, 0, ${(energy * 0.45).toFixed(3)})`
                  : `rgba(2, 132, 199, ${(energy * 0.35).toFixed(3)})`;
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.arc(x, y, Math.max(2, 4.5 + energy * 2.5), 0, Math.PI * 2);
                ctx.stroke();
              }
            }
          }
        }
      }

      if (hasPointer) {
        ctx.strokeStyle = isDark ? 'rgba(56, 189, 248, 0.30)' : 'rgba(0, 90, 156, 0.25)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(mx, my, 18, 0, Math.PI * 2);
        ctx.stroke();

        ctx.strokeStyle = isDark ? 'rgba(255, 204, 0, 0.24)' : 'rgba(2, 132, 199, 0.16)';
        ctx.beginPath();
        ctx.arc(mx, my, 46, 0, Math.PI * 2);
        ctx.stroke();

        ctx.fillStyle = isDark ? 'rgba(56, 189, 248, 0.68)' : 'rgba(0, 90, 156, 0.62)';
        ctx.beginPath();
        ctx.arc(mx, my, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }

      for (let k = 0; k < ripples.length; k++) {
        const rp = ripples[k];
        const age = Math.max(0, Math.min(1, (now - rp.start) / 780));
        const alpha = (1 - age) * (isDark ? 0.52 : 0.44);
        const radius = Math.max(2, 12 + age * 238);
        ctx.strokeStyle = isDark
          ? `rgba(56, 189, 248, ${alpha.toFixed(3)})`
          : `rgba(0, 90, 156, ${alpha.toFixed(3)})`;
        ctx.lineWidth = Math.max(1, 2.2 * (1 - age));
        ctx.beginPath();
        ctx.arc(rp.x, rp.y, radius, 0, Math.PI * 2);
        ctx.stroke();

        if (age > 0.12) {
          const goldAlpha = (1 - age) * (isDark ? 0.36 : 0.28);
          ctx.strokeStyle = isDark
            ? `rgba(255, 204, 0, ${goldAlpha.toFixed(3)})`
            : `rgba(2, 132, 199, ${goldAlpha.toFixed(3)})`;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.arc(rp.x, rp.y, Math.max(4, radius - 22), 0, Math.PI * 2);
          ctx.stroke();
        }
      }
    } catch {
      // Fail-safe agar kendala render sementara tidak menghentikan loop
    }
  };

  const resize = () => {
    vw = window.innerWidth || document.documentElement.clientWidth || 1280;
    vh = window.innerHeight || document.documentElement.clientHeight || 720;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(vw * dpr);
    canvas.height = Math.floor(vh * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    bgThemeKey = '';
    dirty = true;
    draw();
  };

  gridRedrawFn = () => {
    bgThemeKey = '';
    dirty = true;
    draw();
  };

  const loop = () => {
    rafId = null;
    if (document.hidden) return;
    const now = performance.now();
    const needsRippleAnim = !reduced && ripples.length > 0;
    const isWarm = !reduced && (now - lastActiveAt) < 1200;
    if (dirty || needsRippleAnim || isWarm) {
      dirty = false;
      draw();
      if (needsRippleAnim || isWarm) {
        scheduleFrame();
      }
    }
  };

  scheduleFrame = () => {
    if (rafId !== null || document.hidden) return;
    rafId = requestAnimationFrame(loop);
  };

  const onPointerMove = (e) => {
    if (typeof e.clientX === 'number' && typeof e.clientY === 'number') {
      mx = e.clientX;
      my = e.clientY;
      lastActiveAt = performance.now();
      dirty = true;
      scheduleFrame();
    }
  };

  window.addEventListener(window.PointerEvent ? 'pointermove' : 'mousemove', onPointerMove, { passive: true, capture: true });
  window.addEventListener('pointerdown', (e) => {
    if (typeof e.clientX === 'number' && typeof e.clientY === 'number') {
      mx = e.clientX;
      my = e.clientY;
    }
    lastActiveAt = performance.now();
    if (!reduced && typeof e.clientX === 'number') {
      ripples.push({ x: e.clientX, y: e.clientY, start: performance.now() });
      if (ripples.length > 6) ripples.shift();
    }
    dirty = true;
    scheduleFrame();
  }, { passive: true, capture: true });

  document.addEventListener('mouseleave', () => {
    mx = -9999;
    my = -9999;
    dirty = true;
    scheduleFrame();
  });
  window.addEventListener('blur', () => {
    mx = -9999;
    my = -9999;
    dirty = true;
    scheduleFrame();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    } else if (!document.hidden) {
      dirty = true;
      scheduleFrame();
    }
  });
  window.addEventListener('resize', resize);

  if (typeof MutationObserver !== 'undefined') {
    const obs = new MutationObserver(() => {
      if (gridRedrawFn) gridRedrawFn();
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  }

  resize();
}
