// Generatore della Torre: selezione vincolata con backtracking.
//
// Garanzia "nessun vicolo cieco": un piano può perdere al massimo un giocatore
// per ogni piano precedente che ne condivide almeno uno. Se ogni piano ha più
// giocatori validi di quanti piani precedenti si sovrappongono al suo, qualunque
// scelta faccia il giocatore resta sempre almeno una risposta disponibile.
import { TIER_BANDS } from './config.js';
import { shuffle } from './rng.js';

const overlaps = (a, b) => {
  const [small, big] = a.size <= b.size ? [a, b] : [b, a];
  for (const x of small) if (big.has(x)) return true;
  return false;
};

function isSafeFloor(set, previousSets) {
  let conflicts = 0;
  for (const prev of previousSets) if (overlaps(set, prev)) conflicts++;
  return set.size > conflicts;
}

export function hasNoDeadEnd(clubIds, clubs) {
  const sets = [];
  for (const id of clubIds) {
    const set = new Set(clubs[id]?.valid_players ?? []);
    if (!isSafeFloor(set, sets)) return false;
    sets.push(set);
  }
  return true;
}

function candidatesFor(floor, entries, rng) {
  if (floor === 0) return shuffle(entries.filter((c) => c.current && c.tier === 1), rng);
  const [lo, hi] = TIER_BANDS[floor];
  const exact = entries.filter((c) => c.tier >= lo && c.tier <= hi);
  const tolerated = entries.filter((c) => c.tier === lo - 1 || c.tier === hi + 1);
  // Prima la fascia esatta, poi la tolleranza ±1.
  return [...shuffle(exact, rng), ...shuffle(tolerated, rng)];
}

export function generateTower(clubs, rng, { maxSteps = 20000 } = {}) {
  const entries = Object.entries(clubs)
    .map(([id, c]) => ({ id, tier: c.difficulty_tier, current: !!c.is_current_serie_a, set: new Set(c.valid_players) }))
    .filter((c) => c.set.size > 0 && c.tier > 0); // tier 0: fuori dalla Torre
  const pools = TIER_BANDS.map((_, floor) => candidatesFor(floor, entries, rng));
  const chosen = [];
  const used = new Set();
  let steps = 0;

  const place = (floor) => {
    if (floor === TIER_BANDS.length) return true;
    for (const club of pools[floor]) {
      if (++steps > maxSteps) return false;
      if (used.has(club.id) || !isSafeFloor(club.set, chosen.map((c) => c.set))) continue;
      chosen.push(club);
      used.add(club.id);
      if (place(floor + 1)) return true;
      chosen.pop();
      used.delete(club.id);
    }
    return false;
  };

  if (!place(0)) throw new Error('Database insufficiente per costruire una Torre di 10 piani.');
  return chosen.map((c) => c.id);
}
