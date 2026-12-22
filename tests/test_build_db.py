"""Prova build_db.py senza rete: python3 -m unittest discover -s tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_db  # noqa: E402

OVERRIDES = json.loads((build_db.OVERRIDES).read_text(encoding="utf-8"))


def v(value):
    return {"value": value}


def e(q):
    return v("http://www.wikidata.org/entity/" + q)


def fake_sparql(_session, query):
    titles = [c["itwiki"] for c in OVERRIDES["current_serie_a"]]
    if "schema:about" in query:
        return [{"club": e(f"Q{100 + i}"), "title": v(t)} for i, t in enumerate(titles)]
    if "SELECT DISTINCT ?p" in query:
        return [{"p": e("Q1")}, {"p": e("Q2")}]
    if "SELECT DISTINCT ?team" in query:
        return [{"team": e("Q107")}, {"team": e("Q500")}, {"team": e("Q501")},
                {"team": e("Q502"), "parent": e("Q500")}]
    if "?team ?start ?end" in query:
        return [
            # Nazionale ancora "aperta": non deve diventare il club attuale.
            {"p": e("Q1"), "team": e("Q900"), "start": v("2025-03-01")},
            {"p": e("Q1"), "team": e("Q107"), "start": v("2024-07-01")},
            {"p": e("Q1"), "team": e("Q502"), "start": v("2020-07-01"), "end": v("2024-06-30")},
            {"p": e("Q1"), "team": e("Q501"), "start": v("2019-07-01"), "end": v("2020-06-30")},
            # Q2 ha lasciato la Serie A: l'appartenenza più recente è estera.
            {"p": e("Q2"), "team": e("Q107"), "start": v("2021-07-01")},
            {"p": e("Q2"), "team": e("Q500"), "start": v("2026-07-01")},
        ]
    if "?pLabel" in query:
        return [{"p": e("Q1"), "pLabel": v("Zoë Đorđević-Test"), "nat": v("SRB")}]
    names = {"Q500": "Old Club", "Q501": "Old Club U-19"}
    return [{"c": e(q), "cLabel": v(names.get(q, q + " FC")), "links": v("30"), "f": v("ITA"), "colors": v("FF0000")}
            for q in [f"Q{100 + i}" for i in range(20)] + list(names) if f"wd:{q}" in query]


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.original = build_db.sparql
        build_db.sparql = fake_sparql

    def tearDown(self):
        build_db.sparql = self.original

    def test_pipeline(self):
        db = build_db.finalize(*build_db.build(None, OVERRIDES))
        self.assertEqual(list(db["players"]), ["Q1"])
        self.assertEqual(db["players"]["Q1"]["search_key"], "zoe dordevic test")
        self.assertEqual(db["players"]["Q1"]["current_club_id"], "Q107")
        self.assertIn("Q500", db["clubs"])
        self.assertNotIn("Q501", db["clubs"], "le giovanili vanno escluse")
        self.assertEqual(db["clubs"]["Q107"]["difficulty_tier"], 1)
        self.assertEqual(db["clubs"]["Q107"]["name"], "Inter")
        self.assertEqual(db["clubs"]["Q107"]["colors"], ["#0a4ea3", "#111111"])
        self.assertTrue(build_db.problems(db), "un database minuscolo non deve passare i controlli")

    def test_roster_mode(self):
        original = build_db.resolve_players
        build_db.resolve_players = lambda _s, names: {"Zoë": "Q1"}
        try:
            roster = [{"name": "Zoë", "current_club": "Lazio", "former": ["Old Club"]},
                      {"name": "Ignoto Uno", "current_club": "Inter"}]
            db = build_db.finalize(*build_db.build(None, OVERRIDES, roster))
        finally:
            build_db.resolve_players = original
        self.assertEqual(db["players"]["Q1"]["current_club_id"], "Q109")
        self.assertIn("X-ignoto-uno", db["players"])
        self.assertIn("Q1", db["clubs"]["Q500"]["valid_players"])

    def test_current_club_rules(self):
        stint = lambda team, start="", preferred=False: {"team": team, "start": start, "end": "", "preferred": preferred}
        self.assertIsNone(build_db.current_club([stint("A")], {"A"}), "voce senza data: non fidarsi")
        self.assertIsNone(build_db.current_club([stint("A", "2009-01-01")], {"A"}))
        self.assertEqual(build_db.current_club([stint("A", preferred=True), stint("B", "2025-01-01")], {"A"}), "A")
        self.assertIsNone(build_db.current_club([stint("A", "2022-01-01"), stint("B", "2025-01-01")], {"A"}))

    def test_overrides_win(self):
        players, clubs = build_db.build(None, OVERRIDES)
        build_db.apply_overrides(players, clubs, {
            "add_career": [{"player": "Zoe Dordevic Test", "club": "Lazio"}],
            "clubs": {"Old Club": {"difficulty_tier": 3}},
        }, {"Lazio": "Q109"})
        self.assertIn("Q1", clubs["Q109"]["valid_players"])
        self.assertEqual(clubs["Q500"]["difficulty_tier"], 3)
        build_db.apply_overrides(players, clubs, {"transfers": [{"player": "Q1", "to": "Old Club"}]})
        self.assertNotIn("Q1", players)
        self.assertTrue(all("Q1" not in c["valid_players"] for c in clubs.values()))


if __name__ == "__main__":
    unittest.main()
