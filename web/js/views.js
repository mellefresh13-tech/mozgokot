// Шаблоны экранов: загрузка, главная, настройка режима, результат, рейтинг, профиль, меню.
import { state } from './core.js';
import {
  esc,
  fmtNum,
  plural,
  fmtDuration,
  fmtDate,
  avatarHtml,
  viewHeader,
  spinnerHtml,
} from './ui.js';
import { icon } from './icons.js';
import { catMark, catArt } from './mascot.js';

export const LADDER_PRIZES = [100, 200, 300, 500, 1000, 2000, 4000, 8000, 16000, 32000];
const DIFF_LABEL = { mixed: 'Микс', easy: 'Легко', medium: 'Средне', hard: 'Сложно', ladder: 'Ступени' };
const DIFF_META = {
  mixed: { title: 'Микс', sub: '4 лёгких · 4 средних · 2 сложных' },
  easy: { title: 'Легко', sub: 'Разминка для мозга' },
  medium: { title: 'Средне', sub: 'Золотая середина' },
  hard: { title: 'Сложно', sub: 'Только для знатоков' },
};
const LB_MODES = [
  { id: 'sprint', label: 'Спринт', icon: 'bolt', unit: 'очков' },
  { id: 'ladder', label: 'Лестница', icon: 'stairs', unit: 'очков' },
  { id: 'duel', label: 'Дуэль', icon: 'swords', unit: 'побед' },
];

function greetingName(me) {
  const full = String(me?.name || 'друг').trim() || 'друг';
  const parts = full.split(/\s+/);
  if (parts.length > 1 && parts[0] === 'Гость') return full;
  const first = parts[0];
  return first.length > 16 ? `${first.slice(0, 14)}…` : first;
}

export function soundButton() {
  return `<button class="icon-btn ${state.sound ? '' : 'is-off'}" data-action="sound-toggle" aria-label="${state.sound ? 'Выключить звук' : 'Включить звук'}">${icon(state.sound ? 'volume' : 'volume-x')}</button>`;
}

function attribution() {
  const count = state.config?.question_count;
  return `<p class="attribution">Вопросы: <a href="https://github.com/VladDyshlyuk/wwbm-ru-API" target="_blank" rel="noopener noreferrer">WWBM RU API</a> (MIT)${count ? ` · ${fmtNum(count)} вопросов` : ''}</p>`;
}

// --- Загрузка ---------------------------------------------------------------
export function renderSplash() {
  if (state.bootError) {
    return `
      <div class="screen screen--splash">
        <div class="splash-inner">
          <div class="splash-logo">${catMark()}</div>
          <h1 class="splash-title">МозгоКот</h1>
          <p class="splash-tag">Викторина на эрудицию</p>
          <div class="splash-error">
            <p>${esc(state.bootError)}</p>
            <button class="btn btn--soft" data-action="retry-boot">${icon('refresh')} Повторить</button>
          </div>
        </div>
      </div>`;
  }
  return `
    <div class="screen screen--splash">
      <div class="splash-inner">
        <div class="splash-logo">${catMark()}</div>
        <h1 class="splash-title">МозгоКот</h1>
        <p class="splash-tag">Викторина на эрудицию</p>
        ${spinnerHtml('Загружаем вопросы…')}
      </div>
    </div>`;
}

