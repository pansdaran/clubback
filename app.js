// CLUBBACK: interfaccia e ciclo di gioco. La logica pura sta in js/.
import * as R from './js/config.js';
import { sfx, unlock, toggleMute, isMuted } from './js/audio.js';
import { decodeChallenge, encodeChallenge, checkAgainstDb, compareDuel } from './js/challenge.js';
import { jersey } from './js/jersey.js';
import { createRng } from './js/rng.js';
import { rarityMultiplier, coldMultiplier, rarityBadge, floorScore, finalScore } from './js/scoring.js';
import { buildShareText, formatDate, formatTime } from './js/share.js';
import * as store from './js/storage.js';
import { buildIndex, searchPlayers } from './js/text.js';
import { generateTower, hasNoDeadEnd } from './js/tower.js';

const $ = (id) => document.getElementById(id);
const ADVANCE_MS = 1300;

let db = null;
let index = [];
let challenge = null;
let game = null;
let suggestions = [];
let active = 0;
let lastResult = null;

const h = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

function show(screen) {
  for (const s of ['home', 'game', 'result']) $(`screen-${s}`).hidden = s !== screen;
  window.scrollTo(0, 0);
}

function banner(text) {
  $('banner').textContent = text;
  $('banner').hidden = !text;
}

function refreshHome() {
  const left = store.gamesLeft();
  const limit = R.MAX_GAMES_PER_DAY;
  $('stat-left').textContent = `${left}/${limit}`;
  $('stat-left').parentElement.hidden = limit === null;
  $('rule-limit').hidden = limit === null;
  $('rule-limit').textContent = 'Una sola Torre del giorno. L’Allenamento è senza limiti.';
  $('stat-best').textContent = store.getBest();
  $('stat-streak').textContent = store.currentStreak();
  for (const b of document.querySelectorAll('[data-start]')) b.disabled = !db || (!left && b.dataset.start !== 'training');
  if (db && !left) banner('Hai già giocato la Torre di oggi. Si riparte a mezzanotte: intanto puoi allenarti!');
}

function goHome() {
  stopGame();
  banner('');
  show('home');
  refreshHome();
}

/* ---------- Partita ---------- */

function newTower(mode) {
  if (mode === 'challenge') return challenge.clubIds;
  const seed = mode === 'daily'
    ? `daily|${store.dayKey()}|${db.meta.updated_at}|${R.RULES_VERSION}`
    : crypto.getRandomValues(new Uint32Array(1))[0];
  return generateTower(db.clubs, createRng(seed));
}

function startGame(mode) {
  if (!db) return;
  unlock();
  let clubIds;
  try {
    clubIds = newTower(mode);
  } catch (err) {
    banner(err.message);
    return;
  }
  const day = store.dayKey();
  if (mode !== 'training' && !store.consumeGame(day)) { refreshHome(); return; }
  banner('');
  game = {
    mode, day, clubIds, floor: 0, results: [], used: new Set(),
    shields: R.MODES[mode].shields, shieldsUsed: 0, timeMs: 0, streakDays: store.currentStreak(day),
    challenge: mode === 'challenge' ? challenge : null, running: false, raf: 0, timeout: 0, advance: 0,
  };
  $('hud-mode').textContent = R.MODES[mode].label;
  $('tower').replaceChildren(...clubIds.map((_, i) => h('li', { textContent: i + 1 })));
  show('game');
  renderFloor();
}

function stopGame() {
  if (!game) return;
  game.running = false;
  cancelAnimationFrame(game.raf);
  clearTimeout(game.timeout);
  clearTimeout(game.advance);
  game = null;
}

function paintTower(failed = false) {
  [...$('tower').children].forEach((li, i) => {
    li.className = i < game.floor ? 'done' : i === game.floor ? (failed ? 'failed' : 'current') : '';
  });
}

function updateHud() {
  $('hud-score').textContent = game.results.reduce((t, r) => t + r.points, 0) - game.shieldsUsed * R.SHIELD_PENALTY;
  $('hud-shield').hidden = !game.shields;
}

function renderFloor() {
  const club = db.clubs[game.clubIds[game.floor]];
  paintTower();
  updateHud();
  $('floor-label').textContent = `Piano ${game.floor + 1} di ${R.FLOORS}`;
  $('club-kit').replaceChildren(jersey({ colors: club.colors, pattern: club.pattern, label: `Maglia ${club.name}` }));
  $('club-name').textContent = club.name;
  $('club-meta').textContent = `${club.country} · ${club.is_current_serie_a ? 'Serie A 2026/27' : 'Ex club'}`;
  const card = $('club');
  card.classList.remove('enter', 'shake');
  void card.offsetWidth; // riavvia l'animazione
  card.classList.add('enter');
  setFeedback('', '');
  startTimer();
}

