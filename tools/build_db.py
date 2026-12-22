#!/usr/bin/env python3
"""Costruisce data/serie_a_26_27.json da Wikidata (CC0). Da eseguire una tantum.

    pip install -r tools/requirements.txt
    export CLUBBACK_CONTACT="https://github.com/UTENTE/clubback"
    python3 tools/build_db.py --roster tools/roster.json   # consigliato
    python3 tools/build_db.py                              # rose scoperte da Wikidata

Usa solo l'endpoint SPARQL ufficiale (nessuno scraping), poi applica tools/overrides.json.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import zlib
from pathlib import Path

import requests
from unidecode import unidecode

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES = ROOT / "tools" / "overrides.json"
OUTPUT = ROOT / "data" / "serie_a_26_27.json"
ENDPOINT = "https://query.wikidata.org/sparql"

FOOTBALLER = "Q937857"
FOOTBALL_CLUB = "Q476028"
SPORTS_CLUB = "Q847017"  # polisportive come il Boca Juniors
MENS_TEAM = "Q103229495"  # "squadra maschile", voce separata dal club
NATIONAL_TEAM = "Q6979593"
MIN_BIRTH_YEAR = 1982  # scarta ex giocatori con appartenenze mai chiuse
MIN_CLUB_LINKS = 10  # scarta squadre quasi sconosciute, impossibili da indovinare
MIN_SINGLE_LINKS = 20  # con un solo calciatore valido il club deve essere più noto
STALE_YEARS = 10
RESERVE_RE = re.compile(
    r"(\b(u|under)[ -]?\d{2}\b|primavera|juniores|giovanil|youth|academy|reserves?\b|riserve|"
    r"next gen|futuro\b|castilla|mestalla|junior team|recreativo granada|jong |amateur|\bII\b|\bB\b$|femminile|women)",
    re.IGNORECASE,
)
FALLBACK_COLORS = ["#a81c2c", "#1d4fa3", "#0f7a43", "#5b2a86", "#f47b20", "#111111", "#d5001c", "#1c9ad6"]


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def make_session():
    contact = os.environ.get("CLUBBACK_CONTACT", "").strip()
    if not contact:
        print("AVVISO: imposta CLUBBACK_CONTACT (URL del repo o email): lo chiede la "
              "User-Agent policy di Wikimedia.", file=sys.stderr)
    session = requests.Session()
    session.headers.update({
        "User-Agent": f"CLUBBACK-build-db/1.0 ({contact or 'contatto non impostato'}) "
                      f"python-requests/{requests.__version__}",
        "Accept": "application/sparql-results+json",
    })
    return session


def sparql(session, query, retries=5):
    for attempt in range(retries):
        wait = 5 * 2 ** attempt
        try:
            res = session.post(ENDPOINT, data={"query": query}, timeout=90)
            if res.status_code == 200:
                time.sleep(1)  # cortesia verso il servizio
                return res.json()["results"]["bindings"]
            if res.status_code not in (429, 500, 502, 503, 504):
                res.raise_for_status()
            wait = int(res.headers.get("Retry-After") or wait)
            reason = f"HTTP {res.status_code}"
        except (requests.ConnectionError, requests.Timeout, ValueError) as err:
            reason = type(err).__name__
        if attempt < retries - 1:
            print(f"  {reason}: riprovo tra {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("Wikidata non risponde: riprovare più tardi.")


def batches(items, size=150):
    items = sorted(items)
    for i in range(0, len(items), size):
        yield " ".join(f"wd:{x}" for x in items[i:i + size])


def resolve_clubs(session, config):
    """Dai titoli di it.wikipedia ai QID: niente QID scritti a mano."""
    titles = " ".join(f'{json.dumps(c["itwiki"], ensure_ascii=False)}@it' for c in config)
    rows = sparql(session, f"""
      SELECT ?club ?title WHERE {{
        VALUES ?title {{ {titles} }}
        ?page schema:name ?title ; schema:isPartOf <https://it.wikipedia.org/> ; schema:about ?club .
      }}""")
    found = {r["title"]["value"]: qid(r["club"]["value"]) for r in rows}
    missing = [c["itwiki"] for c in config if c["itwiki"] not in found]
    if missing:
        raise RuntimeError("Titoli it.wikipedia non trovati (correggere overrides.json): " + ", ".join(missing))
    return {found[c["itwiki"]]: c for c in config}


# In Wikidata "tuttora in squadra" è una data di fine assente oppure di valore sconosciuto.
OPEN_END = "OPTIONAL { ?st pq:P582 ?end } FILTER(!BOUND(?end) || !isLiteral(?end))"


def fetch_squads(session, club_ids):
    """Calciatori con un'appartenenza ancora aperta a uno dei club di Serie A."""
    values = " ".join(f"wd:{c}" for c in club_ids)
    rows = sparql(session, f"""
      SELECT DISTINCT ?p WHERE {{
        VALUES ?club {{ {values} }}
        ?p p:P54 ?st . ?st ps:P54 ?club .
        ?p wdt:P106 wd:{FOOTBALLER} ; wdt:P569 ?birth .
        FILTER(YEAR(?birth) >= {MIN_BIRTH_YEAR})
        {OPEN_END}
        FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }}
        FILTER NOT EXISTS {{ ?p wdt:P570 ?death }}
      }}""")
    return {qid(r["p"]["value"]) for r in rows}


