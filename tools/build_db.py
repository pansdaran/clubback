#!/usr/bin/env python3
"""Costruisce data/serie_a_26_27.json. Da eseguire una tantum.

    pip install -r tools/requirements.txt
    export CLUBBACK_CONTACT="https://github.com/UTENTE/clubback"
    python3 tools/build_db.py

Rose (al 30 settembre 2026) e carriere vengono dalla Wikipedia in italiano (CC BY-SA 4.0),
colori, paese e notorietà dei club da Wikidata (CC0). Solo API ufficiali, nessuno scraping.
tools/overrides.json è applicato per ultimo. I casi dubbi finiscono in tools/dubbi.md.
"""
import argparse
import json
import os
import re
import sys
import time
import zlib
from collections import Counter
from pathlib import Path

import requests
from unidecode import unidecode

import wikipedia

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES = ROOT / "tools" / "overrides.json"
OUTPUT = ROOT / "data" / "serie_a_26_27.json"
ENDPOINT = "https://query.wikidata.org/sparql"

SNAPSHOT = "2026-09-30"  # mercato estivo chiuso, anche all'estero
REPORT = ROOT / "tools" / "dubbi.md"
MIN_CLUB_LINKS = 10  # scarta squadre quasi sconosciute, impossibili da indovinare
MIN_SINGLE_LINKS = 20  # con un solo calciatore valido il club deve essere più noto
# Codici paese delle rose (ISO) convertiti nelle sigle calcistiche.
FIFA = {"DEU": "GER", "CHE": "SUI", "SWI": "SUI", "NGR": "NGA", "HRV": "CRO", "NLD": "NED", "DNK": "DEN", "PRT": "POR",
        "GRC": "GRE", "XKS": "KOS", "BGR": "BUL", "CHL": "CHI", "URY": "URU"}
RESERVE_RE = re.compile(
    r"(\b(u|under)[ -]?\d{2}\b|primavera|juniores|giovanil|youth|academy|reserves?\b|riserve|"
    r"next gen|futuro\b|castilla|mestalla|junior team|recreativo granada|bilbao athletic|baskonia|"
    r"jong |amateur|\bII\b|\s[BC23]$|femminile|women)",
    re.IGNORECASE,
)
FALLBACK_COLORS = ["#a81c2c", "#1d4fa3", "#0f7a43", "#5b2a86", "#f47b20", "#111111", "#d5001c", "#1c9ad6"]


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def user_agent():
    contact = os.environ.get("CLUBBACK_CONTACT", "").strip()
    if not contact:
        print("AVVISO: imposta CLUBBACK_CONTACT (URL del repo o email): lo chiede la "
              "User-Agent policy di Wikimedia.", file=sys.stderr)
    return f"CLUBBACK-build-db/2.0 ({contact or 'contatto non impostato'}) python-requests/{requests.__version__}"


def make_session():
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent(), "Accept": "application/sparql-results+json"})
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


def country_code(row):
    """Sigle calcistiche (GER, SUI, CRO…): FIFA se c'è, altrimenti ISO convertita."""
    code = row.get("f", row.get("i", {})).get("value", "INT")
    return FIFA.get(code, code)


def fetch_home_nations(session, club_ids):
    """Per i club del Regno Unito: Inghilterra, Scozia, Galles o Irlanda del Nord."""
    nations = {}
    for values in batches(club_ids):
        rows = sparql(session, f"""
          SELECT DISTINCT ?c ?nation WHERE {{
            VALUES ?c {{ {values} }}
            VALUES ?nation {{ wd:Q21 wd:Q22 wd:Q25 wd:Q26 }}
            ?c (wdt:P159|wdt:P115|wdt:P131)/wdt:P131* ?nation .
          }}""")
        for r in rows:
            nations[qid(r["c"]["value"])] = {"Q21": "ENG", "Q22": "SCO", "Q25": "WAL", "Q26": "NIR"}[
                qid(r["nation"]["value"])]
    return nations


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
    british = [c for c, v in info.items() if v["country"] == "GBR"]
    if british:
        for club_id, nation in fetch_home_nations(session, british).items():
            info[club_id]["country"] = nation
    for values in batches([c for c, v in info.items() if v["country"] == "INT"]):
        rows = sparql(session, f"""
          SELECT DISTINCT ?c ?state WHERE {{
            VALUES ?c {{ {values} }}
            VALUES ?state {{ wd:Q55 wd:Q29999 wd:Q756617 }}
            ?c wdt:P17 ?state .
          }}""")
        for r in rows:
            info[qid(r["c"]["value"])]["country"] = {"Q55": "NED", "Q29999": "NED", "Q756617": "DEN"}[qid(r["state"]["value"])]
    return info


