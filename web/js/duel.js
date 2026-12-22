// Дуэль 1×1: WebSocket-клиент, переподключение, обработка снимков состояния и действия игрока.
import { state, hooks, go, goTab, backRaw, refreshMe } from './core.js';
import { getInitData, getGuestId, wsUrl } from './api.js';
import { sfx } from './sound.js';
import { haptic, toast, openModal, launchConfetti } from './ui.js';

const SESSION_KEY = 'mk_duel_room';
const RING_C = 2 * Math.PI * 64;

export const duel = {
  ws: null,
  // idle | connecting | open | retrying
  socket: 'idle',
  room: null,
  joining: false,
  pendingCreate: false,
  pendingCode: '',
  error: '',
  codeInput: '',
  choice: null,
  serverBaseLocal: 0,
  serverBaseMs: 0,
  reconnectTimer: null,
  tickSec: null,
  qTickSec: null,
  finishedKey: '',
};

export function normalizeCode(value) {
  return String(value ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 6);
}

function savedRoom() {
  try {
    const code = normalizeCode(sessionStorage.getItem(SESSION_KEY) || '');
    return code.length === 6 ? code : '';
  } catch (_) {
    return '';
  }
}

function storeRoom(code) {
  try {
    sessionStorage.setItem(SESSION_KEY, code);
  } catch (_) {
    /* приватный режим */
  }
}

function clearStoredRoom() {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch (_) {
    /* приватный режим */
  }
}

export function savedDuelRoom() {
  return savedRoom();
}

function serverNow() {
  return duel.serverBaseMs + (Date.now() - duel.serverBaseLocal);
}

function findMe(room) {
  return (room?.players || []).find((p) => p.id === room.you_id) || null;
}

function clearReconnectTimer() {
  if (duel.reconnectTimer) {
    clearTimeout(duel.reconnectTimer);
    duel.reconnectTimer = null;
  }
}

/** Закрывает текущий сокет; его обработчики перестают что-либо делать, т.к. duel.ws уже другой. */
function dropSocket(delayClose = 0) {
  const ws = duel.ws;
  duel.ws = null;
  if (!ws) return;
  const close = () => {
    try {
      ws.close();
    } catch (_) {
      /* уже закрыт */
    }
  };
  if (delayClose > 0) setTimeout(close, delayClose);
  else close();
}

function abortConnection() {
  clearReconnectTimer();
  dropSocket();
  duel.socket = 'idle';
}

function socketOpen() {
  return Boolean(duel.ws && duel.ws.readyState === 1 && duel.socket === 'open');
}

function scheduleReconnect() {
  if (duel.reconnectTimer) return;
  duel.reconnectTimer = setTimeout(() => {
    duel.reconnectTimer = null;
    if (!duel.room || state.screen !== 'duel') return;
    connectSocket({ roomCode: duel.room.code }, { silent: true });
  }, 750);
}

function connectSocket(payload, { silent = false } = {}) {
  clearReconnectTimer();
  dropSocket();
  let ws;
  try {
    ws = new WebSocket(wsUrl());
  } catch (_) {
    duel.socket = 'idle';
    if (duel.room) {
      duel.socket = 'retrying';
      scheduleReconnect();
    } else {
      duel.joining = false;
      duel.error = 'Не удалось подключиться к серверу дуэлей. Проверьте соединение и попробуйте ещё раз.';
    }
    hooks.render();
    return;
  }
  duel.ws = ws;
  duel.socket = 'connecting';
  if (!silent) hooks.render();

  let helloTimer = null;
  const clearHelloTimer = () => {
    if (helloTimer) {
      clearTimeout(helloTimer);
      helloTimer = null;
    }
  };

  ws.onopen = () => {
    if (duel.ws !== ws) return;
    const hello = { type: 'hello', guestId: getGuestId(), ...payload };
    const initData = getInitData();
    if (initData) hello.initData = initData;
    helloTimer = setTimeout(() => {
      if (duel.ws === ws) {
        try {
          ws.close();
        } catch (_) {
          /* уже закрыт */
        }
      }
    }, 12000);
    try {
      ws.send(JSON.stringify(hello));
    } catch (_) {
      try {
        ws.close();
      } catch (__) {
        /* уже закрыт */
      }
    }
  };

  ws.onmessage = (event) => {
    if (duel.ws !== ws) return;
    let data;
    try {
      data = JSON.parse(event.data);
    } catch (_) {
      return;
    }
    if (!data || typeof data !== 'object') return;
    if (data.type === 'state') {
      clearHelloTimer();
      applyState(data);
    } else if (data.type === 'error') {
      clearHelloTimer();
      handleServerError(data);
    }
  };

  ws.onclose = () => {
    clearHelloTimer();
    if (duel.ws !== ws) return;
    duel.ws = null;
    if (duel.room) {
      // Игрок остался в комнате — сервер даёт время на переподключение.
      duel.socket = 'retrying';
      hooks.render();
      scheduleReconnect();
      return;
    }
    duel.socket = 'idle';
    if (duel.joining) {
      duel.joining = false;
      if (!duel.error) duel.error = 'Не удалось подключиться к серверу дуэлей. Проверьте соединение и попробуйте ещё раз.';
      hooks.render();
    }
  };

  ws.onerror = () => {
    /* после ошибки браузер пришлёт close */
  };
}