// --- Главная ----------------------------------------------------------------
export function renderHome() {
  const me = state.me || {};
  const stats = me.stats || {};
  const level = Number(me.level) || 1;
  const progress = Math.round((Number(me.xp_progress) || 0) * 100);
  return `
    <div class="screen screen--with-tabs screen--home">
      <header class="home-top">
        <div class="brand">
          ${catMark()}
          <div class="brand-text">
            <span class="brand-name">МозгоКот</span>
            <span class="brand-sub">викторина на эрудицию</span>
          </div>
        </div>
        <div class="home-top-actions">
          ${soundButton()}
          <button class="avatar-btn" data-action="tab" data-tab="profile" aria-label="Открыть профиль">
            ${avatarHtml(me.name, me.color)}
          </button>
        </div>
      </header>

      <section class="hero">
        <div class="hero-copy">
          <p class="hero-hi">Привет, ${esc(greetingName(me))}!</p>
          <h1 class="hero-title">Готовы размять <span>мозги?</span></h1>
          <p class="hero-text">${state.config?.question_count ? `${fmtNum(state.config.question_count)} вопросов` : 'Тысячи вопросов'} ждут вашего хода. Выбирайте режим и вперёд!</p>
          <div class="hero-level">
            <span class="level-chip">${icon('star')} Уровень ${level}</span>
            <div class="xp-mini">
              <div class="xp-bar"><span style="width:${progress}%"></span></div>
              <span class="xp-mini-text">${fmtNum(me.xp_into_level)} / ${fmtNum(me.xp_for_level)} XP до следующего уровня</span>
            </div>
          </div>
        </div>
        <div class="hero-art">
          ${catArt('happy')}
          <span class="hero-bubble">Мяу! Погнали?</span>
        </div>
      </section>

      <section class="modes">
        <h2 class="section-title">Выберите режим</h2>
        <button class="mode-card mode-card--sprint" data-action="open-setup" data-mode="sprint">
          <span class="mode-deco"></span>
          <span class="mode-ico">${icon('bolt')}</span>
          <span class="mode-info"><strong>Спринт</strong><em>10 вопросов · 20 секунд на ответ</em></span>
          <span class="mode-go">${icon('chevron-right')}</span>
        </button>
        <button class="mode-card mode-card--ladder" data-action="open-setup" data-mode="ladder">
          <span class="mode-deco"></span>
          <span class="mode-ico">${icon('stairs')}</span>
          <span class="mode-info"><strong>Лестница</strong><em>10 ступеней · приз до&nbsp;32&nbsp;000</em></span>
          <span class="mode-go">${icon('chevron-right')}</span>
        </button>
        <button class="mode-card mode-card--duel" data-action="open-duel">
          <span class="mode-deco"></span>
          <span class="mode-ico">${icon('swords')}</span>
          <span class="mode-info"><strong>Дуэль 1×1</strong><em>7 вопросов · поединок с другом</em></span>
          <span class="mode-go">${icon('chevron-right')}</span>
        </button>
      </section>

      <section class="home-quick">
        <button class="quick-card" data-action="tab" data-tab="leaderboard">
          <span class="quick-ico">${icon('trophy')}</span>
          <span class="quick-info"><strong>Рейтинг</strong><span>Лучшие знатоки</span></span>
        </button>
        <button class="quick-card" data-action="tab" data-tab="profile">
          <span class="quick-ico">${icon('user')}</span>
          <span class="quick-info"><strong>Профиль</strong><span>${fmtNum(stats.games_played)} ${plural(stats.games_played || 0, 'партия', 'партии', 'партий')} · ${fmtNum(me.xp)} XP</span></span>
        </button>
      </section>

      ${attribution()}
    </div>`;
}

