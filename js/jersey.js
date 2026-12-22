// Maglia stilizzata generata dai colori sociali: nessun logo o stemma.
const NS = 'http://www.w3.org/2000/svg';
const BODY = 'M38 8 L14 18 L2 46 L20 55 L27 44 L27 112 L93 112 L93 44 L100 55 L118 46 L106 18 L82 8 C78 18 70 23 60 23 C50 23 42 18 38 8 Z';
const HEX = /^#[0-9a-f]{6}$/i;
let uid = 0;

function el(name, attrs) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}

export function jersey({ colors = [], pattern = 'plain', label = 'Maglia' } = {}) {
  const [a = '#888888', b = '#ffffff'] = colors.map((c) => (HEX.test(c) ? c : undefined));
  const id = `kit${++uid}`;
  const svg = el('svg', { viewBox: '0 0 120 120', class: 'jersey', role: 'img', 'aria-label': label });
  const clip = el('clipPath', { id });
  clip.append(el('path', { d: BODY }));
  const fill = el('g', { 'clip-path': `url(#${id})` });
  const rect = (x, y, width, height, color) => fill.append(el('rect', { x, y, width, height, fill: color }));

  rect(0, 0, 120, 120, a);
  if (pattern === 'stripes') for (let x = 33; x < 93; x += 24) rect(x, 0, 12, 120, b);
  if (pattern === 'hoops') for (let y = 34; y < 112; y += 26) rect(0, y, 120, 13, b);
  if (pattern === 'halves') rect(60, 0, 60, 120, b);
  if (pattern === 'sleeves') { rect(0, 0, 27, 60, b); rect(93, 0, 27, 60, b); }
  if (pattern === 'sash') fill.append(el('path', { d: 'M27 34 L27 58 L93 108 L93 84 Z', fill: b }));
  if (pattern === 'band') rect(0, 50, 120, 20, b);

  svg.append(
    clip, fill,
    el('path', { d: BODY, fill: 'none', stroke: '#10261a', 'stroke-width': 2.5, 'stroke-linejoin': 'round' }),
    el('path', { d: 'M38 8 C42 18 50 23 60 23 C70 23 78 18 82 8', fill: 'none', stroke: b, 'stroke-width': 5 }),
  );
  return svg;
}
