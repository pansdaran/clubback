# CLUBBACK ⚽

Scala una Torre di 10 piani: a ogni piano appare un club e devi indovinare un calciatore della
**Serie A 2026/27** che ci ha giocato. Sito statico, senza backend e senza build.

## Pubblicare su GitHub Pages

1. Crea un repository e carica il contenuto di questa cartella sul ramo `main`.
2. **Settings → Pages → Build and deployment → Deploy from a branch**, ramo `main`, cartella `/ (root)`.
3. Il gioco sarà su `https://UTENTE.github.io/NOME-REPO/`.

In locale (serve un server, non basta aprire il file):

```bash
python3 -m http.server 8000
```

## Dati

`data/serie_a_26_27.json` è generato da `tools/build_db.py` in modalità **roster** (`meta.source = "roster+wikidata"`):

- chi è in Serie A e in quale club: `tools/roster.json`, 155 calciatori (rose parziali), compilati a mano da notizie di mercato e conoscenze pregresse, **non controllati uno per uno su fonti ufficiali**;
- QID e carriere: Wikidata (CC0);
- nomi italiani, colori e correzioni: `tools/overrides.json`.

Per rigenerarlo, dopo aver aggiornato roster o override:

```bash
pip install -r tools/requirements.txt
```

```bash
CLUBBACK_CONTACT="https://github.com/UTENTE/clubback" python3 tools/build_db.py --roster tools/roster.json
```

Per aggiungere un calciatore basta una riga in `roster.json`.

**Modalità automatica** (senza `--roster`): ricava anche le rose da Wikidata. Al 21/12/2026 non è
sufficiente (circa 300 calciatori, un club di Serie A senza nessuno): molte appartenenze mancano o non
sono mai state chiuse. Lo script lo rileva e non sovrascrive il file. Può tornare utile quando Wikidata
sarà più completa.

Le carriere di Wikidata possono avere buchi o errori: si correggono con `add_career` e `remove_career`.
Cambiare database può cambiare i club disponibili: un link di sfida non più ricostruibile viene segnalato.

## Scelte di progetto

| Tema | Comportamento |
|---|---|
| Invio valido | Si sceglie un calciatore dai suggerimenti. Testo libero o un nome già usato non fermano il timer. |
| Limite | 5 Torri per giorno di calendario (ora locale), in tutte le modalità; la partita conta all'avvio. |
| Niente vicoli ciechi | Ogni piano ha più risposte valide dei piani precedenti che possono consumarle. |
| Rarità a freddo | `1 + 1/√(risposte valide)`, limitata a 1.0x–2.0x. |
| Rarità con storico | Da 8 risposte salvate per quel club: `3 − 4 × quota della scelta`, limitata a 1.0x–3.0x. |
| Badge | Comune `< 1.25`, Interessante `< 1.45`, Raro `< 1.8`, Élite `≥ 1.8`. |
| Zero esitazioni | Solo con 10/10 e mai sotto il 20% del tempo. |
| Giorni di fila | +5% dal secondo giorno consecutivo, massimo +35%. |
| Scudo (Allenamento) | Un errore o timeout perdonato, −150 punti; l'Allenamento non aggiorna il record. |
| Punti sfida | Rarità a freddo e niente bonus giorni: uguali su ogni dispositivo. |

Tutti i numeri stanno in `js/config.js`.

**Limiti di un gioco solo client:** limite giornaliero, punteggi e punteggio nel link di sfida possono
essere manomessi da chi sa usare il browser. Va bene tra amici, non per una classifica ufficiale.

## Test

```bash
npm test
```

(richiede Node 20+ e le dipendenze Python di `tools/requirements.txt`)

## Note legali

Nessun logo, stemma o foto: solo maglie SVG generate dai colori. Progetto non affiliato a club, leghe o
federazioni. I nomi dei club e dei calciatori sono usati a solo scopo informativo.