// --- Настройка режима -------------------------------------------------------
export function renderSetup() {
  const mode = state.params.mode === 'ladder' ? 'ladder' : 'sprint';
  const startBtn = (label) => `
    <button class="btn btn--primary btn--lg btn--block" data-action="start-solo" data-mode="${mode}" ${state.starting ? 'disabled' : ''}>
      ${state.starting ? '<span class="spinner"></span> Запускаем…' : `${icon('play')} ${label}`}
    </button>`;

  if (mode === 'ladder') {
    const prizes = LADDER_PRIZES.map((value, i) => ({ value, step: i + 1 })).reverse();
    return `
      <div class="screen screen--setup">
        ${viewHeader({ title: 'Лестница', back: true, right: soundButton() })}
        <section class="setup-hero setup-hero--ladder">
          <span class="setup-hero-icon">${icon('stairs')}</span>
          <h2 class="setup-hero-title">Лестница знаний</h2>
          <p class="setup-hero-text">10 вопросов всё сложнее: от разминки до задач для эрудитов. Каждый верный ответ поднимает приз, но одна ошибка или таймаут завершают подъём.</p>
          <div class="rule-chips">
            <span class="rule-chip">${icon('stairs')}10 ступеней</span>
            <span class="rule-chip">${icon('clock')}30 секунд</span>
            <span class="rule-chip">${icon('coins')}до 32 000 очков</span>
          </div>
        </section>

        <section class="setup-block">
          <h2 class="section-title">Призы за ступени <small>снизу вверх</small></h2>
          <div class="prize-preview">
            ${prizes.map((p) => `
              <div class="prize-row ${p.step === 10 ? 'is-top' : ''}">
                <span class="prize-step">${p.step}</span>
                <span class="prize-value">${fmtNum(p.value)}</span>
                <span class="prize-dots"></span>
                ${p.step === 10 ? `<span class="chip chip--gold">${icon('crown', 'icon--sm')} Джекпот</span>` : ''}
              </div>`).join('')}
            <div class="prize-row is-danger">
              <span class="prize-step">${icon('x', 'icon--sm')}</span>
              <span class="prize-value">Ошибка или таймаут — подъём завершён, набранные очки остаются с вами</span>
            </div>
          </div>
        </section>

        <div class="setup-note">${icon('info')}<span>Сложность вопросов растёт с каждой ступенью: 4 лёгких, 4 средних и 2 сложных. На прохождение даётся 30 секунд на вопрос.</span></div>
        <div class="setup-start">${startBtn('Начать восхождение')}</div>
      </div>`;
  }

  const diff = state.lastDifficulty || 'mixed';
  return `
    <div class="screen screen--setup">
      ${viewHeader({ title: 'Спринт', back: true, right: soundButton() })}
      <section class="setup-hero setup-hero--sprint">
        <span class="setup-hero-icon">${icon('bolt')}</span>
        <h2 class="setup-hero-title">Спринт</h2>
        <p class="setup-hero-text">10 вопросов, 20 секунд на каждый. Отвечайте быстро и точно: скорость и серия правильных ответов приносят дополнительные очки.</p>
        <div class="rule-chips">
          <span class="rule-chip">${icon('bolt')}10 вопросов</span>
          <span class="rule-chip">${icon('clock')}20 секунд</span>
          <span class="rule-chip">${icon('flame')}бонус за серию</span>
        </div>
      </section>

      <section class="setup-block">
        <h2 class="section-title">Сложность</h2>
        <div class="diff-grid">
          ${Object.entries(DIFF_META).map(([id, meta]) => `
            <button class="diff-option ${diff === id ? 'is-active' : ''}" data-action="pick-diff" data-diff="${id}" aria-pressed="${diff === id}">
              <span class="diff-check">${icon('check')}</span>
              <strong>${meta.title}</strong>
              <span>${meta.sub}</span>
            </button>`).join('')}
        </div>
      </section>

      <div class="setup-note">${icon('info')}<span>За верный ответ — 100 очков, до 50 за скорость и до 50 за серию из 5+ правильных подряд. Ошибка не останавливает спринт: просто теряется серия.</span></div>
      <div class="setup-start">${startBtn('Начать спринт')}</div>
    </div>`;
}

// --- Результат одиночной игры -------------------------------------------------
export function renderResult() {
  const s = state.result;
  if (!s) return renderSplash();
  const isLadder = s.mode === 'ladder';
  const mood = s.ladder_completed || s.is_new_best || s.leveled_up || Number(s.accuracy) >= 60 ? 'happy' : Number(s.accuracy) >= 30 ? 'neutral' : 'sad';
  const kicker = isLadder ? `Лестница · ступени` : `Спринт · ${DIFF_LABEL[s.difficulty] || 'Микс'}`;
  const badges = [];
  if (s.ladder_completed) badges.push(`<span class="badge badge--gold">${icon('crown')} Лестница покорена</span>`);
  if (s.is_new_best) badges.push(`<span class="badge badge--gold">${icon('star')} Новый рекорд</span>`);
  if (s.leveled_up) badges.push(`<span class="badge badge--mint">${icon('sparkles')} Новый уровень: ${s.level}</span>`);
  if (s.first_at_mode) badges.push(`<span class="badge badge--violet">${icon('paw')} Первая игра в режиме</span>`);

  const stats = isLadder
    ? [
        { ico: 'target', tone: '', value: `${s.correct} из ${s.total}`, label: 'Верных ответов' },
        { ico: 'eye', tone: 'stat-ico--mint', value: `${s.accuracy}%`, label: 'Точность' },
        { ico: 'stairs', tone: 'stat-ico--violet', value: `${s.steps_passed ?? s.correct} из ${s.steps_total ?? 10}`, label: 'Ступеней пройдено' },
        { ico: 'flame', tone: 'stat-ico--coral', value: `×${s.max_streak}`, label: 'Лучшая серия' },
      ]
    : [
        { ico: 'target', tone: '', value: `${s.correct} из ${s.total}`, label: 'Верных ответов' },
        { ico: 'eye', tone: 'stat-ico--mint', value: `${s.accuracy}%`, label: 'Точность' },
        { ico: 'flame', tone: 'stat-ico--violet', value: `×${s.max_streak}`, label: 'Лучшая серия' },
        { ico: 'clock', tone: 'stat-ico--coral', value: fmtDuration(s.duration_ms), label: 'Время партии' },
      ];

  const progress = Math.round((Number(s.xp_progress) || 0) * 100);
  const left = Math.max(0, (Number(s.xp_for_level) || 0) - (Number(s.xp_into_level) || 0));
  return `
    <div class="screen screen--result">
      <div class="result-top">
        <span class="result-kicker">${esc(kicker)}</span>
        <h1 class="result-title">${esc(s.title || 'Отличная игра!')}</h1>
      </div>
      <div class="result-art">${catArt(mood)}</div>

      <section class="result-score-card">
        <span class="result-score-label">Ваш результат</span>
        <div class="result-score">${fmtNum(s.score)} <small>очков</small></div>
        ${badges.length ? `<div class="result-badges">${badges.join('')}</div>` : ''}
      </section>

      <div class="result-stats">
        ${stats.map((st) => `
          <div class="stat-card">
            <span class="stat-ico ${st.tone}">${icon(st.ico)}</span>
            <span class="stat-info"><span class="stat-value">${esc(st.value)}</span><span class="stat-label">${esc(st.label)}</span></span>
          </div>`).join('')}
      </div>

      <div class="xp-card">
        <div class="xp-card-top"><span>Уровень ${s.level}</span><span>+${fmtNum(s.xp_gain)} XP</span></div>
        <div class="xp-bar"><span style="width:${progress}%"></span></div>
        <div class="xp-card-sub">${fmtNum(s.xp)} XP всего · ещё ${fmtNum(left)} XP до уровня ${Number(s.level) + 1}</div>
      </div>

      <div class="result-actions">
        <button class="btn btn--primary btn--lg btn--block" data-action="result-again" ${state.starting ? 'disabled' : ''}>${state.starting ? '<span class="spinner"></span> Запускаем…' : `${icon('refresh')} Играть ещё`}</button>
        <div class="result-actions-row">
          <button class="btn btn--soft" data-action="share-result">${icon('share')} Поделиться</button>
          <button class="btn btn--ghost" data-action="go-home">${icon('home')} На главную</button>
        </div>
      </div>
    </div>`;
}