def resolve_players(session, names):
    """Dal nome al QID; in caso di omonimia vince la voce con più sitelink."""
    best = {}
    for i in range(0, len(names), 40):
        values = " ".join(f"{json.dumps(n, ensure_ascii=False)}@{lang}"
                          for n in names[i:i + 40] for lang in ("it", "en", "mul"))
        rows = sparql(session, f"""
          SELECT ?name ?p ?links WHERE {{
            VALUES ?name {{ {values} }}
            ?p rdfs:label|skos:altLabel ?name ; wdt:P106 wd:{FOOTBALLER} ;
               wdt:P569 ?birth ; wikibase:sitelinks ?links .
            FILTER(YEAR(?birth) >= {MIN_BIRTH_YEAR})
          }}""")
        for r in rows:
            name, candidate = r["name"]["value"], (int(r["links"]["value"]), qid(r["p"]["value"]))
            best[name] = max(best.get(name, candidate), candidate)
    return {name: p for name, (_, p) in best.items()}


def fetch_careers(session, player_ids):
    """Tutte le appartenenze (P54) dei candidati, tenendo solo i club."""
    careers = {}
    for values in batches(player_ids):
        rows = sparql(session, f"""
          SELECT ?p ?team ?start ?end ?rank WHERE {{
            VALUES ?p {{ {values} }}
            ?p p:P54 ?st . ?st ps:P54 ?team ; wikibase:rank ?rank .
            FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }}
            OPTIONAL {{ ?st pq:P580 ?start }}
            OPTIONAL {{ ?st pq:P582 ?end }}
          }}""")
        for r in rows:
            end = r.get("end", {}).get("value", "")
            careers.setdefault(qid(r["p"]["value"]), []).append({
                "team": qid(r["team"]["value"]),
                "start": r.get("start", {}).get("value", ""),
                "end": "" if end.startswith("http") else end,
                "preferred": r.get("rank", {}).get("value", "").endswith("PreferredRank"),
            })
    clubs = fetch_club_ids(session, {s["team"] for stints in careers.values() for s in stints})
    return {p: [{**s, "team": clubs[s["team"]]} for s in stints if s["team"] in clubs]
            for p, stints in careers.items()}


