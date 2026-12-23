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

`data/serie_a_26_27.json` contiene le **prime squadre di Serie A al 30 settembre 2026**:

- **rose**: le 20 voci di stagione della Wikipedia in italiano, nella versione di quel giorno, senza chi aveva già lasciato il club;
- **carriere**: il campo "Squadre" delle schede dei calciatori (giovanili e seconde squadre escluse), senza le tappe successive al 30 settembre;
- **colori, paese e notorietà dei club**: Wikidata (CC0), con ritocchi in `tools/overrides.json`.

Alcuni giovani non hanno una voce: di loro si conosce solo la squadra attuale. L'elenco, con gli altri
casi dubbi, è in [`tools/dubbi.md`](tools/dubbi.md).

Per rigenerare tutto:

```bash
pip install -r tools/requirements.txt
```

```bash
CLUBBACK_CONTACT="https://github.com/UTENTE/clubback" python3 tools/build_db.py --cache .cache
```

Lo script usa solo le API ufficiali e rispetta le attese richieste dal server. Sovrascrive il file solo
se i controlli minimi passano. Con `--cache` le risposte di Wikipedia restano su disco: cancellare la
cartella per scaricare di nuovo. Per cambiare data: `SNAPSHOT` in `tools/build_db.py`.

Cambiare database può cambiare i club disponibili: un link di sfida non più ricostruibile viene segnalato.

## Licenza dei dati

Le rose e le carriere derivano dalla [Wikipedia in italiano](https://it.wikipedia.org) e il file
`data/serie_a_26_27.json` è distribuito con la stessa licenza,
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/deed.it). Le voci usate (con il numero di
revisione) sono in `meta.pages`; gli autori sono nella cronologia di ciascuna voce. I dati di Wikidata sono CC0.

## Scelte di progetto

| Tema | Comportamento |
|---|---|
| Invio valido | Si sceglie un calciatore dai suggerimenti. Testo libero o un nome già usato non fermano il timer. |
| Limite | Una Torre del giorno (o sfida ricevuta) per giorno di calendario, ora locale; conta all'avvio. L'Allenamento è senza limiti. Quando si cade, le risposte non vengono svelate. |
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
