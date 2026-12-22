// Экраны дуэли 1×1: вход в комнату, лобби, отсчёт, бой и итоги.
import { state } from './core.js';
import { esc, fmtNum, plural, fmtDuration, avatarHtml, viewHeader, spinnerHtml } from './ui.js';
import { icon } from './icons.js';
import { catArt } from './mascot.js';
import { soundButton } from './views.js';

const LETTERS = ['А', 'Б', 'В', 'Г'];
const RING_R = 64;
const RING_C = 2 * Math.PI * RING_R;
const DIFF_CLASS = { 1: 'easy', 2: 'medium', 3: 'hard' };
const DIFF_LABEL = { 1: 'Легко', 2: 'Средне', 3: 'Сложно' };
const OUTCOME_LABEL = { win: 'Победа', loss: 'Поражение', draw: 'Ничья' };
const OUTCOME_ICON = { win: 'crown', loss: 'x', draw: 'users' };

function serverNow(d) {
  return d.serverBaseMs + (Date.now() - d.serverBaseLocal);
}

function roundKey(room) {
  return room?.round ? `${room.round.index}:${room.round.started_at_ms}` : '';
}

function myChoice(d, room) {
  const key = roundKey(room);
  return d.choice && d.choice.roundKey === key ? d.choice.option : null;
}

function findPlayer(room, id) {
  return (room.players || []).find((p) => p.id === id) || null;
}

function connPill(d) {
  const online = d.socket === 'open';
  return `<span class="conn-pill ${online ? '' : 'is-reconnecting'}" role="status">
    <span class="status-dot ${online ? 'status-dot--on' : 'status-dot--warn'}"></span>${online ? 'На связи' : 'Переподключение…'}
  </span>`;
}

function reconnectingBanner() {
  return `<div class="grace-banner" role="status">${icon('wifi-off')}<span>Соединение потеряно. Переподключаемся к комнате — подождите пару секунд…</span></div>`;
}

function errorBox(text) {
  return text ? `<div class="duel-error" role="alert">${icon('info')}<span>${esc(text)}</span></div>` : '';
}

// --- Вход в дуэль -----------------------------------------------------------
export function renderDuelScreen(d) {
  const room = d.room;
  if (!room) {
    if (d.joining) return renderConnecting(d);
    return renderDuelEntry(d);
  }
  if (room.status === 'waiting') return renderLobby(d, room);
  if (room.status === 'countdown') return renderCountdown(d, room);
  if (room.status === 'playing') return renderPlaying(d, room);
  if (room.status === 'finished' && room.result) return renderFinished(d, room);
  return `<div class="screen screen--duel-game">${viewHeader({ title: 'Дуэль 1×1', back: true })}${spinnerHtml('Загружаем комнату…')}</div>`;
}

function renderConnecting() {
  return `
    <div class="screen screen--duel-entry">
      ${viewHeader({ title: 'Дуэль 1×1', back: true })}
      <div class="lb-state">
        ${catArt('neutral')}
        <h3>Подключаемся…</h3>
        <p>Ищем комнату и проверяем соединение. Это займёт мгновение.</p>
        ${spinnerHtml('Соединяемся с сервером')}
        <button class="btn btn--ghost" data-action="duel-cancel-connect">${icon('x')} Отмена</button>
      </div>
    </div>`;
}