def fetch_club_ids(session, team_ids):
    """{squadra: club}. Niente nazionali (Q6979593); la squadra maschile confluisce nel club."""
    clubs = {}
    for values in batches(team_ids):
        rows = sparql(session, f"""
          SELECT DISTINCT ?team ?parent WHERE {{
            VALUES ?team {{ {values} }}
            VALUES ?kind {{ wd:{FOOTBALL_CLUB} wd:{SPORTS_CLUB} wd:{MENS_TEAM} }}
            ?team wdt:P31/wdt:P279* ?kind .
            FILTER NOT EXISTS {{ ?team wdt:P31/wdt:P279* wd:{NATIONAL_TEAM} }}
            OPTIONAL {{
              ?team wdt:P31 wd:{MENS_TEAM} ; wdt:P361|wdt:P831 ?parent .
              ?parent wdt:P31/wdt:P279* ?parentKind . VALUES ?parentKind {{ wd:{FOOTBALL_CLUB} wd:{SPORTS_CLUB} }}
            }}
          }}""")
        for r in rows:
            team = qid(r["team"]["value"])
            clubs[team] = qid(r["parent"]["value"]) if "parent" in r else team
    return clubs


def current_club(stints, serie_a, today=None):
    """L'appartenenza aperta più recente; None se è fuori dalla Serie A o sospetta.

    Senza data d'inizio recente né rango preferito, un'appartenenza "aperta" è quasi
    sempre una voce mai chiusa (ex giovanili, prestiti vecchi).
    """
    oldest = str((today or dt.date.today()).year - STALE_YEARS)
    open_stints = [s for s in stints if not s["end"]]
    preferred = [s for s in open_stints if s.get("preferred")]
    pool = preferred or [s for s in open_stints if s["start"][:4] >= oldest]
    if not pool:
        return None
    latest = max(pool, key=lambda s: (s["start"], s["team"] in serie_a))
    return latest["team"] if latest["team"] in serie_a else None


def fetch_players_info(session, player_ids):
    info = {}
    for values in batches(player_ids):
        rows = sparql(session, f"""
          SELECT ?p ?pLabel (SAMPLE(?sport) AS ?s) (SAMPLE(?citizen) AS ?c) WHERE {{
            VALUES ?p {{ {values} }}
            OPTIONAL {{ ?p wdt:P1532 ?a . ?a wdt:P3441|wdt:P298 ?sport }}
            OPTIONAL {{ ?p wdt:P27 ?b . ?b wdt:P3441|wdt:P298 ?citizen }}
            SERVICE wikibase:label {{ bd:serviceParam wikibase:language "it,en,mul,es,fr,de". }}
          }} GROUP BY ?p ?pLabel""")
        for r in rows:
            nat = r.get("s", r.get("c", {})).get("value", "")
            info[qid(r["p"]["value"])] = (r["pLabel"]["value"], nat)
    return info


def country_code(row):
    """Sigle calcistiche (GER, SUI, CRO…): FIFA se c'è, altrimenti ISO convertita."""
    code = row.get("f", row.get("i", {})).get("value", "INT")
    return {"DEU": "GER", "CHE": "SUI", "HRV": "CRO", "NLD": "NED", "DNK": "DEN", "PRT": "POR",
            "GRC": "GRE", "XKS": "KOS", "BGR": "BUL", "CHL": "CHI", "URY": "URU"}.get(code, code)


def fetch_clubs_info(session, club_ids):
    info = {}
    for values in batches(club_ids):
        rows = sparql(session, f"""
          SELECT ?c ?cLabel ?links (SAMPLE(?fifa) AS ?f) (SAMPLE(?iso) AS ?i)
                 (GROUP_CONCAT(DISTINCT ?hex; separator=",") AS ?colors) WHERE {{
            VALUES ?c {{ {values} }}
            ?c wikibase:sitelinks ?links .
            OPTIONAL {{ ?c wdt:P17 ?a . ?a wdt:P3441 ?fifa }}
            OPTIONAL {{ ?c wdt:P17 ?b . ?b wdt:P298 ?iso }}
            OPTIONAL {{ ?c wdt:P6364|wdt:P462 ?color . ?color wdt:P465 ?hex }}
            SERVICE wikibase:label {{ bd:serviceParam wikibase:language "it,en,mul,es,fr,de". }}
          }} GROUP BY ?c ?cLabel ?links""")
        for r in rows:
            info[qid(r["c"]["value"])] = {
                "name": r["cLabel"]["value"],
                "country": country_code(r),
                "links": int(r["links"]["value"]),
                "colors": [f"#{h.lower()}" for h in r["colors"]["value"].split(",") if h],
            }
    return info