// --- Рейтинг ------------------------------------------------------------------
export function renderLeaderboard() {
  const lb = state.lb;
  const modeMeta = LB_MODES.find((m) => m.id === lb.mode) || LB_MODES[0];
  const gamesWord = (n) => plural(n, 'партия', 'партии', 'партий');
  let body = '';

  if (lb.loading && !lb.data) {
    body = `<div class="lb-state">${spinnerHtml('Считаем рейтинг…')}</div>`;
  } else if (lb.error && !lb.data) {
    body = `
      <div class="lb-state">
        ${catArt('sad')}
        <h3>Не удалось загрузить рейтинг</h3>
        <p>${esc(lb.error)}</p>
        <button class="btn btn--soft" data-action="refresh-lb">${icon('refresh')} Попробовать снова</button>
      </div>`;
  } else if (lb.data) {
    const entries = lb.data.entries || [];
    const me = lb.data.me;
    if (!entries.length) {
      const playLabel = lb.mode === 'duel' ? 'Начать дуэль' : 'Сыграть партию';
      body = `
        <div class="lb-state">
          ${catArt('neutral')}
          <h3>Пока никого нет</h3>
          <p>Сыграйте партию в этом режиме — и ваше имя появится на вершине рейтинга.</p>
          <button class="btn btn--primary" data-action="lb-play" data-mode="${lb.mode}">${icon(lb.mode === 'duel' ? 'swords' : 'play')} ${playLabel}</button>
        </div>`;
    } else {
      const podium = entries.length >= 3;
      const top = podium ? [entries[1], entries[0], entries[2]] : [];
      const rest = podium ? entries.slice(3) : entries;
      const shownMe = entries.some((e) => e.is_me);
      const podiumHtml = podium ? `
        <div class="lb-podium">
          ${top.map((e) => {
            const place = e.rank === 1 ? 1 : e.rank === 2 ? 2 : 3;
            return `
              <div class="podium-place podium-place--${place} ${e.is_me ? 'podium-place--me' : ''}">
                ${place === 1 ? `<span class="podium-crown">${icon('crown')}</span>` : ''}
                <span class="podium-rank">${e.rank}</span>
                ${avatarHtml(e.name, e.color, place === 1 ? 'avatar--lg' : '')}
                <span class="podium-name">${esc(e.name)}${e.is_me ? ' · вы' : ''}</span>
                <span class="podium-score">${fmtNum(e.score)}</span>
                <span class="podium-games">${e.games} ${gamesWord(e.games)}</span>
              </div>`;
          }).join('')}
        </div>` : '';
      const rowsHtml = rest.length ? `
        <div class="lb-list">
          ${rest.map((e) => `
            <div class="lb-row ${e.is_me ? 'is-me' : ''}">
              <span class="lb-rank">${e.rank}</span>
              ${avatarHtml(e.name, e.color, 'avatar--sm')}
              <span class="lb-info">
                <span class="lb-name">${esc(e.name)}${e.is_me ? ' · это вы' : ''}</span>
                <span class="lb-sub">Ур. ${e.level} · ${e.games} ${gamesWord(e.games)}</span>
              </span>
              <span class="lb-right">
                <span class="lb-score">${fmtNum(e.score)}</span>
                <span class="lb-games">${esc(modeMeta.unit)}</span>
              </span>
            </div>`).join('')}
        </div>` : '';
      const meCard = me && !shownMe ? `
        <div class="lb-me-card">
          <span class="lb-rank">${me.rank}</span>
          ${avatarHtml(me.name, me.color, 'avatar--sm')}
          <span class="lb-info">
            <span class="lb-me-label">Ваше место</span>
            <span class="lb-name">${esc(me.name)}</span>
            <span class="lb-sub">Ур. ${me.level} · ${me.games} ${gamesWord(me.games)}</span>
          </span>
          <span class="lb-right">
            <span class="lb-score">${fmtNum(me.score)}</span>
            <span class="lb-games">${esc(modeMeta.unit)}</span>
          </span>
        </div>` : '';
      body = `${podiumHtml}${rowsHtml}${meCard}`;
    }
  }

  return `
    <div class="screen screen--with-tabs screen--lb">
      ${viewHeader({
        title: 'Рейтинг',
        subtitle: 'Лучшие знатоки «МозгоКота»',
        right: `<button class="icon-btn ${lb.loading ? 'is-off' : ''}" data-action="refresh-lb" aria-label="Обновить рейтинг" ${lb.loading ? 'disabled' : ''}>${icon('refresh')}</button>`,
      })}
      <div class="segmented" role="tablist" aria-label="Режим рейтинга">
        ${LB_MODES.map((m) => `
          <button class="segment ${lb.mode === m.id ? 'is-active' : ''}" role="tab" aria-selected="${lb.mode === m.id}" data-action="lb-mode" data-mode="${m.id}">
            ${icon(m.icon)} ${m.label}
          </button>`).join('')}
      </div>
      <div class="lb-body">${body}</div>
    </div>`;
}