def two_colors(club_id, colors):
    if len(colors) >= 2:
        return colors[:2]
    first = colors[0] if colors else FALLBACK_COLORS[zlib.crc32(club_id.encode()) % len(FALLBACK_COLORS)]
    return [first, "#ffffff" if first != "#ffffff" else "#111111"]


def search_key(name):
    return re.sub(r"[^a-z0-9]+", " ", unidecode(name).lower().replace("'", "")).strip()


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
        if re.fullmatch(r"Q\d+", ref) and ref not in clubs:
            continue  # ritocco a un club che questa volta non c'è: non è un errore
        club_id = club_ref(ref)
        if not club_id:
            continue
        if patch.get("exclude"):
            clubs.pop(club_id)
            continue
        for key in ("name", "country", "colors", "difficulty_tier", "pattern"):
            if key in patch:
                clubs[club_id][key] = patch[key]


# ---------- Raccolta dei dati ----------

def read_squads(wiki, config):
    """Rose com'erano allo SNAPSHOT, senza chi aveva già lasciato il club."""
    squads, sources = [], []
    articles = wiki.pages([c["itwiki"] for c in config])
    for c in config:
        page = wiki.snapshot(f"{c['itwiki']} 2026-2027", f"{SNAPSHOT}T23:59:59Z")
        squad = [e for e in wikipedia.parse_squad(page["text"]) if not e.departed]
        club_id = articles[c["itwiki"]]["qid"]
        squads.append((club_id, c["name"], squad))
        sources.append({"title": page["title"], "revid": page["revid"]})
        print(f"  {c['name']}: {len(squad)} in rosa (voce del {page['timestamp'][:10]})")
    return squads, sources


def find_unlinked(wiki, squads, pages):
    """Calciatori senza collegamento nella rosa: la voce cercata per nome vale
    solo se la sua carriera riporta proprio quella squadra."""
    missing = [(e, club) for _, club, squad in squads for e in squad if not pages.get(e.title or "")]
    found = wiki.pages([t for e, _ in missing for t in (e.name, f"{e.name} (calciatore)")], content=True)
    matches = {}
    for entry, club in missing:
        for title in (entry.name, f"{entry.name} (calciatore)"):
            page = found.get(title)
            career = wikipedia.parse_career(page["text"]) if page else None
            if career and any(s.team == club for s in career):
                matches[entry.name, club] = page
    return matches


def collect(wiki, squads):
    """Unisce rose e schede dei giocatori: {id: dati grezzi}, più i casi dubbi."""
    pages = wiki.pages([e.title for _, _, squad in squads for e in squad if e.title], content=True)
    raw, doubts = {}, {}
    unlinked = find_unlinked(wiki, squads, pages)
    for club_id, club_name, squad in squads:
        for entry in squad:
            page = pages.get(entry.title or "") or unlinked.get((entry.name, club_name))
            player_id = page["qid"] if page and page["qid"] else "X-" + search_key(entry.name).replace(" ", "-")
            career = wikipedia.parse_career(page["text"]) if page else None
            if page and career is None:
                # La versione attuale può essere rotta: si prova quella allo SNAPSHOT.
                try:
                    career = wikipedia.parse_career(
                        wiki.snapshot(page["title"], f"{SNAPSHOT}T23:59:59Z")["text"])
                except RuntimeError:
                    pass
            if player_id in raw:
                doubts.setdefault("In due rose contemporaneamente", []).append(
                    f"{entry.name}: {raw[player_id]['club_name']} e {club_name}")
                continue
            if not page:
                doubts.setdefault("Senza voce su Wikipedia (nota solo la squadra attuale)", []).append(
                    f"{entry.name} ({club_name})")
            elif career is None:
                doubts.setdefault("Voce senza carriera leggibile (nota solo la squadra attuale)", []).append(
                    f"{entry.name} ({club_name})")
            raw[player_id] = {"entry": entry, "club": club_id, "club_name": club_name,
                              "article": page["title"] if page else "", "career": career or []}
    return raw, doubts