def two_colors(club_id, colors):
    if len(colors) >= 2:
        return colors[:2]
    first = colors[0] if colors else FALLBACK_COLORS[zlib.crc32(club_id.encode()) % len(FALLBACK_COLORS)]
    return [first, "#ffffff" if first != "#ffffff" else "#111111"]


def search_key(name):
    return re.sub(r"[^a-z0-9]+", " ", unidecode(name).lower().replace("'", "")).strip()


def clean_name(name):
    """'Chelsea Football Club' -> 'Chelsea': più leggibile nel gioco."""
    short = re.sub(r"\b(Football Club|Fußball-?[Cc]lub|Club de Fútbol|Futbol Club|Fútbol Club|Calcio|"
                   r"F\.?C\.?|C\.?F\.?|A\.?C\.?|S\.?S\.?D?\.?|U\.?S\.?|A\.?S\.?D?\.?)(?!\w)|\b(18|19|20)\d\d\b", "", name)
    short = " ".join(short.split()).strip(" .-")
    return short if len(short) >= 3 else name


def assign_tiers(clubs, popularity):
    """Serie A attuale = tier 1. Gli altri: più notorietà e più giocatori = più facile (2..10)."""
    others = [c for c, v in clubs.items() if not v["is_current_serie_a"]]
    others.sort(key=lambda c: (-(popularity.get(c, 0) + 10 * min(len(clubs[c]["valid_players"]), 10)), c))
    for rank, club_id in enumerate(others):
        clubs[club_id]["difficulty_tier"] = 2 + rank * 9 // len(others)
    for v in clubs.values():
        if v["is_current_serie_a"]:
            v["difficulty_tier"] = 1


# ---------- Correzioni manuali ----------

def find(mapping, ref, kind, extra=None):
    """Riferimento per QID, nome esatto o (per i club Serie A) titolo/nome breve."""
    if ref in mapping:
        return ref
    if extra and ref in extra:
        return extra[ref]
    matches = [k for k, v in mapping.items() if search_key(v["name"]) == search_key(ref)]
    if len(matches) == 1:
        return matches[0]
    print(f"AVVISO override: {kind} '{ref}' {'ambiguo' if matches else 'non trovato'}, ignorato.", file=sys.stderr)
    return None


def apply_overrides(players, clubs, overrides, aliases=None):
    """Applicati per ultimi: hanno sempre la precedenza sui dati di Wikidata."""
    for club in overrides.get("add_clubs", []):
        clubs.setdefault(club["id"], {
            "name": club["name"], "country": club.get("country", "INT"), "is_current_serie_a": False,
            "colors": two_colors(club["id"], club.get("colors", [])),
            "difficulty_tier": club.get("difficulty_tier", 5), "valid_players": [],
        })

    def club_ref(ref):
        return find(clubs, ref, "club", aliases)

    def link(player_id, club_id):
        if player_id not in clubs[club_id]["valid_players"]:
            clubs[club_id]["valid_players"].append(player_id)

    for p in overrides.get("add_players", []):
        current = club_ref(p["current_club"])
        if current:
            players[p["id"]] = {"name": p["name"], "search_key": search_key(p["name"]),
                                "current_club_id": current, "nationality": p.get("nationality", "")}
            link(p["id"], current)

    for move in overrides.get("transfers", []):
        player_id = find(players, move["player"], "calciatore")
        target = club_ref(move["to"])
        if not player_id:
            continue
        if not target or not clubs[target]["is_current_serie_a"]:
            # Ceduto fuori dalla Serie A: esce dal perimetro.
            del players[player_id]
            for c in clubs.values():
                if player_id in c["valid_players"]:
                    c["valid_players"].remove(player_id)
            continue
        players[player_id]["current_club_id"] = target
        link(player_id, target)

    for field, add in (("add_career", True), ("remove_career", False)):
        for row in overrides.get(field, []):
            player_id = find(players, row["player"], "calciatore")
            club_id = club_ref(row["club"])
            if player_id and club_id:
                if add:
                    link(player_id, club_id)
                elif player_id in clubs[club_id]["valid_players"]:
                    clubs[club_id]["valid_players"].remove(player_id)

    for ref, patch in overrides.get("clubs", {}).items():
        club_id = club_ref(ref)
        if not club_id:
            continue
        if patch.get("exclude"):
            clubs.pop(club_id)
            continue
        for key in ("name", "country", "colors", "difficulty_tier", "pattern"):
            if key in patch:
                clubs[club_id][key] = patch[key]