function handleServerError(data) {
  const message = String(data.message || 'Не удалось выполнить действие в дуэли.');
  const wasInRoom = Boolean(duel.room);
  const code = duel.room?.code || duel.pendingCode || duel.codeInput;
  clearReconnectTimer();
  dropSocket(0);
  duel.room = null;
  duel.choice = null;
  duel.joining = false;
  duel.socket = 'idle';
  duel.error = message;
  duel.pendingCode = '';
  duel.finishedKey = '';
  duel.codeInput = code || '';
  clearStoredRoom();
  if (state.screen !== 'duel') go('duel', { code: duel.codeInput });
  else hooks.render();
  if (wasInRoom) toast(message, 'error');
}

function refreshMeQuietly() {
  refreshMe()
    .then(() => {
      if (['home', 'profile'].includes(state.screen)) hooks.render();
    })
    .catch(() => {
      /* профиль обновится при следующем заходе */
    });
}

function applyState(data) {
  const prev = duel.room;
  const first = !prev;
  duel.room = data;
  duel.socket = 'open';
  duel.joining = false;
  duel.pendingCode = '';
  duel.error = '';
  duel.serverBaseLocal = Date.now();
  duel.serverBaseMs = Number(data.server_now_ms) || Date.now();

  const rkey = data.round ? `${data.round.index}:${data.round.started_at_ms}` : '';
  if (data.status !== 'playing' || (duel.choice && duel.choice.roundKey !== rkey)) duel.choice = null;
  if (data.status === 'playing' && rkey !== duel.lastRoundKey) {
    duel.lastRoundKey = rkey;
    duel.qTickSec = null;
  }
  if (data.status === 'countdown') duel.tickSec = null;
  if (data.status === 'waiting' || data.status === 'countdown') duel.finishedKey = '';

  if (data.status === 'waiting' || data.status === 'countdown' || data.status === 'playing') storeRoom(data.code);
  else if (data.status === 'finished') clearStoredRoom();

  if (state.screen !== 'duel') go('duel', { code: data.code || '' });
  else hooks.render();

  sideEffects(prev, data, first);
}

function sideEffects(prev, next, first) {
  const myId = next.you_id;

  if (prev) {
    // Начало нового обратного отсчёта (первый старт или реванш).
    if (next.status === 'countdown' && prev.status !== 'countdown') {
      sfx.start();
      haptic('light');
    }
    // Раскрытие ответа в том же раунде.
    const pr = prev.round;
    const nr = next.round;
    const sameRound = Boolean(pr && nr && pr.index === nr.index && pr.started_at_ms === nr.started_at_ms);
    if (sameRound && nr.reveal && !pr.reveal) {
      const res = nr.reveal.results?.[myId];
      if (res?.is_correct) {
        sfx.correct();
        haptic('success');
      } else {
        sfx.wrong();
        haptic('error');
      }
    }
  }

  if (next.status === 'finished' && next.result) {
    const wins = next.result.winner_id || 'draw';
    const fkey = `${next.code}:${next.result.reason}:${next.result.duration_ms}:${wins}:${next.players.map((p) => p.score).join('-')}`;
    if (duel.finishedKey !== fkey) {
      duel.finishedKey = fkey;
      const rp = next.result.players.find((p) => p.id === myId);
      if (!first) {
        if (rp?.outcome === 'win') {
          sfx.win();
          haptic('success');
          launchConfetti({ count: 120 });
        } else if (rp?.outcome === 'loss') {
          sfx.lose();
          haptic('error');
        } else {
          sfx.click();
          haptic('light');
        }
      }
      // Рейтинг и профиль изменились после записи результата.
      if (state.lb) state.lb.data = null;
      refreshMeQuietly();
    }
  }
}

