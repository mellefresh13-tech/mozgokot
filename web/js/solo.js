// Одиночные режимы: «Спринт» и «Лестница». Сервер хранит сессию, клиент — таймер и интерфейс.
import { state, go, refreshMe, hooks } from './core.js';
import { api } from './api.js';
import { sfx } from './sound.js';
import { esc, fmtNum, difficultyLabel, haptic, toast, launchConfetti, spinnerHtml } from './ui.js';
import { icon } from './icons.js';

const LETTERS = ['А', 'Б', 'В', 'Г'];
const DIFF_CLASS = { 1: 'easy', 2: 'medium', 3: 'hard' };

export const solo = {
  active: false,
  starting: false,
  game: null,
  limitMs: 20000,
  deadlineLocal: 0,
  feedback: null,
  history: [],
  selected: null,
  submitting: false,
  nextLoading: false,
  timeoutSent: false,
  timeoutRetryAt: 0,
};

export function resetSolo() {
  solo.active = false;
  solo.starting = false;
  solo.game = null;
  solo.limitMs = 20000;
  solo.deadlineLocal = 0;
  solo.feedback = null;
  solo.history = [];
  solo.selected = null;
  solo.submitting = false;
  solo.nextLoading = false;
  solo.timeoutSent = false;
  state.starting = false;
}

function applyQuestion(data) {
  solo.game = data;
  solo.limitMs = Math.max(1, Number(data.time_limit_ms) || 20000);
  const left = Math.max(0, (Number(data.deadline_ms) || 0) - (Number(data.server_now_ms) || 0));
  solo.deadlineLocal = Date.now() + left;
  solo.feedback = null;
  solo.selected = null;
  solo.submitting = false;
  solo.nextLoading = false;
  solo.timeoutSent = false;
  solo.timeoutRetryAt = 0;
}

function remainingMs() {
  return Math.max(0, solo.deadlineLocal - Date.now());
}

export async function startSolo(mode = 'sprint', difficulty = 'mixed') {
  if (solo.starting) return;
  state.starting = true;
  solo.starting = true;
  hooks.render();
  try {
    const data = await api('/api/solo/start', {
      method: 'POST',
      body: { mode, difficulty: mode === 'ladder' ? 'mixed' : difficulty },
    });
    resetSolo();
    solo.active = true;
    solo.history = [];
    applyQuestion(data);
    go('solo', { mode });
    sfx.start();
    haptic('light');
  } catch (err) {
    resetSolo();
    hooks.render();
    toast(err?.message || 'Не удалось начать игру', 'error');
  }
}

export function leaveSolo() {
  resetSolo();
}

async function finishSolo(summary) {
  solo.active = false;
  solo.submitting = false;
  state.result = summary;
  state.resultRound = (state.resultRound || 0) + 1;
  try {
    await refreshMe();
  } catch (_) {
    /* профиль обновится при следующем заходе */
  }
  go('result', { summary });
  const great = summary.ladder_completed || summary.is_new_best || summary.leveled_up || Number(summary.accuracy) >= 70;
  if (great) {
    sfx.win();
    haptic('success');
    launchConfetti({ count: 130 });
  } else if (Number(summary.accuracy) < 40) {
    sfx.lose();
  } else {
    sfx.correct();
  }
  if (summary.leveled_up) setTimeout(() => { try { sfx.levelup(); haptic('success'); } catch (_) {} }, 550);
}

