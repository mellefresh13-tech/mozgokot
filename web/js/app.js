// Точка входа Mini App «МозгоКот»: загрузка, маршрутизация, делегирование событий и таймеры.
import { state, hooks, go, goTab, backRaw, refreshMe } from './core.js';
import { api, initTelegram, getTelegram, getStartParam, webappLink, inviteLink, storage } from './api.js';
import { setSound, isSoundOn, sfx } from './sound.js';
import { fmtNum, haptic, toast, openModal, closeModal, stopConfetti } from './ui.js';
import {
  renderSplash,
  renderHome,
  renderSetup,
  renderResult,
  renderLeaderboard,
  renderProfile,
  renderTabbar,
} from './views.js';
import { solo, startSolo, answerSolo, nextSolo, leaveSolo, tickSolo, renderSolo } from './solo.js';
import {
  duel,
  openDuel,
  createDuel,
  joinDuel,
  cancelDuelConnect,
  answerDuel,
  setDuelReady,
  requestRematch,
  leaveRoom,
  handleDuelBack,
  tickDuel,
  normalizeCode,
  savedDuelRoom,
} from './duel.js';
import { renderDuelScreen } from './duel_views.js';

const DIFFS = ['mixed', 'easy', 'medium', 'hard'];
const DIFF_WORD = { mixed: 'микс', easy: 'легко', medium: 'средне', hard: 'сложно' };
let booting = false;

// --- Маршрутизация startapp --------------------------------------------------
function parseStartParam(raw) {
  const p = String(raw || '').trim();
  if (!p) return null;
  const room = /^room[_-]?([A-Za-z0-9]{6})$/i.exec(p);
  if (room) return { type: 'duel', code: room[1].toUpperCase() };
  if (/^duel$/i.test(p)) return { type: 'duel', code: '' };
  if (/^(rating|leaderboard|top)$/i.test(p)) return { type: 'leaderboard' };
  if (/^profile$/i.test(p)) return { type: 'profile' };
  return null;
}

function applyStartRoute() {
  const start = parseStartParam(getStartParam());
  if (start?.type === 'duel') {
    openDuel({ code: start.code || '' });
    return;
  }
  if (start?.type === 'leaderboard') {
    openLeaderboardTab();
    return;
  }
  if (start?.type === 'profile') {
    openProfileTab();
    return;
  }
  const saved = savedDuelRoom();
  if (saved) {
    openDuel({ code: saved });
    return;
  }
  goTab('home');
}

// --- Загрузка ---------------------------------------------------------------
async function bootGame() {
  if (booting) return;
  booting = true;
  state.bootError = '';
  state.stack = [];
  state.screen = 'splash';
  state.params = {};
  render();
  try {
    const config = await api('/api/config', { timeoutMs: 12000 });
    state.config = config;
    await refreshMe();
    booting = false;
    applyStartRoute();
  } catch (err) {
    booting = false;
    state.bootError = err?.message || 'Не удалось загрузить приложение. Попробуйте ещё раз.';
    render();
  }
}

// --- Рейтинг ----------------------------------------------------------------
async function loadLeaderboard() {
  const lb = state.lb;
  lb.seq = (lb.seq || 0) + 1;
  const seq = lb.seq;
  const mode = lb.mode;
  lb.loading = true;
  lb.error = '';
  if (state.screen === 'leaderboard') render();
  try {
    const data = await api(`/api/leaderboard?mode=${encodeURIComponent(mode)}&limit=50`);
    if (lb.seq !== seq) return;
    lb.data = data;
    lb.error = '';
  } catch (err) {
    if (lb.seq !== seq) return;
    const message = err?.message || 'Не удалось загрузить рейтинг';
    if (lb.data) toast(`Не удалось обновить рейтинг: ${message}`, 'error');
    else {
      lb.data = null;
      lb.error = message;
    }
  } finally {
    if (lb.seq === seq) {
      lb.loading = false;
      if (state.screen === 'leaderboard') render();
    }
  }
}

function setLbMode(mode) {
  if (!['sprint', 'ladder', 'duel'].includes(mode) || state.lb.mode === mode) return;
  state.lb.mode = mode;
  state.lb.data = null;
  state.lb.error = '';
  haptic('select');
  sfx.click();
  loadLeaderboard();
}

function openLeaderboardTab() {
  goTab('leaderboard');
  loadLeaderboard();
}

function openProfileTab() {
  goTab('profile');
  refreshMe()
    .then(() => {
      if (state.screen === 'profile') render();
    })
    .catch(() => {
      /* показываем уже загруженный профиль */
    });
}

