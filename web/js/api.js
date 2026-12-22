// Работа с Telegram WebApp SDK и HTTP API.
const tg = window.Telegram?.WebApp || null;

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function getTelegram() {
  return tg;
}

export function initTelegram() {
  if (!tg) return;
  try {
    tg.ready();
    tg.expand();
    tg.setHeaderColor?.('#0D0A24');
    tg.setBackgroundColor?.('#0D0A24');
    tg.disableVerticalSwipes?.();
  } catch (_) {
    /* старые версии клиента могут не поддерживать часть методов */
  }
}

export function hasTelegramAuth() {
  return Boolean(tg && tg.initData);
}

export function getInitData() {
  return tg?.initData || '';
}

export function getGuestId() {
  const KEY = 'mk_guest_id';
  try {
    let id = localStorage.getItem(KEY);
    if (!id || !/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
      const raw = (crypto.randomUUID?.() || `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`).replace(/-/g, '');
      id = raw.slice(0, 24);
      localStorage.setItem(KEY, id);
    }
    return id;
  } catch (_) {
    return 'guestlocal0001';
  }
}

export function getStartParam() {
  try {
    const qs = new URLSearchParams(window.location.search);
    const explicit = (qs.get('startapp') || '').trim();
    const room = (qs.get('room') || '').trim();
    if (explicit) return explicit;
    if (room) return `room_${room.toUpperCase()}`;
    const fromTg = (tg?.initDataUnsafe?.start_param || '').trim();
    if (fromTg) return fromTg;
    if (window.location.hash.startsWith('#room_')) return window.location.hash.slice(1).toUpperCase();
    if (window.location.hash.startsWith('#duel')) return 'duel';
    return '';
  } catch (_) {
    return '';
  }
}

export const storage = {
  get(key, fallback = null) {
    try {
      const value = localStorage.getItem(key);
      return value === null ? fallback : value;
    } catch (_) {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (_) {
      /* приватный режим */
    }
  },
};

export async function api(path, { method = 'GET', body, timeoutMs = 15000 } = {}) {
  const headers = { Accept: 'application/json' };
  const initData = getInitData();
  if (initData) {
    headers['X-Telegram-Init-Data'] = initData;
  } else {
    headers['X-Guest-Id'] = getGuestId();
  }
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timer);
    const message = err?.name === 'AbortError' ? 'Сервер не отвечает. Попробуйте ещё раз.' : 'Нет соединения с сервером. Проверьте интернет.';
    throw new ApiError(0, message);
  }
  clearTimeout(timer);

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (_) {
      data = null;
    }
  }
  if (!response.ok) {
    let detail = '';
    if (data && typeof data.detail === 'string') detail = data.detail;
    if (response.status === 401) detail = detail || 'Сессия устарела. Перезапустите приложение.';
    if (response.status === 429) detail = 'Слишком много запросов. Подождите немного.';
    throw new ApiError(response.status, detail || `Ошибка сервера (${response.status})`);
  }
  return data;
}

export function wsUrl() {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/duel`;
}

export function webappLink(config, payload = '') {
  if (config?.webapp_link) {
    return payload ? `${config.webapp_link}?startapp=${encodeURIComponent(payload)}` : config.webapp_link;
  }
  const base = `${window.location.origin}${window.location.pathname}`;
  if (!payload) return base;
  if (payload.startsWith('room_')) return `${base}?room=${encodeURIComponent(payload.slice(5))}`;
  return `${base}?startapp=${encodeURIComponent(payload)}`;
}

export function inviteLink(config, code) {
  if (config?.webapp_link) return `${config.webapp_link}?startapp=room_${code}`;
  return `${window.location.origin}${window.location.pathname}?room=${code}`;
}