function renderDuelEntry(d) {
  const duelCfg = state.config?.duel || {};
  const total = Number(duelCfg.questions) || 7;
  const sec = Math.max(1, Math.round((Number(duelCfg.question_time_ms) || 15000) / 1000));
  return `
    <div class="screen screen--duel-entry">
      ${viewHeader({ title: 'Дуэль 1×1', back: true, right: soundButton() })}

      <section class="duel-hero">
        <div class="duel-hero-art">${catArt('happy')}</div>
        <h1 class="duel-title">Вызовите друга на интеллектуальный поединок!</h1>
        <p class="duel-sub">Создайте комнату и отправьте другу код или ссылку. Оба игрока одновременно отвечают на одни и те же вопросы — побеждает самый точный и быстрый.</p>
      </section>

      ${errorBox(d.error)}

      <button class="btn btn--primary btn--lg btn--block" data-action="duel-create">
        ${icon('users')} Создать комнату
      </button>

      <div class="duel-or">или войти по коду</div>

      <form id="duel-join-form" class="join-form" autocomplete="off" novalidate>
        <input id="duel-code-input" class="code-input" name="code" type="text" value="${esc(d.codeInput || '')}"
          placeholder="КОД" maxlength="6" inputmode="text" autocapitalize="characters" autocomplete="off"
          autocorrect="off" spellcheck="false" aria-label="Шестизначный код комнаты">
        <button type="submit" class="btn btn--mint">${icon('arrow-right')} Войти</button>
      </form>

      <section class="duel-rules">
        <h3>Как проходит дуэль</h3>
        <ul>
          <li>${icon('target')}<span>${total} одинаковых вопросов для обоих игроков.</span></li>
          <li>${icon('clock')}<span>${sec} секунд на ответ. За верный ответ — 100 очков и до 50 за скорость.</span></li>
          <li>${icon('share')}<span>Код комнаты или ссылка-приглашение — друг подключается в один клик.</span></li>
          <li>${icon('refresh')}<span>Равный счёт — ничья. После финала можно взять реванш, если оба согласны.</span></li>
        </ul>
      </section>
    </div>`;
}

// --- Лобби ------------------------------------------------------------------
function lobbyPlayerCard(p, isMe, isHost) {
  const status = !p.connected
    ? `<span class="player-status is-off">${icon('wifi-off', 'icon--sm')} Отключился</span>`
    : p.ready
      ? `<span class="player-status is-ready">${icon('check', 'icon--sm')} Готов</span>`
      : `<span class="player-status">${icon('hourglass', 'icon--sm')} Не готов</span>`;
  return `
    <div class="player-card ${isMe ? 'player-card--me' : ''}">
      ${avatarHtml(p.name, p.color, 'avatar--lg')}
      <span class="player-name">${isHost ? icon('crown') : ''}${esc(p.name)}</span>
      ${isMe ? '<span class="player-you">Вы</span>' : ''}
      ${status}
    </div>`;
}

function renderLobby(d, room) {
  const me = findPlayer(room, room.you_id);
  const other = (room.players || []).find((p) => p.id !== room.you_id) || null;
  const both = Boolean(other);
  const open = d.socket === 'open';

  let hint = '';
  let readyHtml = '';
  if (!both) {
    hint = 'Соперник ещё не присоединился. Отправьте ему ссылку-приглашение или код комнаты.';
    readyHtml = `<button class="btn btn--soft btn--lg btn--block" disabled>${icon('hourglass')} Ждём соперника…</button>`;
  } else if (me?.ready) {
    hint = other.ready
      ? 'Оба игрока готовы — начинаем!'
      : 'Вы готовы. Ждём, пока соперник нажмёт «Я готов».';
    readyHtml = `<button class="btn btn--soft btn--lg btn--block" data-action="duel-ready" data-value="false" ${open ? '' : 'disabled'}>${icon('check')} Я готов · отменить</button>`;
  } else {
    hint = other.ready
      ? 'Соперник уже готов. Нажмите «Я готов», чтобы запустить дуэль!'
      : 'Когда оба нажмут «Я готов», начнётся обратный отсчёт.';
    readyHtml = `<button class="btn btn--primary btn--lg btn--block ${other.ready ? 'btn--pulse' : ''}" data-action="duel-ready" data-value="true" ${open ? '' : 'disabled'}>${icon('swords')} Я готов!</button>`;
  }

  return `
    <div class="screen screen--duel-lobby">
      ${viewHeader({ title: 'Дуэль 1×1', subtitle: 'Лобби комнаты', back: true })}
      <div class="duel-conn-row">${connPill(d)}</div>
      ${open ? '' : reconnectingBanner()}

      <section class="room-card">
        <span class="room-label">Код комнаты</span>
        <div class="room-code"><strong>${esc(room.code)}</strong></div>
        <div class="room-actions">
          <button class="btn btn--mint btn--sm" data-action="duel-invite">${icon('share')} Пригласить</button>
          <button class="btn btn--soft btn--sm" data-action="duel-copy-link">${icon('link')} Ссылка</button>
          <button class="btn btn--ghost btn--sm" data-action="duel-copy-code">${icon('copy')} Код</button>
        </div>
      </section>

      <div class="duel-players duel-players--lobby">
        ${me ? lobbyPlayerCard(me, true, room.you_id === room.host_id) : ''}
        ${other
          ? lobbyPlayerCard(other, false, other.id === room.host_id)
          : `<div class="player-card player-card--empty">
              <span class="player-avatar-empty">${icon('users')}</span>
              <strong>Ждём соперника…</strong>
              <span>Поделитесь кодом или ссылкой</span>
            </div>`}
      </div>

      <div class="duel-ready-zone">
        <p class="duel-hint">${esc(hint)}</p>
        ${readyHtml}
        <button class="btn btn--ghost btn--block" data-action="duel-leave">${icon('exit')} Покинуть комнату</button>
      </div>
    </div>`;
}

