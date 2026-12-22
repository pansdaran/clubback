"""Rose e carriere dalla Wikipedia in italiano (CC BY-SA 4.0), tramite l'API ufficiale."""
import hashlib
import json
import re
import sys
import time
from collections import namedtuple

import mwparserfromhell
import requests

API = "https://it.wikipedia.org/w/api.php"
SquadEntry = namedtuple("SquadEntry", "name title nation departed")
Stint = namedtuple("Stint", "years kind team")  # kind: "name" (da espandere) o "title"


class Wiki:
    """Client API educato: rispetta Retry-After e, se richiesto, salva le risposte su disco."""

    def __init__(self, user_agent, cache=None):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent
        self.cache = cache

    def get(self, params):
        params = {"format": "json", "formatversion": 2, "maxlag": 5, **params}
        path = None
        if self.cache:
            digest = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()
            path = self.cache / f"{digest}.json"
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        for attempt in range(8):
            res = self.session.post(API, data=params, timeout=90)
            wait = int(res.headers.get("Retry-After") or 5 * 2 ** attempt)
            if res.status_code == 200:
                data = res.json()
                if data.get("error", {}).get("code") not in ("maxlag", "ratelimited"):
                    if "error" in data:
                        raise RuntimeError(f"Wikipedia: {data['error'].get('info')}")
                    if path:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    time.sleep(1)
                    return data
            elif res.status_code not in (429, 500, 502, 503, 504):
                res.raise_for_status()
            if wait > 600:
                break
            print(f"  Wikipedia chiede di attendere {wait}s…", file=sys.stderr, flush=True)
            time.sleep(wait + 1)
        raise RuntimeError("Wikipedia non risponde: riprovare più tardi.")

    def snapshot(self, title, at):
        """Testo di una voce com'era alla data indicata (ISO 8601)."""
        page = self.get({"action": "query", "prop": "revisions", "titles": title, "redirects": 1,
                         "rvprop": "content|timestamp|ids", "rvslots": "main", "rvstart": at,
                         "rvdir": "older", "rvlimit": 1})["query"]["pages"][0]
        if "revisions" not in page:
            raise RuntimeError(f"Voce mancante o non ancora esistente al {at[:10]}: {title}")
        rev = page["revisions"][0]
        return {"title": page["title"], "revid": rev["revid"], "timestamp": rev["timestamp"],
                "text": rev["slots"]["main"]["content"]}

    def pages(self, titles, content=False):
        """{titolo richiesto: {title, qid, text}}; le voci inesistenti non compaiono."""
        result, titles = {}, sorted(set(titles))
        for i in range(0, len(titles), 50):
            batch = titles[i:i + 50]
            params = {"action": "query", "titles": "|".join(batch), "redirects": 1,
                      "prop": "revisions|pageprops" if content else "pageprops", "ppprop": "wikibase_item"}
            if content:
                params.update(rvprop="content", rvslots="main")
            found, aliases, extra = {}, {}, {}
            while True:
                data = self.get({**params, **extra})
                query = data["query"]
                for row in query.get("normalized", []) + query.get("redirects", []):
                    aliases[row["from"]] = row["to"]
                for page in query["pages"]:
                    if page.get("missing") or page.get("invalid"):
                        continue
                    entry = found.setdefault(page["title"], {"title": page["title"], "qid": None, "text": None})
                    entry["qid"] = entry["qid"] or page.get("pageprops", {}).get("wikibase_item")
                    if "revisions" in page:
                        entry["text"] = page["revisions"][0]["slots"]["main"]["content"]
                if "continue" not in data:
                    break
                extra = data["continue"]
            for title in batch:
                target, seen = title, set()
                while target in aliases and target not in seen:
                    seen.add(target)
                    target = aliases[target]
                if target in found:
                    result[title] = found[target]
        return result

    def team_articles(self, names):
        """'Inter' -> 'Football Club Internazionale Milano', con il template {{Calcio Inter}}."""
        result, names = {}, sorted(set(names))
        for i in range(0, len(names), 40):
            batch = names[i:i + 40]
            text = "\n@@\n".join("{{Calcio %s|N}}" % n for n in batch)
            out = self.get({"action": "expandtemplates", "text": text, "prop": "wikitext"})
            parts = out["expandtemplates"]["wikitext"].split("\n@@\n")
            if len(parts) != len(batch):
                raise RuntimeError("Risposta inattesa espandendo i template delle squadre.")
            for name, part in zip(batch, parts):
                link = re.match(r"\s*\[\[([^|\]:#][^|\]#]*)", part)
                result[name] = link.group(1).strip() if link else None
        return result


def _strip_noise(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<ref[^>]*/>", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.S)
    text = text.replace("{{!}}", " ")
    # Template solo tipografici: si tiene il contenuto.
    return re.sub(r"\{\{\s*(?:TA|nowrap|Nowrap|small)\s*\|([^{}]*)\}\}", r"\1", text)


def _link(value):
    """(titolo, testo mostrato) da '[[Titolo|testo]]' o da testo semplice (titolo None)."""
    value = value.replace("'''", "").replace("''", "").strip()
    link = re.search(r"\[\[([^|\]]+)(?:\|([^\]]*))?\]\]", value)
    if link:
        title = link.group(1).split("#")[0].strip()
        return title, (link.group(2) or title).strip()
    return None, re.sub(r"\{\{.*?\}\}", "", value).strip()


def parse_squad(wikitext):
    """Voci {{Calciatore in rosa}}. Il corsivo indica chi ha lasciato il club."""
    squad = []
    for tpl in mwparserfromhell.parse(wikitext).filter_templates():
        if str(tpl.name).strip().lower() != "calciatore in rosa" or not tpl.has("nome"):
            continue
        raw = _strip_noise(str(tpl.get("nome").value)).strip()
        number = str(tpl.get("n").value).strip() if tpl.has("n") else ""
        title, name = _link(raw)
        name = re.sub(r"\s*\([^)]*\)$", "", name)
        if name:
            nation = str(tpl.get("nazione").value).strip() if tpl.has("nazione") else ""
            squad.append(SquadEntry(name, title, nation, raw.startswith("''") or number.startswith("''")))
    return squad


def _team(value):
    value = value.replace("→", "").strip()
    template = re.search(r"\{\{\s*[Cc]alcio ([^|}]+)", value)
    if template:
        return "name", template.group(1).strip()
    title, name = _link(value)
    if title:
        return "title", title
    return "name", re.sub(r"\s*\([^)]*\)$", "", name).strip()


def parse_career(wikitext):
    """Sole squadre maggiori (campo 'Squadre' di {{Sportivo}}): le giovanili sono a parte.

    None se la scheda manca o ha un formato non riconosciuto.
    """
    code = mwparserfromhell.parse(_strip_noise(wikitext))
    for box in code.filter_templates():
        if str(box.name).strip().lower() != "sportivo" or not box.has("Squadre"):
            continue
        stints = []
        for career in box.get("Squadre").value.filter_templates(recursive=False):
            if str(career.name).strip().lower() != "carriera sportivo":
                continue
            if career.has("sport") and str(career.get("sport").value).strip().lower() != "calcio":
                continue
            cells = [str(p.value).strip() for p in career.params if not p.showkey]
            while cells and not cells[-1]:
                cells.pop()
            # Terne: anni, squadra, presenze (l'ultima cella può mancare).
            for i in range(0, len(cells) - 1, 3):
                if not re.match(r"\s*(\?|(19|20)\d\d)", cells[i]):
                    return None
                kind, team = _team(cells[i + 1])
                if team:
                    stints.append(Stint(cells[i], kind, team))
        return stints or None
    return None
