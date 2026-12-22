// Regole di gioco: tutti i numeri modificabili stanno qui.
export const RULES_VERSION = '3';
export const DATA_URL = './data/serie_a_26_27.json';

export const FLOORS = 10;
export const TIMERS = [15, 18, 21, 21, 24, 27, 30, 33, 36, 39];
export const FLOOR_BASE = [100, 120, 140, 160, 190, 220, 260, 300, 350, 420];
export const TIER_BANDS = [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7], [8, 8], [9, 9], [10, 10]];

export const TIME_BONUS_MAX = 50;
export const BONUS_COMPLETE = 500;
export const BONUS_NO_HESITATION = 250;
export const HESITATION_THRESHOLD = 0.2;
export const STREAK_STEP = 0.05;
export const STREAK_CAP = 0.35;
export const SHIELD_PENALTY = 150;
// Limite di Torri al giorno. null = nessun limite (disattivato per ora; rimettere 5 per riattivarlo).
export const MAX_GAMES_PER_DAY = null;

// Sotto questo numero di risposte registrate per un club si usa il moltiplicatore "a freddo".
export const MIN_LOCAL_SAMPLES = 8;

export const MODES = {
  standard: { label: 'Standard', shields: 0 },
  daily: { label: 'Torre del giorno', shields: 0 },
  training: { label: 'Allenamento', shields: 1 },
  challenge: { label: 'Sfida', shields: 0 },
};