// --- Обратный отсчёт --------------------------------------------------------
function renderCountdown(d, room) {
  const me = findPlayer(room, room.you_id);
  const other = (room.players || []).find((p) => p.id !== room.you_id) || null;
  const open = d.socket === 'open';
  const total = Math.max(1, Number(room.countdown_ms) || 3000);
  const rem = Math.max(0, (Number(room.countdown_ends_at_ms) || 0) - serverNow(d));
  const ratio = Math.max(0, Math.min(1, rem / total));
  const offset = RING_C * (1 - ratio);
  const players = [
    me ? { p: me, isMe: true } : null,
    other ? { p: other, isMe: false } : null,
  ].filter(Boolean);
  const playerHtml = (entry) => `
    <div class="cdp">
      ${avatarHtml(entry.p.name, entry.p.color, 'avatar--lg')}
      <span class="cdp-name">${esc(entry.p.name)}</span>
      ${entry.isMe ? '<span class="cdp-you">Вы</span>' : '<span class="cdp-you" style="color:var(--muted)">Соперник</span>'}
    </div>`;
  const [a, b] = players;
  return `
    <div class="screen screen--countdown">
      <header class="duel-game-head">
        <button class="icon-btn" data-action="back" aria-label="Выйти из комнаты">${icon('arrow-left')}</button>
        <span class="duel-game-title">Дуэль 1×1 · обратный отсчёт</span>
        ${connPill(d)}
      </header>
      ${open ? '' : reconnectingBanner()}

      <div class="countdown-stage">
        <div class="countdown-players">
          ${a ? playerHtml(a) : ''}
          <span class="vs-badge">VS</span>
          ${b ? playerHtml(b) : '<div class="cdp"><span class="cdp-name muted">Соперник</span></div>'}
        </div>

        <div class="countdown-ring" aria-live="polite">
          <svg viewBox="0 0 156 156" aria-hidden="true">
            <circle class="ring-bg" cx="78" cy="78" r="${RING_R}"></circle>
            <circle class="ring-fg" data-duel-ring cx="78" cy="78" r="${RING_R}"
              stroke-dasharray="${RING_C.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}"></circle>
          </svg>
          <span class="countdown-num" data-duel-count>${rem > 0 ? Math.max(1, Math.ceil(rem / 1000)) : 'Старт!'}</span>
        </div>

        <h2 class="countdown-title">Приготовьтесь!</h2>
        <p class="countdown-sub">Вопросы одинаковые, время — на скорость. Удачи!</p>
      </div>
    </div>`;
}