export async function answerSolo(option) {
  const g = solo.game;
  if (!solo.active || !g || solo.submitting || solo.feedback) return;
  if (option === null) {
    if (solo.timeoutSent) return;
    solo.timeoutSent = true;
  } else {
    solo.selected = option;
    haptic('light');
  }
  solo.submitting = true;
  hooks.render();
  try {
    const res = await api(`/api/solo/${encodeURIComponent(g.game_id)}/answer`, {
      method: 'POST',
      body: { index: g.index, option },
      timeoutMs: 12000,
    });
    solo.submitting = false;
    if (res.finished && res.summary) {
      await finishSolo(res.summary);
      return;
    }
    solo.feedback = res;
    solo.history[g.index] = Boolean(res.correct);
    if (res.correct) {
      sfx.correct();
      haptic('success');
    } else {
      sfx.wrong();
      haptic('error');
    }
    hooks.render();
  } catch (err) {
    solo.submitting = false;
    if (option === null) solo.timeoutRetryAt = Date.now() + 1200;
    hooks.render();
    toast(err?.message || 'Не удалось отправить ответ', 'error');
    if (option === null) {
      // Если сеть моргнула на таймауте — попробуем ещё раз, пока вопрос актуален.
      setTimeout(() => {
        if (state.screen === 'solo' && solo.active && !solo.feedback && !solo.submitting && !solo.timeoutSent && remainingMs() <= 0) {
          answerSolo(null);
        }
      }, 1250);
    }
  }
}

export async function nextSolo() {
  const g = solo.game;
  if (!solo.active || !g || !solo.feedback || solo.nextLoading) return;
  solo.nextLoading = true;
  hooks.render();
  try {
    const data = await api(`/api/solo/${encodeURIComponent(g.game_id)}/next`, { method: 'POST' });
    applyQuestion(data);
    hooks.render();
    haptic('light');
  } catch (err) {
    solo.nextLoading = false;
    hooks.render();
    toast(err?.message || 'Не удалось загрузить следующий вопрос', 'error');
  }
}

export function tickSolo() {
  if (state.screen !== 'solo' || !solo.game || solo.feedback) return;
  const rem = remainingMs();
  const ratio = Math.max(0, Math.min(1, rem / solo.limitMs));
  const bar = document.querySelector('[data-solo-timer]');
  if (bar) bar.style.width = `${(ratio * 100).toFixed(2)}%`;
  const txt = document.querySelector('[data-solo-time]');
  if (txt) txt.textContent = `${Math.ceil(rem / 1000)}с`;
  const row = document.querySelector('[data-solo-timer-row]');
  if (row) row.classList.toggle('is-low', rem <= 5000);
  if (rem <= 0 && !solo.timeoutSent && !solo.submitting && Date.now() >= (solo.timeoutRetryAt || 0)) answerSolo(null);
}

function optionClass(i, fb) {
  let cls = 'option';
  if (fb) {
    if (i === fb.correct_index) cls += ' is-correct';
    else if (fb.chosen === i) cls += ' is-wrong';
    else cls += ' is-dim';
  } else if (solo.selected === i) {
    cls += ' is-selected';
  }
  return cls;
}

function optionMark(i, fb) {
  if (!fb) return '';
  if (i === fb.correct_index) return icon('check');
  if (fb.chosen === i) return icon('x');
  return '';
}

function feedbackHtml() {
  const fb = solo.feedback;
  const g = solo.game;
  if (!fb || !g) return '';
  const q = g.question;
  const type = fb.correct ? 'correct' : fb.timed_out ? 'timeout' : 'wrong';
  const icoName = fb.correct ? 'check' : 'x';
  const title = fb.correct
    ? (fb.streak >= 3 ? `Верно! Серия ×${fb.streak}` : 'Верно!')
    : fb.timed_out ? 'Время вышло' : 'Неверно';
  let sub;
  if (fb.correct) {
    sub = fb.mode === 'ladder' ? `Ступень ${g.number} пройдена · всего ${fmtNum(fb.score)} очков` : `Всего ${fmtNum(fb.score)} очков · серия ${fb.streak}`;
  } else if (fb.mode === 'ladder') {
    sub = 'Подъём завершён, но набранные очки остаются с вами.';
  } else {
    sub = fb.timed_out ? 'Не успели — вопрос сгорел. Серия сброшена.' : 'Серия сброшена, но игра продолжается.';
  }
  return `
    <div class="feedback feedback--${type}" role="status">
      <div class="feedback-main">
        <span class="feedback-ico">${icon(icoName)}</span>
        <span class="feedback-info"><strong>${esc(title)}</strong><span>${esc(sub)}</span></span>
        ${fb.correct && fb.points > 0 ? `<span class="feedback-points">+${fmtNum(fb.points)}</span>` : ''}
      </div>
      ${fb.correct ? '' : `<div class="feedback-answer">Правильный ответ: <b>${esc(q.options[fb.correct_index])}</b></div>`}
      <button class="btn btn--primary btn--block" data-action="solo-next" ${solo.nextLoading ? 'disabled' : ''}>
        ${solo.nextLoading ? '<span class="spinner"></span> Загружаем вопрос…' : `Следующий вопрос ${icon('arrow-right')}`}
      </button>
    </div>`;
}