// --- Рендер ------------------------------------------------------------------
function render() {
  const app = document.getElementById('app');
  if (!app) return;
  let html = '';
  try {
    switch (state.screen) {
      case 'splash':
        html = renderSplash();
        break;
      case 'home':
        html = renderHome();
        break;
      case 'setup':
        html = renderSetup();
        break;
      case 'solo':
        html = renderSolo();
        break;
      case 'result':
        html = renderResult();
        break;
      case 'duel':
        html = renderDuelScreen(duel);
        break;
      case 'leaderboard':
        html = renderLeaderboard();
        break;
      case 'profile':
        html = renderProfile();
        break;
      default:
        html = renderSplash();
    }
  } catch (err) {
    console.error('Ошибка отрисовки экрана', err);
    html = `
      <div class="screen screen--splash">
        <div class="splash-inner">
          <h1 class="splash-title">МозгоКот</h1>
          <div class="splash-error">
            <p>Что-то пошло не так при отрисовке экрана. Попробуйте перезагрузить приложение.</p>
            <button class="btn btn--soft" data-action="retry-boot">Перезагрузить</button>
          </div>
        </div>
      </div>`;
  }
  app.innerHTML = html;

  const tabs = renderTabbar();
  const tabbar = document.getElementById('tabbar');
  if (tabbar) {
    tabbar.innerHTML = tabs.visible ? tabs.html : '';
    tabbar.hidden = !tabs.visible;
  }

  if (state.screen === 'duel') tickDuel();
  else if (state.screen === 'solo') tickSolo();
}

// --- Действия ----------------------------------------------------------------
function goHomeTab() {
  stopConfetti();
  goTab('home');
}

function confirmLeaveSolo() {
  if (!solo.active || !solo.game) {
    leaveSolo();
    if (!backRaw()) goTab('home');
    return;
  }
  openModal({
    iconName: 'exit',
    danger: true,
    title: 'Выйти из игры?',
    text: 'Текущая партия не сохранится: набранные очки и серия сгорят.',
    confirmText: 'Выйти',
    cancelText: 'Продолжить',
    onConfirm: () => {
      leaveSolo();
      sfx.click();
      if (!backRaw()) goHomeTab();
    },
  });
}

function handleBack() {
  if (document.body.classList.contains('modal-open')) {
    closeModal();
    return;
  }
  switch (state.screen) {
    case 'duel':
      handleDuelBack();
      return;
    case 'solo':
      confirmLeaveSolo();
      return;
    case 'setup':
      if (!backRaw()) goHomeTab();
      return;
    case 'result':
      goHomeTab();
      return;
    case 'leaderboard':
    case 'profile':
      goHomeTab();
      return;
    default:
      if (!backRaw()) goHomeTab();
  }
}

// --- Буфер обмена и шаринг ---------------------------------------------------
async function copyText(text, okMessage) {
  let ok = false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      ok = true;
    }
  } catch (_) {
    ok = false;
  }
  if (!ok) {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      ok = document.execCommand('copy');
      ta.remove();
    } catch (_) {
      ok = false;
    }
  }
  if (ok) {
    haptic('light');
    sfx.click();
    toast(okMessage, 'success', 2000);
  } else {
    toast(`Не удалось скопировать. Скопируйте вручную: ${text}`, 'error', 3800);
  }
}

