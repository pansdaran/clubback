// Tutto lo stato resta nel browser. Se localStorage non è disponibile si usa la memoria.
import { MAX_GAMES_PER_DAY } from './config.js';

const memory = new Map();
const PREFIX = 'clubback:';

function read(key, fallback) {
  try {
    const raw = globalThis.localStorage.getItem(PREFIX + key);
    return raw === null ? (memory.get(key) ?? fallback) : JSON.parse(raw);
  } catch {
    return memory.get(key) ?? fallback;
  }
}

function write(key, value) {
  memory.set(key, value);
  try { globalThis.localStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { /* quota o modalità privata */ }
}

export const resetMemory = () => memory.clear();

// Giorno di calendario nel fuso del giocatore: il limite si azzera a mezzanotte.
export function dayKey(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

const previousDay = (day) => {
  const [y, m, d] = day.split('-').map(Number);
  return dayKey(new Date(y, m - 1, d - 1));
};

const playedOn = (day) => {
  const a = read('attempts', null);
  return a?.day === day ? a.count : 0;
};

export function gamesLeft(day = dayKey(), max = MAX_GAMES_PER_DAY) {
  return max === null ? Infinity : Math.max(0, max - playedOn(day));
}

export function consumeGame(day = dayKey(), max = MAX_GAMES_PER_DAY) {
  if (!gamesLeft(day, max)) return false;
  write('attempts', { day, count: playedOn(day) + 1 });
  return true;
}

// Registra che oggi si è giocato e restituisce i giorni consecutivi.
export function touchStreak(day = dayKey()) {
  const s = read('streak', { day: '', days: 0 });
  if (s.day === day) return s.days;
  const days = s.day === previousDay(day) ? s.days + 1 : 1;
  write('streak', { day, days });
  return days;
}

export function currentStreak(day = dayKey()) {
  const s = read('streak', { day: '', days: 0 });
  return s.day === day || s.day === previousDay(day) ? s.days : 0;
}

export const clubStats = (clubId) => read('stats', {})[clubId];

export function recordPick(clubId, playerId) {
  const stats = read('stats', {});
  const club = stats[clubId] ?? { total: 0, picks: {} };
  club.total += 1;
  club.picks[playerId] = (club.picks[playerId] ?? 0) + 1;
  stats[clubId] = club;
  write('stats', stats);
}

export const getBest = () => read('best', 0);
export const saveBest = (score) => { if (score > getBest()) write('best', score); };
export const getPref = (key, fallback) => read(`pref:${key}`, fallback);
export const setPref = (key, value) => write(`pref:${key}`, value);
