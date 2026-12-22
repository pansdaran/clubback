// Effetti sintetizzati con Web Audio: nessun file audio da scaricare.
import { getPref, setPref } from './storage.js';

let ctx = null;
let muted = getPref('muted', false);

export const isMuted = () => muted;
export function toggleMute() {
  muted = !muted;
  setPref('muted', muted);
  return muted;
}

// Da chiamare dentro un gesto dell'utente (requisito dei browser mobile).
export function unlock() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return;
  ctx ??= new AC();
  if (ctx.state === 'suspended') ctx.resume();
}

function tone(freq, start, duration, type = 'sine', volume = 0.12) {
  if (muted || !ctx) return;
  const t = ctx.currentTime + start;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  osc.frequency.value = freq;
  gain.gain.setValueAtTime(volume, t);
  gain.gain.exponentialRampToValueAtTime(0.001, t + duration);
  osc.connect(gain).connect(ctx.destination);
  osc.start(t);
  osc.stop(t + duration);
}

export const sfx = {
  tick: () => tone(880, 0, 0.09, 'square', 0.06),
  correct: () => { tone(523, 0, 0.12); tone(659, 0.09, 0.12); tone(784, 0.18, 0.2); },
  wrong: () => { tone(196, 0, 0.25, 'sawtooth'); tone(130, 0.2, 0.4, 'sawtooth'); },
  shield: () => { tone(330, 0, 0.15, 'triangle'); tone(440, 0.14, 0.2, 'triangle'); },
  win: () => [523, 659, 784, 1047, 784, 1047].forEach((f, i) => tone(f, i * 0.12, 0.22, 'triangle')),
};