function startTimer() {
  const total = R.TIMERS[game.floor] * 1000;
  game.total = total;
  game.start = performance.now();
  game.deadline = game.start + total;
  game.lastSecond = null;
  game.running = true;
  clearTimeout(game.timeout);
  // Il timeout garantisce la scadenza anche con la scheda in background.
  game.timeout = setTimeout(() => fail('timeout'), total);
  const input = $('answer');
  input.value = '';
  input.disabled = false;
  renderSuggestions();
  input.focus({ preventScroll: true });
  tick();
}

function tick() {
  if (!game?.running) return;
  const remaining = Math.max(0, game.deadline - performance.now());
  const second = Math.ceil(remaining / 1000);
  $('timer-fill').style.transform = `scaleX(${remaining / game.total})`;
  $('timer').classList.toggle('urgent', second <= 3);
  if (second !== game.lastSecond) {
    $('timer-num').textContent = second;
    if (second <= 3 && second > 0) sfx.tick();
    game.lastSecond = second;
  }
  game.raf = requestAnimationFrame(tick);
}

function haltTimer() {
  const now = performance.now();
  game.running = false;
  cancelAnimationFrame(game.raf);
  clearTimeout(game.timeout);
  const elapsed = Math.min(game.total, now - game.start);
  game.timeMs += Math.round(elapsed);
  $('timer').classList.remove('urgent');
  $('answer').disabled = true;
  suggestions = [];
  paintSuggestions();
  return game.total - elapsed;
}

function setFeedback(text, kind) {
  $('feedback').textContent = text;
  $('feedback').className = `feedback ${kind}`;
}

function submit(playerId) {
  if (!game?.running) return;
  if (performance.now() >= game.deadline) { fail('timeout'); return; }
  if (game.used.has(playerId)) {
    setFeedback('Già usato in questa Torre: scegline un altro.', 'ko');
    return; // non è un invio valido: il timer continua
  }
  const clubId = game.clubIds[game.floor];
  const club = db.clubs[clubId];
  const player = db.players[playerId];
  if (!club.valid_players.includes(playerId)) { fail('wrong', player.name); return; }

  const remaining = haltTimer();
  const n = club.valid_players.length;
  const multiplier = game.challenge ? coldMultiplier(n) : rarityMultiplier(n, store.clubStats(clubId), playerId);
  const scored = floorScore(game.floor, multiplier, remaining, game.total);
  const duel = floorScore(game.floor, coldMultiplier(n), remaining, game.total);
  store.recordPick(clubId, playerId);
  if (!game.results.length) game.streakDays = store.touchStreak(game.day);
  game.used.add(playerId);
  const badge = rarityBadge(multiplier);
  game.results.push({
    clubId, playerId, multiplier, badge, points: scored.points, duelPoints: duel.points,
    timeRatio: remaining / game.total,
  });
  sfx.correct();
  setFeedback(`✔ ${player.name} · ${badge.label} ×${multiplier.toFixed(1)} · +${scored.points}`, 'ok');
  game.floor += 1;
  paintTower();
  updateHud();
  game.advance = setTimeout(() => (game.floor === R.FLOORS ? endGame() : renderFloor()), ADVANCE_MS);
}

function fail(reason, playerName = '') {
  if (!game?.running) return;
  haltTimer();
  const card = $('club');
  card.classList.remove('enter', 'shake');
  void card.offsetWidth;
  card.classList.add('shake');
  const what = reason === 'timeout' ? 'Tempo scaduto!' : `${playerName} non ha giocato qui.`;
  if (game.shields) {
    game.shields -= 1;
    game.shieldsUsed += 1;
    sfx.shield();
    setFeedback(`${what} Scudo usato (−${R.SHIELD_PENALTY}): riprova!`, 'ko');
    updateHud();
    game.advance = setTimeout(startTimer, 1800);
    return;
  }
  sfx.wrong();
  setFeedback(what, 'ko');
  paintTower(true);
  game.advance = setTimeout(() => endGame(reason), 1800);
}

/* ---------- Autocomplete ---------- */

function renderSuggestions() {
  suggestions = game?.running ? searchPlayers(index, $('answer').value) : [];
  active = Math.max(0, suggestions.findIndex((p) => !game?.used.has(p.id)));
  paintSuggestions();
}

