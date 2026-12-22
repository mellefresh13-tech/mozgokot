// Синтезированные звуки на Web Audio API — без внешних файлов.
import { storage } from './api.js';

let enabled = storage.get('mk_sound', 'on') !== 'off';
let ctx = null;

export function isSoundOn() {
  return enabled;
}

export function setSound(on) {
  enabled = Boolean(on);
  storage.set('mk_sound', enabled ? 'on' : 'off');
  if (enabled) sfx.click();
}

function ensureCtx() {
  if (!enabled) return null;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!ctx) ctx = new AC();
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  } catch (_) {
    return null;
  }
}

function tone(freq, { at = 0, dur = 0.12, type = 'sine', gain = 0.04, to = null } = {}) {
  const audio = ensureCtx();
  if (!audio) return;
  try {
    const t0 = audio.currentTime + at;
    const osc = audio.createOscillator();
    const amp = audio.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t0);
    if (to) osc.frequency.exponentialRampToValueAtTime(Math.max(20, to), t0 + dur);
    amp.gain.setValueAtTime(0.0001, t0);
    amp.gain.exponentialRampToValueAtTime(gain, t0 + 0.015);
    amp.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    osc.connect(amp).connect(audio.destination);
    osc.start(t0);
    osc.stop(t0 + dur + 0.03);
  } catch (_) {
    /* звук не критичен для игры */
  }
}

export const sfx = {
  click() {
    tone(520, { dur: 0.06, type: 'triangle', gain: 0.025 });
  },
  select() {
    tone(440, { dur: 0.07, type: 'triangle', gain: 0.035 });
    tone(660, { at: 0.05, dur: 0.08, type: 'triangle', gain: 0.025 });
  },
  correct() {
    tone(523.25, { dur: 0.16, type: 'sine', gain: 0.05 });
    tone(659.25, { at: 0.09, dur: 0.16, type: 'sine', gain: 0.05 });
    tone(783.99, { at: 0.18, dur: 0.24, type: 'sine', gain: 0.055 });
  },
  wrong() {
    tone(196, { dur: 0.22, type: 'sawtooth', gain: 0.03, to: 130 });
    tone(146.83, { at: 0.12, dur: 0.28, type: 'triangle', gain: 0.035, to: 98 });
  },
  start() {
    [392, 523.25, 659.25].forEach((f, i) => tone(f, { at: i * 0.09, dur: 0.14, type: 'triangle', gain: 0.04 }));
  },
  tick() {
    tone(880, { dur: 0.035, type: 'square', gain: 0.012 });
  },
  win() {
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((f, i) => tone(f, { at: i * 0.11, dur: i === notes.length - 1 ? 0.42 : 0.18, type: 'triangle', gain: 0.05 }));
    tone(1318.5, { at: 0.44, dur: 0.5, type: 'sine', gain: 0.045 });
  },
  lose() {
    [392, 349.23, 293.66].forEach((f, i) => tone(f, { at: i * 0.14, dur: 0.24, type: 'triangle', gain: 0.04 }));
  },
  levelup() {
    [659.25, 783.99, 1046.5, 1318.5].forEach((f, i) => tone(f, { at: i * 0.07, dur: 0.16, type: 'sine', gain: 0.04 }));
  },
};