export function renderSolo() {
  const g = solo.game;
  if (!g) {
    return `<div class="screen screen--game">${spinnerHtml('Готовим вопрос…')}</div>`;
  }
  const q = g.question;
  const fb = solo.feedback;
  const rem = fb ? 0 : remainingMs();
  const ratio = fb ? 0 : Math.max(0, Math.min(1, rem / solo.limitMs));
  const pct = (ratio * 100).toFixed(1);
  const low = !fb && rem <= 5000;
  const score = fb ? fb.score : g.score;
  const streak = fb ? fb.streak : g.streak;
  const diffCls = DIFF_CLASS[q.difficulty] || 'medium';

  const dots = Array.from({ length: g.total }, (_, i) => {
    let cls = 'dot';
    if (i < g.index) cls += solo.history[i] === false ? ' is-done is-wrong' : ' is-done';
    else if (i === g.index) {
      if (fb) cls += fb.correct ? ' is-done' : ' is-done is-wrong';
      else cls += ' is-current';
    }
    return `<span class="${cls}"></span>`;
  }).join('');

  const options = q.options.map((text, i) => `
    <button class="${optionClass(i, fb)}" data-action="solo-answer" data-option="${i}" ${fb || solo.submitting ? 'disabled' : ''}>
      <span class="option-letter">${LETTERS[i]}</span>
      <span class="option-text">${esc(text)}</span>
      <span class="option-mark">${optionMark(i, fb)}</span>
    </button>`).join('');

  return `
    <div class="screen screen--game">
      <header class="game-top">
        <button class="icon-btn" data-action="back" aria-label="Выйти из игры">${icon('arrow-left')}</button>
        <div class="game-progress">
          <div class="game-progress-row">
            <span class="game-progress-title">Вопрос <span>${g.number}</span> из ${g.total}</span>
            <span class="game-score">${icon('coins')} ${fmtNum(score)}</span>
          </div>
          <div class="dots" aria-hidden="true">${dots}</div>
        </div>
        <div class="game-streak ${streak > 0 ? 'is-hot' : ''}" title="Серия правильных ответов" aria-label="Серия правильных ответов: ${streak}">
          ${icon('flame')}<span>${streak > 0 ? `×${streak}` : '0'}</span>
        </div>
      </header>

      <div class="timer-row ${low ? 'is-low' : ''}" data-solo-timer-row>
        <div class="timer-bar"><span data-solo-timer style="width:${pct}%"></span></div>
        <span class="timer-text" data-solo-time>${Math.max(0, Math.ceil(rem / 1000))}с</span>
      </div>

      <div class="question-meta">
        <span class="chip chip--${diffCls}">${esc(difficultyLabel(q.difficulty))}</span>
        ${g.mode === 'ladder' ? `<span class="chip chip--gold">${icon('coins', 'icon--sm')} Приз ступени: ${fmtNum(g.prize)}</span>` : ''}
        ${g.mode === 'sprint' && streak >= 2 ? `<span class="chip chip--mint">${icon('flame', 'icon--sm')} Бонус серии +${Math.min(streak, 5) * 10} к ответу</span>` : ''}
      </div>

      <section class="question-card">
        <h2 class="question-text">${esc(q.text)}</h2>
      </section>

      <div class="options" aria-label="Варианты ответа">${options}</div>
      ${solo.submitting && !fb ? `<div class="feedback"><div class="feedback-main"><span class="spinner"></span><span class="feedback-info"><strong>Проверяем ответ…</strong><span>Секундочку</span></span></div></div>` : ''}
      ${feedbackHtml()}
    </div>`;
}