// --- Бой --------------------------------------------------------------------
function scoreCard(p, isMe, round) {
  const reveal = round.reveal;
  const res = reveal?.results?.[p.id];
  let stateHtml = '';
  let extraCls = '';
  if (reveal && res) {
    if (res.is_correct) {
      stateHtml = `${icon('check')} Верно +${fmtNum(res.points)}`;
      extraCls = ' is-correct';
    } else if (res.chosen === null || res.chosen === undefined) {
      stateHtml = `${icon('clock')} Без ответа`;
      extraCls = ' is-wrong';
    } else {
      stateHtml = `${icon('x')} Ошибка`;
      extraCls = ' is-wrong';
    }
  } else if (p.answered) {
    stateHtml = `${icon('hourglass')} ${isMe ? 'Ответ принят' : 'Ответил'}`;
  } else if (isMe) {
    stateHtml = `${icon('hourglass')} Ваш ход`;
  } else {
    stateHtml = `${icon('hourglass')} Думает…`;
  }
  const stateCls = reveal ? (res?.is_correct ? ' is-ok' : ' is-bad') : p.answered ? ' is-wait' : '';
  return `
    <div class="duel-player ${isMe ? 'duel-player--me' : ''}${extraCls}">
      <div class="duel-player-top">
        ${avatarHtml(p.name, p.color, 'avatar--sm')}
        <span class="duel-player-info">
          <span class="duel-player-name">${esc(p.name)}</span>
          ${isMe ? '<span class="duel-player-you">Вы</span>' : ''}
        </span>
      </div>
      <span class="duel-player-score">${fmtNum(p.score)}</span>
      <span class="duel-player-state${stateCls}">${stateHtml}</span>
    </div>`;
}

function renderPlaying(d, room) {
  const me = findPlayer(room, room.you_id);
  const other = (room.players || []).find((p) => p.id !== room.you_id) || null;
  const round = room.round;
  const open = d.socket === 'open';
  const head = `
    <header class="duel-game-head">
      <button class="icon-btn" data-action="back" aria-label="Выйти из дуэли">${icon('arrow-left')}</button>
      <span class="duel-game-title">${round ? `Вопрос ${round.number} из ${round.total}` : 'Дуэль 1×1'}</span>
      <span class="duel-code-chip">${esc(room.code)}</span>
    </header>`;

  if (!round || !me) {
    return `
      <div class="screen screen--duel-game">
        ${head}
        ${open ? '' : reconnectingBanner()}
        ${spinnerHtml('Готовим вопрос…')}
      </div>`;
  }

  const reveal = round.reveal;
  const q = round.question;
  const totalMs = Math.max(1, Number(room.question_time_ms) || 15000);
  const rem = reveal ? 0 : Math.max(0, Math.min(totalMs, round.deadline_ms - serverNow(d)));
  const ratio = Math.max(0, Math.min(1, rem / totalMs));
  const low = !reveal && rem <= 5000;
  const chosen = myChoice(d, room);
  const res = reveal?.results?.[me.id];
  const graceSec = Math.max(1, Math.round((Number(state.config?.duel?.grace_ms) || 25000) / 1000));

  const options = q.options.map((text, i) => {
    let cls = 'option';
    let mark = '';
    if (reveal) {
      if (i === reveal.correct_index) {
        cls += ' is-correct';
        mark = icon('check');
      } else if (res?.chosen === i) {
        cls += ' is-wrong';
        mark = icon('x');
      } else {
        cls += ' is-dim';
      }
    } else if (chosen !== null) {
      cls += i === chosen ? ' is-selected' : ' is-dim';
    }
    const disabled = reveal || me.answered || chosen !== null || !open;
    return `
      <button class="${cls}" data-action="duel-answer" data-option="${i}" ${disabled ? 'disabled' : ''}>
        <span class="option-letter">${LETTERS[i]}</span>
        <span class="option-text">${esc(text)}</span>
        <span class="option-mark">${mark}</span>
      </button>`;
  }).join('');

  let banners = '';
  if (!open) banners += reconnectingBanner();
  else if (!reveal && other && !other.connected) {
    banners += `<div class="grace-banner" role="status">${icon('wifi-off')}<span>Соперник потерял соединение. У него есть ${graceSec} ${plural(graceSec, 'секунда', 'секунды', 'секунд')}, чтобы вернуться, иначе победа достанется вам.</span></div>`;
  }

  let revealHtml = '';
  if (reveal) {
    const answer = q.options[reveal.correct_index];
    let tone = 'correct';
    let ico = 'check';
    let title = 'Верно!';
    let sub = '';
    if (res?.is_correct) {
      const secTaken = ((Number(res.elapsed_ms) || 0) / 1000).toFixed(1).replace('.', ',');
      title = `Верно! +${fmtNum(res.points)} ${plural(res.points, 'очко', 'очка', 'очков')}`;
      sub = `Вы ответили за ${secTaken} с. Счёт растёт — так держать!`;
    } else if (res?.chosen === null || res?.chosen === undefined) {
      tone = 'timeout';
      ico = 'clock';
      title = 'Время вышло';
      sub = `Вы не успели ответить. Правильный ответ: ${answer}`;
    } else {
      tone = 'wrong';
      ico = 'x';
      title = 'Неверно';
      sub = `Правильный ответ: ${answer}`;
    }
    revealHtml = `
      <div class="reveal-banner reveal-banner--${tone}" role="status">
        <span class="reveal-ico">${icon(ico)}</span>
        <span class="reveal-info"><strong>${esc(title)}</strong><span>${esc(sub)}</span></span>
      </div>
      <div class="reveal-pending">
        ${reveal.finished
          ? 'Считаем итоги дуэли…'
          : `<span class="spinner" aria-hidden="true"></span><span data-duel-next>Следующий вопрос…</span>`}
      </div>`;
  } else if (me.answered) {
    revealHtml = `<div class="duel-wait-banner" role="status"><span class="spinner" aria-hidden="true"></span>Ответ принят. Ждём ответа соперника…</div>`;
  }

  const diffCls = DIFF_CLASS[q.difficulty] || 'medium';
  return `
    <div class="screen screen--duel-game">
      ${head}
      ${banners}
      <div class="duel-scoreboard">
        ${scoreCard(me, true, round)}
        <span class="duel-vs">VS</span>
        ${other ? scoreCard(other, false, round) : '<div class="duel-player"><span class="duel-player-state">Соперник…</span></div>'}
      </div>

      <div class="timer-row ${low ? 'is-low' : ''}" data-duel-timer-row>
        <div class="timer-bar"><span data-duel-timer style="width:${(ratio * 100).toFixed(1)}%"></span></div>
        <span class="timer-text" data-duel-time>${Math.max(0, Math.ceil(rem / 1000))}с</span>
      </div>

      <div class="question-meta">
        <span class="chip chip--${diffCls}">${esc(DIFF_LABEL[q.difficulty] || 'Вопрос')}</span>
        <span class="chip chip--gold">${icon('coins', 'icon--sm')} До 150 очков за вопрос</span>
      </div>

      <section class="question-card">
        <h2 class="question-text">${esc(q.text)}</h2>
      </section>

      <div class="options duel-options" aria-label="Варианты ответа">${options}</div>
      ${revealHtml}
    </div>`;
}