// --- Профиль ------------------------------------------------------------------
export function renderProfile() {
  const me = state.me;
  if (!me) return renderSplash();
  const stats = me.stats || {};
  const isGuest = String(me.id || '').startsWith('guest_');
  const progress = Math.round((Number(me.xp_progress) || 0) * 100);
  const unlockedCount = (me.achievements || []).filter((a) => a.unlocked).length;
  const statCards = [
    { ico: 'play', tone: '', value: fmtNum(stats.games_played), label: 'Партий сыграно' },
    { ico: 'bolt', tone: 'stat-ico--mint', value: fmtNum(stats.best_sprint), label: 'Рекорд спринта' },
    { ico: 'stairs', tone: 'stat-ico--violet', value: fmtNum(stats.best_ladder), label: 'Рекорд лестницы' },
    { ico: 'swords', tone: 'stat-ico--coral', value: fmtNum(stats.duel_wins), label: 'Побед в дуэлях' },
    { ico: 'target', tone: 'stat-ico--mint', value: `${stats.accuracy}%`, label: 'Точность ответов' },
    { ico: 'flame', tone: '', value: `×${stats.best_streak}`, label: 'Лучшая серия' },
  ];
  const games = me.recent_games || [];
  const gameMeta = { sprint: { ico: 'bolt', title: 'Спринт', cls: '' }, ladder: { ico: 'stairs', title: 'Лестница', cls: 'recent-ico--ladder' }, duel: { ico: 'swords', title: 'Дуэль', cls: 'recent-ico--duel' } };
  const outcomeLabel = { win: 'Победа', loss: 'Поражение', draw: 'Ничья' };

  const recentHtml = games.length
    ? `<div class="recent-list">${games.map((g) => {
        const meta = gameMeta[g.mode] || gameMeta.sprint;
        const detail = g.detail || {};
        let sub = fmtDate(g.created_at);
        if (g.mode === 'duel') {
          if (detail.opponent_name) sub += ` · против ${detail.opponent_name}`;
          if (detail.reason === 'forfeit') sub += ' · по выходу соперника';
        } else if (g.mode === 'ladder') {
          sub += detail.ladder_completed ? ' · лестница покорена' : ` · ${detail.steps_passed ?? g.correct} из 10 ступеней`;
        } else {
          sub += ` · ${g.correct} из ${g.total} верно`;
        }
        const outcome = g.outcome ? `<span class="recent-outcome recent-outcome--${esc(g.outcome)}">${outcomeLabel[g.outcome] || esc(g.outcome)}</span>` : '';
        return `
          <div class="recent-item">
            <span class="recent-ico ${meta.cls}">${icon(meta.ico)}</span>
            <span class="recent-info">
              <span class="recent-title">${meta.title} ${g.mode === 'duel' ? outcome : ''}</span>
              <span class="recent-sub">${esc(sub)}</span>
            </span>
            <span class="recent-score">${fmtNum(g.score)}</span>
          </div>`;
      }).join('')}</div>`
    : `<div class="profile-empty-note">Пока нет сыгранных партий.<br>Начните со спринта — первая победа не за горами!</div>`;

  return `
    <div class="screen screen--with-tabs screen--profile">
      ${viewHeader({ title: 'Профиль', subtitle: 'Ваши успехи и награды', right: soundButton() })}

      <section class="profile-card">
        ${avatarHtml(me.name, me.color, 'avatar--xl')}
        <div class="profile-main">
          <h2 class="profile-name">${esc(me.name)}</h2>
          <span class="profile-username">${me.username ? `@${esc(me.username)}` : isGuest ? 'Гостевой профиль' : 'Telegram'}</span>
          <div class="profile-level-row">
            <span class="profile-level">${icon('star')} Уровень ${me.level}</span>
            <span class="chip">${fmtNum(me.xp)} XP</span>
          </div>
          <div class="profile-xp">
            <div class="xp-bar"><span style="width:${progress}%"></span></div>
            <span class="profile-xp-text">${fmtNum(me.xp_into_level)} / ${fmtNum(me.xp_for_level)} XP до уровня ${Number(me.level) + 1}</span>
          </div>
        </div>
      </section>

      <section class="profile-section">
        <h2 class="section-title">Статистика</h2>
        <div class="result-stats">
          ${statCards.map((st) => `
            <div class="stat-card">
              <span class="stat-ico ${st.tone}">${icon(st.ico)}</span>
              <span class="stat-info"><span class="stat-value">${esc(st.value)}</span><span class="stat-label">${esc(st.label)}</span></span>
            </div>`).join('')}
        </div>
      </section>

      <section class="profile-section">
        <h2 class="section-title">Достижения <small>${unlockedCount} из ${(me.achievements || []).length}</small></h2>
        <div class="ach-grid">
          ${(me.achievements || []).map((a) => `
            <div class="ach-card ${a.unlocked ? 'is-unlocked' : 'is-locked'}">
              ${a.unlocked ? '' : `<span class="ach-lock">${icon('lock')}</span>`}
              <span class="ach-ico">${icon(a.icon)}</span>
              <span class="ach-info">
                <span class="ach-title">${esc(a.title)}</span>
                <span class="ach-desc">${esc(a.description)}</span>
              </span>
            </div>`).join('')}
        </div>
      </section>

      <section class="profile-section">
        <h2 class="section-title">Последние игры</h2>
        ${recentHtml}
      </section>

      ${attribution()}
    </div>`;
}

// --- Нижнее меню --------------------------------------------------------------
export function renderTabbar() {
  if (!['home', 'leaderboard', 'profile'].includes(state.screen)) return { visible: false, html: '' };
  const tabs = [
    { id: 'home', label: 'Игра', ico: 'home' },
    { id: 'leaderboard', label: 'Рейтинг', ico: 'trophy' },
    { id: 'profile', label: 'Профиль', ico: 'user' },
  ];
  return {
    visible: true,
    html: tabs.map((t) => `
      <button class="tab ${state.screen === t.id ? 'is-active' : ''}" data-action="tab" data-tab="${t.id}" ${state.screen === t.id ? 'aria-current="page"' : ''}>
        ${icon(t.ico)}<span>${t.label}</span>
      </button>`).join(''),
  };
}
