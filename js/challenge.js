// Link di sfida: ?c=<base64url(JSON)>. Nessun nome di calciatore nel payload.
import { FLOORS, RULES_VERSION } from './config.js';

export function toBase64Url(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function fromBase64Url(code) {
  const b64 = code.replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4));
  return new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
}

export function encodeChallenge({ dbDate, clubIds, by, s, floors, timeMs }) {
  const payload = { v: RULES_VERSION, dbDate, c: clubIds, s, floors, timeMs };
  const nick = (by ?? '').trim().slice(0, 20);
  if (nick) payload.by = nick;
  return toBase64Url(JSON.stringify(payload));
}

const isCount = (n, max) => Number.isInteger(n) && n >= 0 && n <= max;

export function decodeChallenge(code) {
  let p;
  try {
    if (typeof code !== 'string' || code.length > 4000) throw new Error();
    p = JSON.parse(fromBase64Url(code));
  } catch {
    throw new Error('Link di sfida illeggibile o incompleto.');
  }
  const ok = p && typeof p === 'object'
    && typeof p.v === 'string' && typeof p.dbDate === 'string'
    && Array.isArray(p.c) && p.c.length === FLOORS
    && p.c.every((id) => typeof id === 'string') && new Set(p.c).size === FLOORS
    && isCount(p.s, 1e6) && isCount(p.floors, FLOORS) && isCount(p.timeMs, 1e7);
  if (!ok) throw new Error('Link di sfida non valido.');
  return {
    v: p.v, dbDate: p.dbDate, clubIds: p.c, s: p.s, floors: p.floors, timeMs: p.timeMs,
    by: typeof p.by === 'string' ? p.by.slice(0, 20) : '',
  };
}

export function checkAgainstDb(challenge, db) {
  if (challenge.v !== RULES_VERSION) return { error: 'La sfida usa una versione diversa delle regole.' };
  const clubs = challenge.clubIds.map((id) => (Object.hasOwn(db.clubs, id) ? db.clubs[id] : null));
  if (clubs.some((c) => !c || !c.valid_players.length) || !clubs[0].is_current_serie_a) {
    return { error: 'Il database è cambiato troppo: questa Torre non si può più ricostruire.' };
  }
  const warning = challenge.dbDate !== db.meta.updated_at
    ? `La sfida è stata creata con le rose del ${challenge.dbDate}, ora sono del ${db.meta.updated_at}: alcune risposte valide potrebbero essere cambiate.`
    : '';
  return { warning };
}

export function compareDuel(mine, theirs) {
  const delta = mine.s - theirs.s;
  // Spareggio: piani, poi tempo più basso.
  const order = delta || mine.floors - theirs.floors || theirs.timeMs - mine.timeMs;
  return {
    outcome: order > 0 ? 'vittoria' : order < 0 ? 'sconfitta' : 'pareggio',
    delta, floorsDelta: mine.floors - theirs.floors, timeDeltaMs: mine.timeMs - theirs.timeMs,
  };
}