// --- Итоги дуэли ------------------------------------------------------------
function resultCard(rp, isMe, winnerId) {
  const isWinner = winnerId === rp.id;
  const tags = [
    `<span class="drp-tag ${isWinner ? 'drp-tag--win' : ''}">${icon(OUTCOME_ICON[rp.outcome] || 'medal', 'icon--sm')} ${esc(OUTCOME_LABEL[rp.outcome] || rp.outcome)}</span>`,
    `<span class="drp-tag drp-tag--xp">${icon('sparkles', 'icon--sm')} +${fmtNum(rp.xp_gain)} XP</span>`,
  ];
  if (rp.leveled_up) tags.push(`<span class="drp-tag drp-tag--win">${icon('star', 'icon--sm')} Новый уровень!</span>`);
  return `
    <div class="drp ${isWinner ? 'drp--winner' : ''} ${isMe ? 'drp--me' : ''}">
      <div class="drp-top">
        ${avatarHtml(rp.name, rp.color, 'avatar--sm')}
        <span class="drp-name">${isWinner ? icon('crown') : ''}${esc(rp.name)}${isMe ? ' · вы' : ''}</span>
      </div>
      <span class="drp-score">${fmtNum(rp.score)}</span>
      <span class="drp-meta">${rp.correct} из ${rp.total} ${plural(rp.total, 'ответа', 'ответов', 'ответов')} верно · серия ×${rp.max_streak}</span>
      <div class="drp-tags">${tags.join('')}</div>
    </div>`;
}

