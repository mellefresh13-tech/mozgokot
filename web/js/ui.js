// Общие UI-помощники: экранирование, форматирование, тосты, модальные окна, конфетти.
import { getTelegram } from './api.js';
import { icon } from './icons.js';

export function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function fmtNum(n) {
  return new Intl.NumberFormat('ru-RU').format(Number(n) || 0);
}

export function plural(n, one, few, many) {
  const mod10 = Math.abs(n) % 10;
  const mod100 = Math.abs(n) % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

export function fmtDuration(ms) {
  const total = Math.max(0, Math.round((Number(ms) || 0) / 1000));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export function fmtClock(seconds) {
  const s = Math.max(0, Math.ceil(Number(seconds) || 0));
  const m = Math.floor(s / 60);
  if (m <= 0) return `${s} сек`;
  return `${m}:${String(s % 60).padStart(2, '0')}`;
}

export function fmtDate(unixSeconds) {
  try {
    const d = new Date((Number(unixSeconds) || 0) * 1000);
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    const time = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
    if (sameDay) return `Сегодня, ${time}`;
    const date = d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
    return `${date}, ${time}`;
  } catch (_) {
    return '';
  }
}

export function difficultyLabel(level) {
  return { 1: 'Легко', 2: 'Средне', 3: 'Сложно' }[Number(level)] || 'Вопрос';
}

export function userLevel(user) {
  return Number(user?.level) || 1;
}

export function avatarHtml(name, color = 0, extraClass = '') {
  const letter = esc((String(name || '?').trim()[0] || '?').toUpperCase());
  const tone = Math.abs(Number(color) || 0) % 8;
  return `<span class="avatar av-${tone} ${extraClass}" aria-hidden="true">${letter}</span>`;
}

export function viewHeader({ title = '', back = false, right = '', subtitle = '' } = {}) {
  return `
    <header class="view-head">
      ${back ? `<button class="icon-btn" data-action="back" aria-label="Назад">${icon('arrow-left')}</button>` : '<span class="view-head-spacer"></span>'}
      <div class="view-head-title">
        ${title ? `<h1>${esc(title)}</h1>` : ''}
        ${subtitle ? `<p>${esc(subtitle)}</p>` : ''}
      </div>
      <div class="view-head-right">${right || '<span class="view-head-spacer"></span>'}</div>
    </header>
  `;
}

export function haptic(kind = 'light') {
  try {
    const hf = getTelegram()?.HapticFeedback;
    if (!hf) return;
    if (kind === 'success' || kind === 'error' || kind === 'warning') hf.notificationOccurred(kind);
    else if (kind === 'select') hf.selectionChanged();
    else hf.impactOccurred(kind);
  } catch (_) {
    /* не критично */
  }
}

// --- Тосты ---------------------------------------------------------------
let toastTimer = null;

export function toast(message, type = 'info', duration = 2800) {
  const root = document.getElementById('toast-root');
  if (!root) return;
  root.innerHTML = `<div class="toast toast--${esc(type)}" role="status">${esc(message)}</div>`;
  const node = root.firstElementChild;
  requestAnimationFrame(() => node.classList.add('is-visible'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.classList.remove('is-visible');
    setTimeout(() => {
      if (node.parentNode === root) root.innerHTML = '';
    }, 250);
  }, duration);
}

// --- Модальные окна ------------------------------------------------------
let modalCleanup = null;

export function closeModal() {
  const root = document.getElementById('modal-root');
  if (root) root.innerHTML = '';
  document.body.classList.remove('modal-open');
  if (modalCleanup) {
    const fn = modalCleanup;
    modalCleanup = null;
    fn();
  }
}

export function openModal({ title, text = '', confirmText = 'Ок', cancelText = 'Отмена', onConfirm = null, onCancel = null, danger = false, hideCancel = false, iconName = '' }) {
  closeModal();
  const root = document.getElementById('modal-root');
  if (!root) return;
  root.innerHTML = `
    <div class="modal-backdrop" data-modal-backdrop>
      <div class="modal-card" role="dialog" aria-modal="true" aria-label="${esc(title)}">
        ${iconName ? `<div class="modal-icon ${danger ? 'is-danger' : ''}">${icon(iconName)}</div>` : ''}
        <h3>${esc(title)}</h3>
        ${text ? `<p>${esc(text)}</p>` : ''}
        <div class="modal-actions">
          ${hideCancel ? '' : `<button class="btn btn--ghost" data-modal-cancel>${esc(cancelText)}</button>`}
          <button class="btn ${danger ? 'btn--danger' : 'btn--primary'}" data-modal-confirm>${esc(confirmText)}</button>
        </div>
      </div>
    </div>`;
  document.body.classList.add('modal-open');
  const backdrop = root.querySelector('[data-modal-backdrop]');
  const confirmBtn = root.querySelector('[data-modal-confirm]');
  const cancelBtn = root.querySelector('[data-modal-cancel]');
  const close = (confirmed) => {
    closeModal();
    if (confirmed) onConfirm?.();
    else onCancel?.();
  };
  confirmBtn?.addEventListener('click', () => close(true));
  cancelBtn?.addEventListener('click', () => close(false));
  backdrop?.addEventListener('click', (e) => {
    if (e.target === backdrop) close(false);
  });
  const onKey = (e) => {
    if (e.key === 'Escape') close(false);
  };
  document.addEventListener('keydown', onKey);
  modalCleanup = () => document.removeEventListener('keydown', onKey);
}

// --- Конфетти ------------------------------------------------------------
let confettiRaf = null;

export function launchConfetti({ count = 110, duration = 2600 } = {}) {
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
  const canvas = document.getElementById('confetti');
  if (!canvas) return;
  if (confettiRaf) cancelAnimationFrame(confettiRaf);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = window.innerWidth;
  const h = window.innerHeight;
  canvas.width = Math.floor(w * dpr);
  canvas.height = Math.floor(h * dpr);
  canvas.style.display = 'block';
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const colors = ['#FFD166', '#FF9F43', '#4DE3B5', '#8B7BFF', '#FF6B7A', '#65B8FF', '#FFF4E2'];
  const parts = Array.from({ length: count }, (_, i) => {
    const fromLeft = i % 2 === 0;
    return {
      x: fromLeft ? w * 0.12 : w * 0.88,
      y: h * 0.42,
      vx: (fromLeft ? 1 : -1) * (1.5 + Math.random() * 5.5),
      vy: -(5 + Math.random() * 8),
      g: 0.17 + Math.random() * 0.08,
      w: 6 + Math.random() * 7,
      h: 4 + Math.random() * 6,
      rot: Math.random() * Math.PI * 2,
      vr: (Math.random() - 0.5) * 0.3,
      color: colors[i % colors.length],
      life: 0,
      maxLife: 0.65 + Math.random() * 0.35,
    };
  });
  const start = performance.now();
  function frame(now) {
    const elapsed = now - start;
    ctx.clearRect(0, 0, w, h);
    let alive = 0;
    for (const p of parts) {
      p.life += 1 / 60;
      if (p.life < p.maxLife) alive += 1;
      p.x += p.vx;
      p.y += p.vy;
      p.vy += p.g;
      p.vx *= 0.992;
      p.rot += p.vr;
      const alpha = Math.max(0, 1 - p.life / p.maxLife);
      if (alpha <= 0) continue;
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.life * 9)));
      ctx.restore();
    }
    if (elapsed < duration && alive > 0) {
      confettiRaf = requestAnimationFrame(frame);
    } else {
      ctx.clearRect(0, 0, w, h);
      canvas.style.display = 'none';
      confettiRaf = null;
    }
  }
  confettiRaf = requestAnimationFrame(frame);
}

export function stopConfetti() {
  if (confettiRaf) cancelAnimationFrame(confettiRaf);
  confettiRaf = null;
  const canvas = document.getElementById('confetti');
  if (canvas) {
    const ctx = canvas.getContext('2d');
    ctx?.clearRect(0, 0, canvas.width, canvas.height);
    canvas.style.display = 'none';
  }
}

// --- Спиннер -------------------------------------------------------------
export function spinnerHtml(label = '') {
  return `<div class="spinner-wrap"><span class="spinner" aria-hidden="true"></span>${label ? `<span>${esc(label)}</span>` : ''}</div>`;
}