function paintSuggestions() {
  const list = $('suggestions');
  list.replaceChildren(...suggestions.map((p, i) => {
    const used = game.used.has(p.id);
    const li = h('li', { id: `opt-${i}`, role: 'option' }, h('span', { textContent: p.name }), h('small', { textContent: used ? 'già usato' : p.nationality }));
    li.setAttribute('aria-selected', String(i === active));
    li.setAttribute('aria-disabled', String(used));
    li.addEventListener('pointerdown', (e) => e.preventDefault()); // tiene aperta la tastiera
    li.addEventListener('click', () => submit(p.id));
    return li;
  }));
  list.hidden = !suggestions.length;
  const input = $('answer');
  input.setAttribute('aria-expanded', String(!!suggestions.length));
  input.setAttribute('aria-activedescendant', suggestions.length ? `opt-${active}` : '');
  list.children[active]?.scrollIntoView({ block: 'nearest' });
}

function onKey(e) {
  if (!suggestions.length || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
  e.preventDefault();
  active = (active + (e.key === 'ArrowDown' ? 1 : -1) + suggestions.length) % suggestions.length;
  paintSuggestions();
}

/* ---------- Fine partita ---------- */

function endGame(failure = '') {
  const g = game;
  const totals = finalScore(g.results, { shieldsUsed: g.shieldsUsed, streakDays: g.results.length ? g.streakDays : 0 });
  const floors = g.results.length;
  if (g.mode !== 'training') store.saveBest(totals.score);
  lastResult = { ...g, ...totals, floors, failure };
  const won = floors === R.FLOORS;
  if (won) sfx.win();
  stopGame();

  $('result-title').textContent = won ? '🏆 Torre conquistata!' : `Caduto al piano ${floors + 1}`;
  $('result-sub').textContent = `${floors}/${R.FLOORS} piani in ${formatTime(lastResult.timeMs)} · ${R.MODES[g.mode].label}`;
  $('result-score').textContent = totals.score;

  const rows = [['Piani', totals.floorsPoints], ['Scalata completa', totals.completeBonus], ['Zero esitazioni', totals.steadyBonus],
    ['Giorni di fila', totals.streakBonus], ['Scudo', -totals.penalty]];
  $('result-breakdown').replaceChildren(...rows.filter(([, v]) => v).map(([k, v]) =>
    h('div', {}, h('dt', { textContent: k }), h('dd', { textContent: v > 0 ? `+${v}` : v }))));
  $('result-breakdown').hidden = !rows.some(([, v]) => v);

  renderRecap(lastResult);
  renderDuel(lastResult);
  // Una sfida ricevuta vale come Torre del giorno: dall'Allenamento non se ne mandano.
  for (const id of ['nickname', 'btn-challenge']) $(id).hidden = g.mode === 'training';
  document.querySelector('label[for="nickname"]').hidden = g.mode === 'training';
  $('share-text').textContent = shareText(lastResult);
  $('copy-feedback').textContent = '';
  $('copy-fallback').hidden = true;
  $('nickname').value = store.getPref('nickname', '');
  show('result');
}

function renderRecap(r) {
  const items = r.results.map((res, i) => h('li', {},
    h('span', { className: 'n', textContent: i + 1 }),
    h('span', { className: 'who' }, db.players[res.playerId].name, h('small', { textContent: db.clubs[res.clubId].name })),
    h('span', { className: `badge ${res.badge.key}`, textContent: res.badge.label }),
    h('strong', { textContent: res.points })));
  if (r.floors < R.FLOORS) {
    const club = db.clubs[r.clubIds[r.floors]];
    // In Allenamento le risposte non si svelano.
    const examples = r.mode === 'training' ? []
      : club.valid_players.filter((id) => !r.used.has(id)).slice(0, 3).map((id) => db.players[id].name);
    items.push(h('li', {},
      h('span', { className: 'n', textContent: r.floors + 1 }),
      h('span', { className: 'who' }, club.name, ...(examples.length ? [h('small', { textContent: `Potevi dire: ${examples.join(', ')}` })] : [])),
      h('span', { textContent: r.failure === 'timeout' ? '⏰' : '❌' })));
  }
  $('result-recap').replaceChildren(...items);
}

function renderDuel(r) {
  const c = r.challenge;
  $('duel').hidden = !c;
  if (!c) return;
  const mine = { s: r.duelScore, floors: r.floors, timeMs: r.timeMs };
  const cmp = compareDuel(mine, c);
  const name = c.by || 'Sfidante';
  const sign = (n) => (n > 0 ? `+${n}` : String(n));
  $('duel-title').textContent = { vittoria: `Hai battuto ${name}! 🎉`, sconfitta: `Vince ${name}`, pareggio: 'Pareggio perfetto' }[cmp.outcome];
  $('duel-name').textContent = name;
  const rows = [
    ['Punti sfida', mine.s, c.s, sign(cmp.delta)],
    ['Piani', mine.floors, c.floors, sign(cmp.floorsDelta)],
    ['Tempo', formatTime(mine.timeMs), formatTime(c.timeMs), `${cmp.timeDeltaMs > 0 ? '+' : '−'}${formatTime(Math.abs(cmp.timeDeltaMs))}`],
  ];
  $('duel-body').replaceChildren(...rows.map((cells) => h('tr', {}, ...cells.map((t) => h('td', { textContent: t })))));
}

const shareText = (r) => buildShareText({
  modeLabel: R.MODES[r.mode].label, day: r.day, results: r.results, failure: r.failure,
  score: r.score, timeMs: r.timeMs, dbDate: db.meta.updated_at, shieldsUsed: r.shieldsUsed,
});

async function copy(text, okMessage) {
  const box = $('copy-fallback');
  try {
    await navigator.clipboard.writeText(text);
    box.hidden = true;
    $('copy-feedback').textContent = okMessage;
  } catch {
    box.value = text;
    box.hidden = false;
    box.select();
    $('copy-feedback').textContent = 'Copia il testo qui sopra.';
  }
}

function challengeLink() {
  const r = lastResult;
  const by = $('nickname').value.trim();
  store.setPref('nickname', by);
  const url = new URL(location.href);
  url.search = '';
  url.hash = '';
  url.searchParams.set('c', encodeChallenge({
    dbDate: db.meta.updated_at, clubIds: r.clubIds, by, s: r.duelScore, floors: r.floors, timeMs: r.timeMs,
  }));
  return url.toString();
}

/* ---------- Avvio ---------- */

function loadChallenge() {
  const code = new URLSearchParams(location.search).get('c');
  if (!code) return;
  try {
    const decoded = decodeChallenge(code);
    const { error, warning } = checkAgainstDb(decoded, db);
    if (error) throw new Error(error);
    challenge = decoded;
    const notes = [warning, hasNoDeadEnd(decoded.clubIds, db.clubs) ? '' : 'Attenzione: in questa Torre alcune scelte possono bloccare i piani successivi.'];
    $('challenge-title').textContent = decoded.by ? `${decoded.by} ti sfida!` : 'Sei stato sfidato!';
    $('challenge-info').textContent = `Da battere: ${decoded.s} punti, ${decoded.floors}/10 piani in ${formatTime(decoded.timeMs)}. Stessa Torre, stesse regole.`;
    $('challenge-warning').textContent = notes.filter(Boolean).join(' ');
    $('challenge-warning').hidden = !notes.some(Boolean);
    $('challenge-card').hidden = false;
  } catch (err) {
    banner(`${err.message} Puoi comunque giocare la Torre del giorno.`);
  }
}

function paintMute() {
  $('btn-mute').textContent = isMuted() ? '🔇' : '🔊';
  $('btn-mute').setAttribute('aria-pressed', String(isMuted()));
  $('btn-mute').setAttribute('aria-label', isMuted() ? 'Attiva i suoni' : 'Disattiva i suoni');
}

function bind() {
  for (const b of document.querySelectorAll('[data-start]')) b.addEventListener('click', () => startGame(b.dataset.start));
  $('answer').addEventListener('input', renderSuggestions);
  $('answer').addEventListener('keydown', onKey);
  $('answer-form').addEventListener('submit', (e) => {
    e.preventDefault();
    if (suggestions[active]) submit(suggestions[active].id);
  });
  $('btn-mute').addEventListener('click', () => { toggleMute(); unlock(); paintMute(); });
  $('btn-home').addEventListener('click', () => {
    const counts = game?.mode === 'training' ? '' : ' La Torre di oggi è già spesa.';
    if (game && !confirm(`Abbandonare la Torre?${counts}`)) return;
    goHome();
  });
  $('btn-again').addEventListener('click', goHome);
  $('btn-share').addEventListener('click', () => copy(shareText(lastResult), 'Risultato copiato!'));
  $('btn-challenge').addEventListener('click', () => copy(challengeLink(), 'Link di sfida copiato: mandalo a un amico!'));
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !game) refreshHome(); });
}

async function init() {
  bind();
  paintMute();
  refreshHome();
  try {
    const res = await fetch(R.DATA_URL, { cache: 'no-cache' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    db = await res.json();
    if (!db?.meta || !db.players || !db.clubs) throw new Error('formato non valido');
  } catch (err) {
    db = null;
    $('db-date').textContent = 'Rose non disponibili';
    banner(`Impossibile caricare il database (${err.message}). Se hai aperto il file dal disco, avvia un server locale: python3 -m http.server`);
    return;
  }
  index = buildIndex(db.players);
  $('db-date').textContent = `Rose al ${formatDate(db.meta.updated_at)}`;
  $('footer-date').textContent = `Stagione ${db.meta.season} · rose aggiornate al ${formatDate(db.meta.updated_at)} · ${db.meta.total_players} calciatori, ${db.meta.total_clubs} club.`;
  goHome();
  loadChallenge();
}

init();