def resolve_teams(wiki, raw):
    """Assegna a ogni tappa di carriera il QID del club."""
    stints = [s for p in raw.values() for s in p["career"]]
    by_name = wiki.team_articles([s.team for s in stints if s.kind == "name"])
    title_of = lambda s: s.team if s.kind == "title" else by_name.get(s.team)
    pages = wiki.pages([t for t in map(title_of, stints) if t])
    labels = {}
    for player in raw.values():
        resolved = []
        for s in player["career"]:
            page = pages.get(title_of(s) or "")
            title = page["title"] if page else ""
            label = s.team if s.kind == "name" else re.sub(r"\s*\([^)]*\)$", "", s.team)
            if RESERVE_RE.search(label) or RESERVE_RE.search(title):
                continue  # seconde squadre e giovanili
            club_id = page["qid"] if page and page["qid"] else None
            resolved.append((s.years, club_id, label))
            if club_id:
                labels.setdefault(club_id, Counter())[label] += 1
        player["career"] = resolved
    return {club_id: c.most_common(1)[0][0] for club_id, c in labels.items()}


def apply_cutoff(wiki, raw, labels):
    """Toglie dalla coda della carriera le squadre raggiunte dopo lo SNAPSHOT."""
    late = {q: p for q, p in raw.items()
            if p["career"] and p["career"][-1][1] != p["club"] and p["article"]}
    old = {}
    for player_id, player in late.items():
        try:
            text = wiki.snapshot(player["article"], f"{SNAPSHOT}T23:59:59Z")["text"]
        except RuntimeError:
            continue
        old[player_id] = {"career": wikipedia.parse_career(text) or []}
    labels.update({k: v for k, v in resolve_teams(wiki, old).items() if k not in labels})
    for player_id, before in old.items():
        career = raw[player_id]["career"]
        known = {club_id for _, club_id, _ in before["career"]} | {raw[player_id]["club"]}
        while before["career"] and career and career[-1][1] not in known:
            career.pop()


def check_careers(raw, doubts):
    for player in raw.values():
        career, name = player["career"], f"{player['entry'].name} ({player['club_name']})"
        if not career:
            continue
        unresolved = sorted({label for _, club_id, label in career if not club_id})
        if unresolved:
            doubts.setdefault("Squadre senza voce riconoscibile (ignorate)", []).append(
                f"{name}: {', '.join(unresolved)}")
        if all(club_id != player["club"] for _, club_id, _ in career):
            doubts.setdefault("La carriera non riporta la squadra in cui è in rosa", []).append(name)
        elif career[-1][1] != player["club"]:
            years, _, label = career[-1]
            doubts.setdefault("L'ultima tappa in carriera è un'altra squadra (trasferimento dopo il 30/9 "
                              "o rosa non aggiornata?)", []).append(f"{name}: {years} {label}")


def search_name(entry, article):
    """Il nome mostrato, più le eventuali parole del titolo della voce (es. 'Francesco Pio Esposito')."""
    key = search_key(entry.name)
    title = search_key(re.sub(r"\s*\([^)]*\)$", "", article))
    extra = [w for w in title.split() if w not in key.split()]
    return " ".join([key, *extra])