// --- Публичные действия ------------------------------------------------------
export function openDuel({ code = '' } = {}) {
  const norm = normalizeCode(code);
  if (state.screen !== 'duel') go('duel', { code: norm });
  else state.params = { code: norm };

  if (duel.room) {
    hooks.render();
    return;
  }
  if (duel.joining) {
    hooks.render();
    return;
  }
  duel.error = '';
  duel.codeInput = norm;
  hooks.render();
  if (norm.length === 6) joinDuel(norm);
}

export function createDuel() {
  if (duel.joining) return;
  clearReconnectTimer();
  duel.error = '';
  duel.joining = true;
  duel.pendingCreate = true;
  duel.pendingCode = '';
  duel.codeInput = '';
  sfx.click();
  connectSocket({ create: true });
}

export function joinDuel(rawCode) {
  const code = normalizeCode(rawCode ?? duel.codeInput);
  duel.codeInput = code;
  if (code.length !== 6) {
    duel.error = 'Введите шестизначный код комнаты — он указан в приглашении друга.';
    hooks.render();
    return;
  }
  if (duel.joining) return;
  duel.error = '';
  duel.joining = true;
  duel.pendingCreate = false;
  duel.pendingCode = code;
  sfx.click();
  connectSocket({ roomCode: code });
}

export function cancelDuelConnect() {
  abortConnection();
  duel.joining = false;
  duel.pendingCode = '';
  duel.error = '';
  hooks.render();
}

export function answerDuel(option) {
  const room = duel.room;
  if (!room || room.status !== 'playing') return;
  const round = room.round;
  if (!round || round.reveal || duel.choice) return;
  if (!Number.isInteger(option) || option < 0 || option > 3) return;
  const me = findMe(room);
  if (!me || me.answered) return;
  if (round.deadline_ms - serverNow() <= 0) return;
  const ws = duel.ws;
  if (!socketOpen() || !ws) {
    toast('Соединение потеряно. Переподключаемся…', 'error');
    return;
  }
  const roundKey = `${round.index}:${round.started_at_ms}`;
  duel.choice = { roundKey, option };
  try {
    ws.send(JSON.stringify({ type: 'answer', option }));
  } catch (_) {
    duel.choice = null;
    toast('Не удалось отправить ответ. Попробуйте ещё раз.', 'error');
    hooks.render();
    return;
  }
  sfx.select();
  haptic('light');
  hooks.render();
}

export function setDuelReady(value) {
  const room = duel.room;
  if (!room || room.status !== 'waiting' || (room.players || []).length < 2) return;
  const me = findMe(room);
  const ws = duel.ws;
  if (!me) return;
  if (!socketOpen() || !ws) {
    toast('Соединение потеряно. Переподключаемся…', 'error');
    return;
  }
  const target = Boolean(value);
  const prevReady = me.ready;
  me.ready = target; // оптимистично; следующий снимок состояния всё подтвердит
  try {
    ws.send(JSON.stringify({ type: 'ready', value: target }));
  } catch (_) {
    me.ready = prevReady;
    toast('Не удалось отправить готовность. Попробуйте ещё раз.', 'error');
    hooks.render();
    return;
  }
  sfx.click();
  haptic('light');
  hooks.render();
}

export function requestRematch() {
  const room = duel.room;
  if (!room || room.status !== 'finished' || !room.result) return;
  const me = findMe(room);
  const other = (room.players || []).find((p) => p.id !== room.you_id);
  const ws = duel.ws;
  if (!me || me.rematch) return;
  if (!other?.connected) {
    toast('Соперник отключился — реванш сейчас недоступен.', 'info');
    return;
  }
  if (!socketOpen() || !ws) {
    toast('Соединение потеряно. Переподключаемся…', 'error');
    return;
  }
  me.rematch = true;
  try {
    ws.send(JSON.stringify({ type: 'rematch' }));
  } catch (_) {
    me.rematch = false;
    toast('Не удалось предложить реванш. Попробуйте ещё раз.', 'error');
    hooks.render();
    return;
  }
  sfx.click();
  haptic('light');
  hooks.render();
}

