import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { TIER_BANDS, TIMERS, RULES_VERSION } from '../js/config.js';
import { decodeChallenge, encodeChallenge, checkAgainstDb, compareDuel, toBase64Url } from '../js/challenge.js';
import { createRng } from '../js/rng.js';
import { coldMultiplier, finalScore, floorScore, rarityMultiplier, streakRate } from '../js/scoring.js';
import { buildShareText } from '../js/share.js';
import * as store from '../js/storage.js';
import { buildIndex, normalize, searchPlayers } from '../js/text.js';
import { generateTower, hasNoDeadEnd } from '../js/tower.js';

const db = JSON.parse(readFileSync(new URL('../data/serie_a_26_27.json', import.meta.url)));
const index = buildIndex(db.players);

test('il database rispetta lo schema', () => {
  assert.equal(db.meta.season, '2026/2027');
  assert.equal(db.meta.total_players, Object.keys(db.players).length);
  assert.equal(db.meta.total_clubs, Object.keys(db.clubs).length);
  for (const [id, c] of Object.entries(db.clubs)) {
    assert.ok(c.difficulty_tier >= 0 && c.difficulty_tier <= 10, id);
    assert.equal(c.colors.length, 2);
    assert.ok(c.colors.every((x) => /^#[0-9a-f]{6}$/i.test(x)));
    assert.ok(c.valid_players.length && c.valid_players.every((p) => db.players[p]), id);
  }
  for (const [id, p] of Object.entries(db.players)) {
    assert.ok(db.clubs[p.current_club_id].is_current_serie_a, p.name);
    assert.ok(db.clubs[p.current_club_id].valid_players.includes(id), p.name);
  }
  assert.equal(Object.values(db.clubs).filter((c) => c.is_current_serie_a).length, 20);
});

test('timer dei piani', () => assert.deepEqual(TIMERS, [15, 18, 21, 21, 24, 27, 30, 33, 36, 39]));

test('ricerca senza accenti, maiuscole e trattini', () => {
  assert.equal(normalize('Vanja Milinković-Savić'), 'vanja milinkovic savic');
  for (const q of ['HOJLUND', 'højlund', 'milinkovic-savic', 'milinkovicsavic', 'savic milink', 'zielinski', 'kolo muani']) {
    assert.ok(searchPlayers(index, q).length >= 1, q);
  }
  assert.deepEqual(searchPlayers(index, 'a'), []);
});

test('1000 Torri: 10 club distinti, fasce rispettate, nessun vicolo cieco', () => {
  for (let seed = 0; seed < 1000; seed++) {
    const tower = generateTower(db.clubs, createRng(seed));
    assert.equal(new Set(tower).size, 10);
    assert.ok(db.clubs[tower[0]].is_current_serie_a);
    tower.forEach((id, i) => {
      const tier = db.clubs[id].difficulty_tier;
      const [lo, hi] = TIER_BANDS[i];
      assert.ok(tier >= lo - 1 && tier <= hi + 1, `seed ${seed} piano ${i + 1} tier ${tier}`);
    });
    assert.ok(hasNoDeadEnd(tower, db.clubs));
    // Giocatore "avversario": brucia sempre le risposte che servono dopo.
    const used = new Set();
    for (let i = 0; i < 10; i++) {
      const later = tower.slice(i + 1).flatMap((id) => db.clubs[id].valid_players);
      const free = db.clubs[tower[i]].valid_players.filter((p) => !used.has(p));
      assert.ok(free.length, `seed ${seed}: vicolo cieco al piano ${i + 1}`);
      used.add(free.find((p) => later.includes(p)) ?? free[0]);
    }
  }
});

test('la stessa seed genera la stessa Torre', () => {
  assert.deepEqual(generateTower(db.clubs, createRng('x')), generateTower(db.clubs, createRng('x')));
});

test('database troppo piccolo: errore chiaro', () => {
  assert.throws(() => generateTower({ a: { difficulty_tier: 1, is_current_serie_a: true, valid_players: ['p'] } }, createRng(1)), /insufficiente/);
});

test('punteggi, rarità, bonus e streak', () => {
  assert.equal(coldMultiplier(1), 2);
  assert.equal(coldMultiplier(4), 1.5);
  assert.ok(coldMultiplier(100) >= 1);
  assert.equal(rarityMultiplier(4, { total: 20, picks: {} }, 'p'), 3);
  assert.equal(rarityMultiplier(4, { total: 20, picks: { p: 20 } }, 'p'), 1);
  assert.equal(rarityMultiplier(4, { total: 2, picks: { p: 2 } }, 'p'), 1.5);
  assert.deepEqual(floorScore(0, 2, 4000, 8000), { points: 225, timeBonus: 25 });
  assert.equal(streakRate(1), 0);
  assert.equal(streakRate(2), 0.05);
  assert.equal(streakRate(30), 0.35);

  const ten = Array.from({ length: 10 }, () => ({ points: 100, duelPoints: 90, timeRatio: 0.5 }));
  assert.equal(finalScore(ten).score, 1750);
  assert.equal(finalScore(ten, { streakDays: 3 }).score, 1925);
  assert.equal(finalScore(ten, { streakDays: 3 }).duelScore, 1650);
  assert.equal(finalScore([...ten.slice(1), { ...ten[0], timeRatio: 0.1 }]).score, 1500);
  assert.equal(finalScore(ten.slice(0, 3)).score, 300);
  assert.equal(finalScore([], { shieldsUsed: 1 }).score, 0);
});

test('limite giornaliero (con 5 e disattivato) e streak', () => {
  store.resetMemory();
  for (let i = 0; i < 5; i++) assert.equal(store.consumeGame('2026-12-21', 5), true);
  assert.equal(store.consumeGame('2026-12-21', 5), false);
  assert.equal(store.gamesLeft('2026-12-22', 5), 5);
  for (let i = 0; i < 20; i++) assert.equal(store.consumeGame('2026-12-23', null), true);
  assert.equal(store.gamesLeft('2026-12-23', null), Infinity);
  assert.equal(store.touchStreak('2026-12-31'), 1);
  assert.equal(store.touchStreak('2027-01-01'), 2);
  assert.equal(store.touchStreak('2027-01-01'), 2);
  assert.equal(store.touchStreak('2027-01-03'), 1);
});

test('link di sfida: andata, ritorno e input ostili', () => {
  const clubIds = generateTower(db.clubs, createRng(7));
  const code = encodeChallenge({ dbDate: db.meta.updated_at, clubIds, by: 'Zoë ⚽', s: 1234, floors: 7, timeMs: 61000 });
  assert.match(code, /^[A-Za-z0-9_-]+$/);
  const c = decodeChallenge(code);
  assert.deepEqual(c.clubIds, clubIds);
  assert.equal(c.by, 'Zoë ⚽');
  assert.equal(c.v, RULES_VERSION);
  assert.deepEqual(checkAgainstDb(c, db), { warning: '' });
  assert.match(checkAgainstDb({ ...c, dbDate: '2020-01-01' }, db).warning, /2020-01-01/);
  assert.ok(checkAgainstDb({ ...c, clubIds: ['__proto__', ...clubIds.slice(1)] }, db).error);
  for (const bad of ['', '!!!', toBase64Url('null'), toBase64Url('{"c":[1]}'), code.slice(0, 20)]) {
    assert.throws(() => decodeChallenge(bad), /sfida/);
  }
  // Nessun nome di calciatore nel payload.
  const raw = Buffer.from(code, 'base64url').toString();
  assert.ok(Object.values(db.players).every((p) => !raw.includes(p.name)));
});

test('confronto diretto', () => {
  const a = { s: 100, floors: 2, timeMs: 5000 };
  assert.equal(compareDuel(a, { ...a, s: 90 }).outcome, 'vittoria');
  assert.equal(compareDuel(a, { ...a, floors: 3 }).outcome, 'sconfitta');
  assert.equal(compareDuel(a, { ...a, timeMs: 6000 }).outcome, 'vittoria');
  assert.equal(compareDuel(a, a).outcome, 'pareggio');
});

test('share card senza spoiler', () => {
  const text = buildShareText({
    modeLabel: 'Standard', day: '2026-12-21', results: [{ badge: { emoji: '🟦' } }], failure: 'wrong',
    score: 150, timeMs: 9400, dbDate: '2026-12-21', shieldsUsed: 0,
  });
  assert.match(text, /🟦🟥⬛⬛⬛\n⬛⬛⬛⬛⬛\n1\/10 piani · 150 pt · 9,4s\nRose al 21\/12\/2026/);
});