def discover(session, serie_a):
    """Rose ricavate solo da Wikidata: complete quanto lo è Wikidata, da controllare."""
    print("2/5 Rose attuali…")
    candidates = fetch_squads(session, serie_a)
    print(f"3/5 Carriere di {len(candidates)} candidati…")
    careers = fetch_careers(session, candidates)
    current = {p: current_club(s, serie_a) for p, s in careers.items()}
    return {p: c for p, c in current.items() if c}, careers


def from_roster(session, serie_a, roster, aliases):
    """Il club attuale viene dal roster, la carriera da Wikidata."""
    print("2/5 QID dei calciatori in rosa…")
    ids = resolve_players(session, [r["name"] for r in roster])
    current, rows = {}, {}
    for r in roster:
        player_id = ids.get(r["name"]) or "X-" + search_key(r["name"]).replace(" ", "-")
        if r["name"] not in ids:
            print(f"AVVISO: '{r['name']}' non trovato su Wikidata, uso solo il roster.", file=sys.stderr)
        if r["current_club"] not in aliases:
            raise RuntimeError(f"Roster: '{r['current_club']}' non è un club di current_serie_a.")
        current[player_id] = aliases[r["current_club"]]
        rows[player_id] = r
    wikidata = [p for p in current if p.startswith("Q")]
    print(f"3/5 Carriere di {len(wikidata)} calciatori…")
    return current, fetch_careers(session, wikidata), rows