/** Выход из комнаты. to = 'entry' — остаться на экране дуэли, 'home' — на главную. */
export function leaveRoom(to = 'entry') {
  const room = duel.room;
  const ws = duel.ws;
  const wasPlaying = room?.status === 'playing';
  clearReconnectTimer();
  if (ws && ws.readyState === 1) {
    try {
      ws.send(JSON.stringify({ type: 'leave' }));
    } catch (_) {
      /* сокет уже недоступен */
    }
  }
  dropSocket(150);
  duel.socket = 'idle';
  duel.joining = false;
  duel.pendingCode = '';
  duel.choice = null;
  duel.error = '';
  duel.room = null;
  duel.finishedKey = '';
  duel.lastRoundKey = '';
  clearStoredRoom();
  sfx.click();
  if (to === 'home') goTab('home');
  else hooks.render();
  if (wasPlaying) {
    // Сервер запишет поражение и обновит профиль чуть позже.
    setTimeout(() => {
      refreshMe()
        .then(() => {
          if (['home', 'profile'].includes(state.screen)) hooks.render();
        })
        .catch(() => {});
    }, 700);
  }
}

export function handleDuelBack() {
  const room = duel.room;
  if (!room) {
    if (duel.joining) {
      cancelDuelConnect();
      return;
    }
    if (!backRaw()) goTab('home');
    return;
  }
  if (room.status === 'finished') {
    leaveRoom('home');
    return;
  }
  if (room.status === 'playing') {
    openModal({
      iconName: 'exit',
      danger: true,
      title: 'Сдаться и выйти?',
      text: 'Выход во время дуэли засчитается как поражение, а соперник получит победу.',
      confirmText: 'Выйти из дуэли',
      cancelText: 'Продолжить бой',
      onConfirm: () => leaveRoom('home'),
    });
    return;
  }
  openModal({
    iconName: 'exit',
    danger: true,
    title: 'Покинуть комнату?',
    text: 'Вы выйдете из лобби. Соперник останется в комнате и сможет позвать кого-то ещё.',
    confirmText: 'Покинуть',
    cancelText: 'Остаться',
    onConfirm: () => leaveRoom('entry'),
  });
}

// --- Покадровое обновление таймеров ------------------------------------------
export function tickDuel() {
  const room = duel.room;
  if (!room) return;
  const now = serverNow();

  if (room.status === 'countdown') {
    const total = Math.max(1, Number(room.countdown_ms) || 3000);
    const rem = Math.max(0, (Number(room.countdown_ends_at_ms) || now) - now);
    const ratio = Math.max(0, Math.min(1, rem / total));
    const ring = document.querySelector('[data-duel-ring]');
    if (ring) ring.style.strokeDashoffset = (RING_C * (1 - ratio)).toFixed(2);
    const num = document.querySelector('[data-duel-count]');
    if (num) {
      const text = rem > 0 ? String(Math.max(1, Math.ceil(rem / 1000))) : 'Старт!';
      if (num.textContent !== text) num.textContent = text;
      num.classList.toggle('is-go', rem <= 0);
    }
    const sec = Math.ceil(rem / 1000);
    if (sec !== duel.tickSec) {
      duel.tickSec = sec;
      if (rem > 0 && sec >= 1 && sec <= 3) sfx.tick();
    }
    return;
  }

  const round = room.round;
  if (!round || room.status !== 'playing') return;

  if (!round.reveal) {
    const total = Math.max(1, Number(room.question_time_ms) || 15000);
    const rem = Math.max(0, Math.min(total, round.deadline_ms - now));
    const ratio = Math.max(0, Math.min(1, rem / total));
    const bar = document.querySelector('[data-duel-timer]');
    if (bar) bar.style.width = `${(ratio * 100).toFixed(1)}%`;
    const txt = document.querySelector('[data-duel-time]');
    if (txt) {
      const label = `${Math.max(0, Math.ceil(rem / 1000))}с`;
      if (txt.textContent !== label) txt.textContent = label;
    }
    const row = document.querySelector('[data-duel-timer-row]');
    if (row) row.classList.toggle('is-low', rem <= 5000 && rem > 0);
    const sec = Math.ceil(rem / 1000);
    if (sec !== duel.qTickSec) {
      duel.qTickSec = sec;
      if (rem > 0 && sec >= 1 && sec <= 3) sfx.tick();
    }
    return;
  }

  const nextEl = document.querySelector('[data-duel-next]');
  if (!nextEl) return;
  const next = Number(round.reveal.next_at_ms) || 0;
  let text = 'Следующий вопрос…';
  if (next) {
    const rem = Math.max(0, next - now);
    if (rem > 0) text = `Следующий вопрос через ${Math.ceil(rem / 1000)} с`;
  }
  if (nextEl.textContent !== text) nextEl.textContent = text;
}
