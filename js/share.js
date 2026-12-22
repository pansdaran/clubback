import { FLOORS, RULES_VERSION } from './config.js';

export const formatTime = (ms) => {
  const s = ms / 1000;
  return s < 60 ? `${s.toFixed(1).replace('.', ',')}s` : `${Math.floor(s / 60)}m ${String(Math.floor(s % 60)).padStart(2, '0')}s`;
};

export const formatDate = (iso) => /^\d{4}-\d{2}-\d{2}/.test(iso) ? iso.slice(0, 10).split('-').reverse().join('/') : iso;

// Griglia senza spoiler: solo esito e rarità, mai club o calciatori.
export function buildShareText({ modeLabel, day, results, failure, score, timeMs, dbDate, shieldsUsed }) {
  const cells = Array.from({ length: FLOORS }, (_, i) => {
    if (results[i]) return results[i].badge.emoji;
    if (i === results.length && failure) return failure === 'timeout' ? '⏰' : '🟥';
    return '⬛';
  });
  return [
    `CLUBBACK · ${modeLabel} · ${formatDate(day)}`,
    `${cells.slice(0, 5).join('')}`,
    `${cells.slice(5).join('')}`,
    `${results.length}/${FLOORS} piani · ${score} pt · ${formatTime(timeMs)}${shieldsUsed ? ' · 🛡️ usato' : ''}`,
    `Rose al ${formatDate(dbDate)} · regole v${RULES_VERSION}`,
  ].join('\n');
}
