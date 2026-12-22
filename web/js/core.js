// Общее состояние приложения, навигация и обновление профиля.
import { api, getTelegram, storage } from './api.js';
import { isSoundOn } from './sound.js';

const DIFFS = ['mixed', 'easy', 'medium', 'hard'];

export const state = {
  screen: 'splash',
  params: {},
  stack: [],
  config: null,
  me: null,
  sound: isSoundOn(),
  bootError: '',
  lastDifficulty: DIFFS.includes(storage.get('mk_difficulty', 'mixed')) ? storage.get('mk_difficulty', 'mixed') : 'mixed',
  lb: { mode: 'sprint', loading: false, error: '', data: null },
  result: null,
  starting: false,
};

/** Колбэки, которые регистрирует app.js (чтобы не плодить циклические импорты). */
export const hooks = {
  render() {},
  handleBack() {},
  startSolo() {},
  openDuel() {},
  loadLeaderboard() {},
};

export function isMainScreen(screen = state.screen) {
  return screen === 'home' || screen === 'leaderboard' || screen === 'profile';
}

export function setScreen(screen, params = {}) {
  state.screen = screen;
  state.params = params || {};
  syncBackButton();
  hooks.render();
}

export function go(screen, params = {}, { replace = false } = {}) {
  if (!replace && state.screen !== 'splash' && state.screen !== screen) {
    state.stack.push({ screen: state.screen, params: state.params });
  }
  state.screen = screen;
  state.params = params || {};
  syncBackButton();
  hooks.render();
  scrollTop();
}

export function goTab(screen, params = {}) {
  state.stack = [];
  state.screen = screen;
  state.params = params || {};
  syncBackButton();
  hooks.render();
  scrollTop();
}

/** Возврат на предыдущий экран из стека (без учёта особых случаев). */
export function backRaw() {
  const prev = state.stack.pop();
  if (!prev) return false;
  state.screen = prev.screen;
  state.params = prev.params || {};
  syncBackButton();
  hooks.render();
  scrollTop();
  return true;
}

export function scrollTop() {
  try {
    window.scrollTo(0, 0);
  } catch (_) {
    /* не критично */
  }
}

/** Показывает нативную кнопку «Назад» Telegram на вложенных экранах. */
export function syncBackButton() {
  try {
    const tg = getTelegram();
    if (!tg?.BackButton) return;
    if (state.screen === 'splash') {
      tg.BackButton.hide();
      return;
    }
    if (isMainScreen() && state.stack.length === 0) tg.BackButton.hide();
    else tg.BackButton.show();
  } catch (_) {
    /* старые клиенты могут не поддерживать BackButton */
  }
}

export async function refreshMe() {
  const data = await api('/api/me');
  if (data?.user) state.me = data.user;
  return state.me;
}

export function meInitials() {
  return state.me?.name || '?';
}