function openShare(url, text) {
  const share = `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
  const tg = getTelegram();
  try {
    if (tg?.openTelegramLink) {
      tg.openTelegramLink(share);
      return;
    }
  } catch (_) {
    /* откроем в новой вкладке */
  }
  window.open(share, '_blank', 'noopener');
}

function shareInvite() {
  const room = duel.room;
  if (!room) return;
  const url = inviteLink(state.config, room.code);
  const text = `Сыграем в дуэль 1×1 в «МозгоКоте»? Код комнаты: ${room.code}. Жми на ссылку — и в бой!`;
  haptic('light');
  sfx.click();
  openShare(url, text);
}

function shareResult() {
  const s = state.result;
  if (!s) return;
  let text;
  if (s.mode === 'ladder') {
    text = `МозгоКот 🐱 Лестница: ${fmtNum(s.score)} очков, ступеней пройдено ${s.steps_passed ?? s.correct} из ${s.steps_total ?? 10}.`;
  } else {
    text = `МозгоКот 🐱 Спринт (${DIFF_WORD[s.difficulty] || 'микс'}): ${fmtNum(s.score)} очков, ${s.correct} из ${s.total} верно, серия ×${s.max_streak}.`;
  }
  if (s.is_new_best) text += ' Новый рекорд!';
  if (s.ladder_completed) text += ' Лестница покорена!';
  text += ' Сыграй и ты:';
  haptic('light');
  sfx.click();
  openShare(webappLink(state.config), text);
}

async function handleAction(action, el) {
  const mode = el.dataset.mode;
  const diff = el.dataset.diff;
  switch (action) {
    case 'sound-toggle': {
      const next = !isSoundOn();
      setSound(next);
      state.sound = next;
      render();
      toast(next ? 'Звук включён' : 'Звук выключен', 'info', 1400);
      return;
    }
    case 'retry-boot':
      bootGame();
      return;
    case 'back':
      handleBack();
      return;
    case 'tab': {
      const tab = el.dataset.tab;
      if (tab === 'leaderboard') openLeaderboardTab();
      else if (tab === 'profile') openProfileTab();
      else goHomeTab();
      return;
    }
    case 'open-setup':
      sfx.click();
      haptic('light');
      go('setup', { mode: mode === 'ladder' ? 'ladder' : 'sprint' });
      return;
    case 'open-duel':
      sfx.click();
      haptic('light');
      openDuel();
      return;
    case 'pick-diff':
      if (!DIFFS.includes(diff)) return;
      state.lastDifficulty = diff;
      storage.set('mk_difficulty', diff);
      sfx.click();
      haptic('select');
      render();
      return;
    case 'start-solo': {
      const gameMode = mode === 'ladder' ? 'ladder' : 'sprint';
      sfx.click();
      startSolo(gameMode, gameMode === 'ladder' ? 'mixed' : state.lastDifficulty || 'mixed');
      return;
    }
    case 'solo-answer':
      answerSolo(Number(el.dataset.option));
      return;
    case 'solo-next':
      nextSolo();
      return;
    case 'result-again': {
      if (state.starting) return;
      const s = state.result;
      if (!s) {
        goHomeTab();
        return;
      }
      sfx.click();
      startSolo(s.mode === 'ladder' ? 'ladder' : 'sprint', s.mode === 'ladder' ? 'mixed' : s.difficulty || 'mixed');
      return;
    }
    case 'share-result':
      shareResult();
      return;
    case 'go-home':
      sfx.click();
      goHomeTab();
      return;
    case 'lb-mode':
      setLbMode(mode);
      return;
    case 'refresh-lb':
      sfx.click();
      haptic('light');
      loadLeaderboard();
      return;
    case 'lb-play':
      sfx.click();
      if (mode === 'duel') openDuel();
      else go('setup', { mode: mode === 'ladder' ? 'ladder' : 'sprint' });
      return;
    case 'duel-create':
      createDuel();
      return;
    case 'duel-cancel-connect':
      sfx.click();
      cancelDuelConnect();
      return;
    case 'duel-copy-code': {
      const code = duel.room?.code || duel.codeInput;
      if (code) copyText(code, `Код комнаты ${code} скопирован`);
      return;
    }
    case 'duel-copy-link': {
      const code = duel.room?.code;
      if (code) copyText(inviteLink(state.config, code), 'Ссылка-приглашение скопирована');
      return;
    }
    case 'duel-invite':
      shareInvite();
      return;
    case 'duel-ready':
      setDuelReady(el.dataset.value === 'true');
      return;
    case 'duel-leave':
      handleDuelBack();
      return;
    case 'duel-answer':
      answerDuel(Number(el.dataset.option));
      return;
    case 'duel-rematch':
      requestRematch();
      return;
    case 'duel-home':
      leaveRoom('home');
      return;
    default:
  }
}

// --- Слушатели ---------------------------------------------------------------
function onClick(event) {
  const target = event.target instanceof Element ? event.target.closest('[data-action]') : null;
  if (!target) return;
  if (target instanceof HTMLButtonElement && target.disabled) return;
  const action = target.dataset.action;
  if (!action) return;
  handleAction(action, target);
}

function onSubmit(event) {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || form.id !== 'duel-join-form') return;
  event.preventDefault();
  const input = document.getElementById('duel-code-input');
  joinDuel(input ? input.value : duel.codeInput);
}

function onInput(event) {
  const target = event.target;
  if (!(target instanceof HTMLInputElement) || target.id !== 'duel-code-input') return;
  const norm = normalizeCode(target.value);
  if (target.value !== norm) target.value = norm;
  duel.codeInput = norm;
}

function onKeyDown(event) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
  if (document.body.classList.contains('modal-open')) return;
  const target = event.target;
  if (target instanceof HTMLElement && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return;
  const byDigit = { 1: 0, 2: 1, 3: 2, 4: 3 };
  const byLetter = { a: 0, b: 1, c: 2, d: 3 };
  const key = event.key.toLowerCase();
  const option = byDigit[key] ?? byLetter[key];
  if (option === undefined) return;
  if (state.screen === 'solo' && solo.active && !solo.feedback && !solo.submitting) {
    event.preventDefault();
    answerSolo(option);
  } else if (state.screen === 'duel' && duel.room?.status === 'playing') {
    event.preventDefault();
    answerDuel(option);
  }
}

// --- Цикл таймеров и запуск --------------------------------------------------
function frame() {
  if (state.screen === 'solo') tickSolo();
  else if (state.screen === 'duel') tickDuel();
  requestAnimationFrame(frame);
}

function init() {
  initTelegram();
  const tg = getTelegram();
  try {
    tg?.BackButton?.onClick?.(() => handleBack());
  } catch (_) {
    /* старые клиенты без BackButton */
  }
  hooks.render = render;
  hooks.handleBack = handleBack;
  hooks.loadLeaderboard = loadLeaderboard;
  hooks.startSolo = startSolo;
  hooks.openDuel = openDuel;
  document.addEventListener('click', onClick);
  document.addEventListener('submit', onSubmit);
  document.addEventListener('input', onInput);
  document.addEventListener('keydown', onKeyDown);
  requestAnimationFrame(frame);
  bootGame();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();