def build(session, overrides, roster=None):
    config = overrides["current_serie_a"]
    if len(config) != 20:
        raise RuntimeError(f"current_serie_a deve elencare 20 club, ne ha {len(config)}.")
    print("1/5 Club di Serie A…")
    serie_a = resolve_clubs(session, config)
    aliases = {}
    for club_id, c in serie_a.items():
        aliases[c["itwiki"]] = club_id
        aliases[c.get("name", c["itwiki"])] = club_id

    rows = {}
    if roster is None:
        current, careers = discover(session, serie_a)
    else:
        current, careers, rows = from_roster(session, serie_a, roster, aliases)

    print(f"4/5 Dettagli di {len(current)} calciatori…")
    info = fetch_players_info(session, [p for p in current if p.startswith("Q")])
    players = {}
    for p, club_id in current.items():
        row = rows.get(p)
        name, nationality = (row["name"], row.get("nationality", "")) if row else info.get(p, (p, ""))
        if name != p:  # senza etichetta non è indovinabile
            players[p] = {"name": name, "search_key": search_key(name),
                          "current_club_id": club_id, "nationality": nationality}

    teams = {s["team"] for p in players for s in careers.get(p, [])} | set(serie_a)
    # I club citati solo nel roster o negli override vanno descritti anche loro.
    teams |= {k for k in overrides.get("clubs", {}) if re.fullmatch(r"Q\d+", k)}
    print(f"5/5 Dettagli di {len(teams)} club…")
    club_info = fetch_clubs_info(session, teams)
    clubs, popularity = {}, {}
    for club_id, meta in club_info.items():
        is_current = club_id in serie_a
        known = club_id in overrides.get("clubs", {})
        if not (is_current or known) and (RESERVE_RE.search(meta["name"]) or meta["name"] == club_id
                                          or meta["links"] < MIN_CLUB_LINKS):
            continue
        clubs[club_id] = {
            "name": serie_a[club_id].get("name", meta["name"]) if is_current else clean_name(meta["name"]),
            "country": meta["country"], "is_current_serie_a": is_current,
            "colors": two_colors(club_id, meta["colors"]), "difficulty_tier": 1, "valid_players": [],
        }
        popularity[club_id] = meta["links"]
    for p in players:
        for team in sorted({s["team"] for s in careers.get(p, [])} | {players[p]["current_club_id"]}):
            if team in clubs:
                clubs[team]["valid_players"].append(p)

    # Nomi brevi e colori degli override prima di risolvere i riferimenti per nome.
    for ref, patch in overrides.get("clubs", {}).items():
        if ref in clubs and "name" in patch:
            clubs[ref]["name"] = patch["name"]
    for p, row in rows.items():
        for former in row.get("former", []):
            club_id = find(clubs, former, "club", aliases)
            if club_id and p not in clubs[club_id]["valid_players"]:
                clubs[club_id]["valid_players"].append(p)

    for club_id in [c for c, v in clubs.items() if not v["is_current_serie_a"]
                    and len(v["valid_players"]) < 2 and popularity[c] < MIN_SINGLE_LINKS]:
        del clubs[club_id]

    assign_tiers(clubs, popularity)
    apply_overrides(players, clubs, overrides, aliases)
    return players, clubs


def finalize(players, clubs, source="wikidata"):
    clubs = {k: v for k, v in clubs.items() if v["valid_players"]}
    for v in clubs.values():
        v["valid_players"] = sorted(set(v["valid_players"]))
    return {
        "meta": {
            "season": "2026/2027", "updated_at": dt.date.today().isoformat(), "source": source,
            "total_players": len(players), "total_clubs": len(clubs),
        },
        "players": dict(sorted(players.items())),
        "clubs": dict(sorted(clubs.items())),
    }


def problems(db, min_squad=11, min_players=350):
    """Controlli minimi: meglio non sovrascrivere un database buono con uno rotto."""
    found = []
    current = [c for c in db["clubs"].values() if c["is_current_serie_a"]]
    if len(current) != 20:
        found.append(f"club di Serie A con giocatori: {len(current)}/20")
    thin = [c["name"] for c in current if len(c["valid_players"]) < min_squad]
    if thin:
        found.append(f"rose sospette (<{min_squad}): " + ", ".join(thin))
    if db["meta"]["total_players"] < min_players:
        found.append(f"solo {db['meta']['total_players']} calciatori")
    for tier in range(2, 11):
        if not any(c["difficulty_tier"] == tier for c in db["clubs"].values()):
            found.append(f"nessun club di tier {tier}")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--overrides", type=Path, default=OVERRIDES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--roster", type=Path, help="rose compilate a mano (es. tools/roster.json)")
    parser.add_argument("--force", action="store_true", help="scrive anche se i controlli falliscono")
    args = parser.parse_args()

    overrides = json.loads(args.overrides.read_text(encoding="utf-8"))
    roster = json.loads(args.roster.read_text(encoding="utf-8"))["players"] if args.roster else None
    db = finalize(*build(make_session(), overrides, roster), source="roster+wikidata" if roster else "wikidata")
    issues = problems(db, min_squad=5, min_players=140) if roster else problems(db)
    for issue in issues:
        print(f"CONTROLLO: {issue}", file=sys.stderr)
    if issues and not args.force:
        sys.exit("Database non scritto. Correggere overrides.json oppure usare --force.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(args.output)
    print(f"Scritto {args.output}: {db['meta']['total_players']} calciatori, {db['meta']['total_clubs']} club.")


if __name__ == "__main__":
    main()
