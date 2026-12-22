"""Prova il generatore senza rete: python3 -m unittest discover -s tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_db  # noqa: E402
import wikipedia  # noqa: E402

OVERRIDES = json.loads(build_db.OVERRIDES.read_text(encoding="utf-8"))
CLUBS = OVERRIDES["current_serie_a"]
INTER = next(i for i, c in enumerate(CLUBS) if c["name"] == "Inter")

SQUAD = """
{{Calciatore in rosa|n=1|nazione=SRB|ruolo=P|nome=[[Zoë Đorđević (calciatore 2000)|Zoë Đorđević]]}}
{{Calciatore in rosa|n=''2''|nazione=ITA|ruolo=D|nome=''[[Ceduto Via]]''}}<ref name=c>Ceduto.</ref>
{{Calciatore in rosa|n=3|nazione=NLD|ruolo=A|nome=Senza Voce<ref name=a/>}}
"""

CAREER = """{{Sportivo
|SquadreGiovanili = {{Carriera sportivo |sport = calcio |2015-2018|Vivaio| }}
|Squadre = {{Carriera sportivo
 |sport = calcio |pos = G
 |2019-2021|Old Club|10 (1)<ref name="x">{{cita web|url=a|titolo=b}}</ref>
 |{{TA|2021-2022}}|{{TA|→ [[Other Club Article|Other]]}}|3 (0)
 |2022|→ Old Club U19|1 (0)
 |2024-|Inter|0 (0)
 |2026-|Later Club|0 (0)
}}
|SquadreNazionali = {{Carriera sportivo |2020|Nazionale|1 (0)}}
}}"""
# Allo SNAPSHOT l'ultima tappa non c'era ancora.
OLD_CAREER = CAREER.replace(" |2026-|Later Club|0 (0)\n", "")


class FakeWiki:
    def pages(self, titles, content=False):
        out = {}
        for t in titles:
            if t in [c["itwiki"] for c in CLUBS]:
                out[t] = {"title": t, "qid": f"Q{100 + [c['itwiki'] for c in CLUBS].index(t)}", "text": None}
            elif t.startswith("Zoë"):
                out[t] = {"title": t, "qid": "Q1", "text": CAREER}
            elif t in ("Old Club Article", "Other Club Article", "Later Club Article"):
                out[t] = {"title": t, "qid": {"Old": "Q500", "Oth": "Q501", "Lat": "Q502"}[t[:3]], "text": None}
        return out

    def snapshot(self, title, at):
        if title.startswith("Zoë"):
            return {"title": title, "revid": 1, "timestamp": at, "text": OLD_CAREER}
        text = SQUAD if title.startswith(CLUBS[INTER]["itwiki"]) else ""
        return {"title": title, "revid": 1, "timestamp": at, "text": text}

    def team_articles(self, names):
        inter = CLUBS[INTER]["itwiki"]
        return {n: inter if n == "Inter" else f"{n} Article" for n in names}


def fake_clubs_info(_session, ids):
    return {q: {"name": q, "country": "ITA", "links": 30, "colors": []} for q in ids}


class ParserTest(unittest.TestCase):
    def test_squad(self):
        squad = wikipedia.parse_squad(SQUAD)
        self.assertEqual([e.name for e in squad], ["Zoë Đorđević", "Ceduto Via", "Senza Voce"])
        self.assertEqual([e.departed for e in squad], [False, True, False])
        self.assertEqual(squad[0].title, "Zoë Đorđević (calciatore 2000)")
        self.assertIsNone(squad[2].title)

    def test_career(self):
        teams = [s.team for s in wikipedia.parse_career(CAREER)]
        self.assertEqual(teams, ["Old Club", "Other Club Article", "Old Club U19", "Inter", "Later Club"])
        self.assertIsNone(wikipedia.parse_career("{{Sportivo|Squadre={{Carriera sportivo}}}}"))
        self.assertIsNone(wikipedia.parse_career("Nessuna scheda"))


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.original = build_db.fetch_clubs_info
        build_db.fetch_clubs_info = fake_clubs_info

    def tearDown(self):
        build_db.fetch_clubs_info = self.original

    def test_pipeline(self):
        players, clubs, sources, doubts = build_db.build(FakeWiki(), None, OVERRIDES)
        db = build_db.finalize(players, clubs, sources)
        self.assertEqual(set(db["players"]), {"Q1", "X-senza-voce"}, "chi è stato ceduto è escluso")
        self.assertEqual(db["players"]["Q1"]["current_club_id"], f"Q{100 + INTER}")
        self.assertEqual(db["players"]["X-senza-voce"]["nationality"], "NED")
        self.assertIn("Q500", db["clubs"])
        self.assertIn("Q501", db["clubs"])
        self.assertNotIn("Q502", db["clubs"], "tappa successiva allo SNAPSHOT")
        self.assertEqual(db["clubs"][f"Q{100 + INTER}"]["name"], "Inter")
        self.assertEqual(db["meta"]["updated_at"], "2026-09-30")
        self.assertEqual(len(db["meta"]["pages"]), 20)
        self.assertIn("Senza Voce (Inter)", "\n".join(sum(doubts.values(), [])))
        self.assertTrue(build_db.problems(db), "un database minuscolo non deve passare i controlli")

    def test_overrides_win(self):
        players, clubs, _, _ = build_db.build(FakeWiki(), None, OVERRIDES)
        lazio = next(q for q, c in clubs.items() if c["name"] == "Lazio")
        build_db.apply_overrides(players, clubs, {
            "add_career": [{"player": "Zoe Dordevic", "club": "Lazio"}],
            "clubs": {"Q500": {"difficulty_tier": 3}},
        })
        self.assertIn("Q1", clubs[lazio]["valid_players"])
        self.assertEqual(clubs["Q500"]["difficulty_tier"], 3)
        build_db.apply_overrides(players, clubs, {"transfers": [{"player": "Q1", "to": "Q500"}]})
        self.assertNotIn("Q1", players)


if __name__ == "__main__":
    unittest.main()
