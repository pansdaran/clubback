import * as R from './config.js';

const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));

// Partenza a freddo: 1 + 1/sqrt(n), quindi tra 1.0x e 2.0x (meno risposte valide = più raro).
export function coldMultiplier(validCount) {
  return clamp(1 + 1 / Math.sqrt(Math.max(1, validCount)), 1, 2);
}

// Con abbastanza risposte salvate, premia chi è stato scelto di rado (1.0x–3.0x).
export function rarityMultiplier(validCount, clubStats, playerId) {
  const total = clubStats?.total ?? 0;
  if (total < R.MIN_LOCAL_SAMPLES) return coldMultiplier(validCount);
  const share = (clubStats.picks?.[playerId] ?? 0) / total;
  return clamp(3 - 4 * share, 1, 3);
}

export function rarityBadge(m) {
  if (m >= 1.8) return { key: 'elite', label: 'Élite', emoji: '🟨' };
  if (m >= 1.45) return { key: 'raro', label: 'Raro', emoji: '🟪' };
  if (m >= 1.25) return { key: 'interessante', label: 'Interessante', emoji: '🟦' };
  return { key: 'comune', label: 'Comune', emoji: '⬜' };
}

export function floorScore(floorIndex, multiplier, remainingMs, totalMs) {
  const timeBonus = Math.round(clamp(remainingMs / totalMs, 0, 1) * R.TIME_BONUS_MAX);
  return { points: Math.round(R.FLOOR_BASE[floorIndex] * multiplier) + timeBonus, timeBonus };
}

export const streakRate = (streakDays) => clamp((streakDays - 1) * R.STREAK_STEP, 0, R.STREAK_CAP);

/**
 * results: piani superati [{points, duelPoints, timeRatio}].
 * duelScore esclude statistiche locali e streak: è il valore confrontato nelle sfide.
 */
export function finalScore(results, { shieldsUsed = 0, streakDays = 0 } = {}) {
  const complete = results.length === R.FLOORS;
  const completeBonus = complete ? R.BONUS_COMPLETE : 0;
  const steadyBonus = complete && results.every((r) => r.timeRatio >= R.HESITATION_THRESHOLD) ? R.BONUS_NO_HESITATION : 0;
  const penalty = shieldsUsed * R.SHIELD_PENALTY;
  const sum = (key) => results.reduce((t, r) => t + r[key], 0);
  const total = (floors) => Math.max(0, floors + completeBonus + steadyBonus - penalty);

  const subtotal = total(sum('points'));
  const streakBonus = Math.round(subtotal * streakRate(streakDays));
  return {
    floorsPoints: sum('points'), completeBonus, steadyBonus, penalty, streakBonus,
    score: subtotal + streakBonus,
    duelScore: total(sum('duelPoints')),
  };
}
