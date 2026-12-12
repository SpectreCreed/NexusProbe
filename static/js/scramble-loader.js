/**
 * BEUI scramble loader port for Jinja/HTMX pages.
 * https://beui.dev/components/motion/loader
 */
const SCRAMBLE_GLYPHS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<>/*#@';

const scrambleTimers = new WeakMap();

function randomGlyph() {
  return SCRAMBLE_GLYPHS[Math.floor(Math.random() * SCRAMBLE_GLYPHS.length)];
}

function scrambleFrame(target, tick) {
  const total = target.length + 4;
  const reveal = tick % total;
  let s = '';
  for (let i = 0; i < target.length; i++) {
    s += i < reveal ? target[i] : randomGlyph();
  }
  return s;
}

function initScrambleLoader(el, options = {}) {
  if (!el) return;
  const target = (options.target || el.dataset.scrambleTarget || 'LOADING').toUpperCase();
  const speed = Number(options.speed ?? el.dataset.scrambleSpeed ?? 1);
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const prev = scrambleTimers.get(el);
  if (prev) clearInterval(prev);

  if (reduce) {
    el.textContent = target;
    return;
  }

  let tick = 0;
  const intervalMs = (speed / Math.max(target.length, 1)) * 1000 * 0.55;
  el.textContent = scrambleFrame(target, tick);
  const id = setInterval(() => {
    tick += 1;
    el.textContent = scrambleFrame(target, tick);
  }, intervalMs);
  scrambleTimers.set(el, id);
}

function initAllScrambleLoaders(root = document) {
  root.querySelectorAll('.scramble-loader, [data-scramble-target]').forEach((el) => {
    initScrambleLoader(el);
  });
}

document.addEventListener('DOMContentLoaded', () => {
  initAllScrambleLoaders();
});

document.addEventListener('htmx:afterSwap', (e) => {
  const target = e.detail?.target;
  if (target) initAllScrambleLoaders(target);
});

window.initScrambleLoader = initScrambleLoader;
window.initAllScrambleLoaders = initAllScrambleLoaders;