def build(wiki, session, overrides):
    config = overrides["current_serie_a"]
    if len(config) != 20:
        raise RuntimeError(f"current_serie_a deve elencare 20 club, ne ha {len(config)}.")
    print(f"1/4 Rose al {SNAPSHOT}…")
    squads, sources = read_squads(wiki, config)
    print(f"2/4 Schede di {sum(len(s) for _, _, s in squads)} calciatori…")
    raw, doubts = collect(wiki, squads)
    print("3/4 Squadre delle carriere…")
    labels = resolve_teams(wiki, raw)
    apply_cutoff(wiki, raw, labels)
    check_careers(raw, doubts)

    serie_a = {club_id: name for club_id, name, _ in squads}
    aliases = {name: club_id for club_id, name in serie_a.items()}
    teams = {club_id for p in raw.values() for _, club_id, _ in p["career"] if club_id} | set(serie_a)
    print(f"4/4 Dettagli di {len(teams)} club da Wikidata…")
    club_info = fetch_clubs_info(session, teams)

    players, clubs, popularity = {}, {}, {}
    for club_id in teams:
        meta = club_info.get(club_id, {"name": "", "country": "INT", "links": 0, "colors": []})
        is_current = club_id in serie_a
        if not (is_current or club_id in overrides.get("clubs", {})) and meta["links"] < MIN_CLUB_LINKS:
            continue
        clubs[club_id] = {
            "name": serie_a.get(club_id) or labels[club_id],
            "country": meta["country"], "is_current_serie_a": is_current,
            "colors": two_colors(club_id, meta["colors"]), "difficulty_tier": 1, "valid_players": [],
        }
        popularity[club_id] = meta["links"]

    for player_id, p in raw.items():
        entry = p["entry"]
        players[player_id] = {"name": entry.name, "search_key": search_name(entry, p["article"]),
                              "current_club_id": p["club"], "nationality": FIFA.get(entry.nation, entry.nation)}
        for club_id in sorted({c for _, c, _ in p["career"] if c} | {p["club"]}):
            if club_id in clubs:
                clubs[club_id]["valid_players"].append(player_id)

    for club_id in [c for c, v in clubs.items() if not v["is_current_serie_a"]
                    and len(v["valid_players"]) < 2 and popularity[c] < MIN_SINGLE_LINKS]:
        del clubs[club_id]

    assign_tiers(clubs, popularity)
    apply_overrides(players, clubs, overrides, aliases)
    # Chi è stato tolto dagli override non è più un caso da controllare.
    gone = tuple(f"{p['entry'].name} ({p['club_name']})" for q, p in raw.items() if q not in players)
    doubts = {title: [r for r in rows if not (gone and r.startswith(gone))] for title, rows in doubts.items()}
    return players, clubs, sources, {title: rows for title, rows in doubts.items() if rows}


def finalize(players, clubs, sources):
    clubs = {k: v for k, v in clubs.items() if v["valid_players"]}
    for v in clubs.values():
        v["valid_players"] = sorted(set(v["valid_players"]))
    return {
        "meta": {
            "season": "2026/2027", "updated_at": SNAPSHOT, "source": "wikipedia",
            "license": "CC BY-SA 4.0", "attribution": "Rose e carriere: Wikipedia in italiano; club: Wikidata",
            "total_players": len(players), "total_clubs": len(clubs), "pages": sources,
        },
        "players": dict(sorted(players.items())),
        "clubs": dict(sorted(clubs.items())),
    }


def report(doubts):
    lines = [f"# Casi da controllare (rose al {SNAPSHOT})", "",
             "Generato da `tools/build_db.py`. Si correggono con `tools/overrides.json`.", ""]
    for title, rows in doubts.items():
        lines += [f"## {title} ({len(rows)})", "", *[f"- {r}" for r in sorted(rows)], ""]
    return "\n".join(lines)


def problems(db, min_squad=18, min_players=450):
    """Controlli minimi: meglio non sovrascrivere un database buono con uno rotto."""
    found = []
    current = {q: 0 for q, c in db["clubs"].items() if c["is_current_serie_a"]}
    if len(current) != 20:
        found.append(f"club di Serie A con giocatori: {len(current)}/20")
    for p in db["players"].values():
        if p["current_club_id"] in current:
            current[p["current_club_id"]] += 1
    thin = [db["clubs"][q]["name"] for q, n in current.items() if n < min_squad]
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
    parser.add_argument("--cache", type=Path, help="cartella in cui conservare le risposte di Wikipedia")
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--force", action="store_true", help="scrive anche se i controlli falliscono")
    args = parser.parse_args()

    overrides = json.loads(args.overrides.read_text(encoding="utf-8"))
    wiki = wikipedia.Wiki(user_agent(), args.cache)
    players, clubs, sources, doubts = build(wiki, make_session(), overrides)
    db = finalize(players, clubs, sources)
    issues = problems(db)
    for issue in issues:
        print(f"CONTROLLO: {issue}", file=sys.stderr)
    if issues and not args.force:
        sys.exit("Database non scritto. Correggere overrides.json oppure usare --force.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(args.output)
    args.report.write_text(report(doubts), encoding="utf-8")
    for title, rows in doubts.items():
        print(f"DA CONTROLLARE: {title}: {len(rows)}")
    print(f"Scritto {args.output}: {db['meta']['total_players']} calciatori, {db['meta']['total_clubs']} club.")


if __name__ == "__main__":
    main()