function renderFinished(d, room) {
  const result = room.result;
  const rpAll = result.players || [];
  const mine = rpAll.find((p) => p.id === room.you_id) || rpAll[0];
  const otherRp = rpAll.find((p) => p.id !== room.you_id) || null;
  if (!mine) {
    return `<div class="screen screen--duel-result">${viewHeader({ title: 'Дуэль завершена', back: true, right: soundButton() })}${spinnerHtml('Считаем итоги…')}</div>`;
  }
  const outcome = mine.outcome || (result.is_draw ? 'draw' : 'loss');
  const mood = outcome === 'win' ? 'happy' : outcome === 'loss' ? 'sad' : 'neutral';
  const title = outcome === 'win' ? 'Победа!' : outcome === 'loss' ? 'Поражение' : 'Ничья';
  let sub;
  if (outcome === 'win') {
    sub = result.reason === 'forfeit'
      ? 'Соперник не смог продолжить игру — победа ваша!'
      : 'Вы обыграли соперника по очкам. Отличный бой!';
  } else if (outcome === 'loss') {
    sub = result.reason === 'forfeit'
      ? 'Вы вышли из игры или слишком долго не возвращались — победа досталась сопернику.'
      : 'Соперник оказался точнее и быстрее. Возьмите реванш!';
  } else {
    sub = 'Очки сравнялись — достойная ничья!';
  }

  const ordered = mine.outcome === 'win' ? [mine, otherRp].filter(Boolean) : [otherRp, mine].filter(Boolean);
  const myPlayer = findPlayer(room, room.you_id);
  const oppPlayer = (room.players || []).find((p) => p.id !== room.you_id) || null;
  const myRematch = Boolean(myPlayer?.rematch);
  const oppRematch = Boolean(oppPlayer?.rematch);
  const oppConnected = Boolean(oppPlayer && oppPlayer.connected);
  const open = d.socket === 'open';
  const canRematch = open && oppConnected;

  let rematchHint;
  let rematchBtn;
  if (!oppPlayer || !oppConnected) {
    rematchHint = 'Соперник отключился — реванш сейчас недоступен.';
    rematchBtn = `<button class="btn btn--soft btn--lg btn--block" disabled>${icon('refresh')} Реванш недоступен</button>`;
  } else if (myRematch) {
    rematchHint = 'Вы согласились на реванш. Ждём, пока соперник тоже будет готов.';
    rematchBtn = `<button class="btn btn--soft btn--lg btn--block" disabled><span class="spinner"></span> Ждём соперника…</button>`;
  } else {
    rematchHint = oppRematch
      ? 'Соперник уже готов к реваншу — присоединяйтесь!'
      : 'Реванш начнётся, когда оба игрока согласятся.';
    rematchBtn = `<button class="btn btn--primary btn--lg btn--block ${oppRematch ? 'btn--pulse' : ''}" data-action="duel-rematch" ${canRematch ? '' : 'disabled'}>${icon('refresh')} ${oppRematch ? 'Соперник готов — реванш!' : 'Реванш'}</button>`;
  }

  return `
    <div class="screen screen--duel-result">
      ${viewHeader({ title: 'Дуэль завершена', back: true, right: soundButton() })}
      ${open ? '' : reconnectingBanner()}
      <div class="duel-result">
        <div class="duel-result-head">
          <div class="duel-result-art">${catArt(mood)}</div>
          <h1 class="duel-result-title duel-result-title--${outcome}">${title}</h1>
          <p class="duel-result-sub">${esc(sub)}</p>
        </div>

        <div class="duel-result-board">
          ${ordered.map((rp) => resultCard(rp, rp.id === room.you_id, result.winner_id)).join('')}
        </div>

        <p class="duel-hint">${esc(rematchHint)}</p>
        <div class="duel-result-actions">
          ${rematchBtn}
          <button class="btn btn--soft btn--lg btn--block" data-action="duel-home">${icon('home')} На главную</button>
        </div>
        <p class="attribution">Длительность партии: ${esc(fmtDuration(result.duration_ms))}</p>
      </div>
    </div>`;
}
