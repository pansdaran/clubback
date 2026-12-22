// Normalizzazione per la ricerca: ignora accenti, maiuscole, trattini e apostrofi.
const SPECIAL = { ø: 'o', ł: 'l', đ: 'd', ð: 'd', ß: 'ss', æ: 'ae', œ: 'oe', ı: 'i', þ: 'th' };

export function normalize(text) {
  return String(text ?? '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/[øłđðßæœıþ]/g, (c) => SPECIAL[c])
    .replace(/['’`.]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

export function buildIndex(players) {
  return Object.entries(players).map(([id, p]) => {
    const key = normalize(p.search_key || p.name);
    return { id, name: p.name, nationality: p.nationality, key, tokens: key.split(' '), compact: key.replace(/ /g, '') };
  });
}

export function searchPlayers(index, query, limit = 8) {
  const q = normalize(query);
  const compactQ = q.replace(/ /g, '');
  if (compactQ.length < 2) return [];
  const words = q.split(' ');
  const hits = [];
  for (const p of index) {
    let rank = -1;
    if (p.key === q) rank = 0;
    else if (words.every((w) => p.tokens.some((t) => t.startsWith(w)))) rank = 1;
    else if (compactQ.length >= 3 && p.compact.includes(compactQ)) rank = 2;
    if (rank >= 0) hits.push({ rank, p });
  }
  hits.sort((a, b) => a.rank - b.rank || a.p.name.localeCompare(b.p.name, 'it'));
  return hits.slice(0, limit).map((h) => h.p);
}
