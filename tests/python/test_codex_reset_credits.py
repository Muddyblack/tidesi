import json
import unittest
from pathlib import Path

from _support import REPO
from tidesi.normalize.openai import normalize_openai

FIXTURE = Path(REPO) / "tests" / "fixtures" / "openai-codex-success.json"


def _chips(credits):
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if credits is not None:
        raw["inputs"]["codex"]["rateLimitResetCredits"] = credits
    r = normalize_openai(raw)
    return r, [c for c in r["account"]["chips"] if c["text"].startswith("↻")]


class CodexResetCreditsTest(unittest.TestCase):
    def test_no_field_means_no_chip(self):
        r, chips = _chips(None)
        self.assertEqual(chips, [])
        self.assertEqual(r["details"]["codex"]["resetCredits"], {"count": 0, "credits": []})

    def test_zero_available_shows_nothing(self):
        self.assertEqual(_chips({"availableCount": 0, "credits": []})[1], [])

    def test_count_only(self):
        r, chips = _chips({"availableCount": 2, "credits": None})
        self.assertEqual([c["text"] for c in chips], ["↻ 2 resets"])
        self.assertEqual(r["details"]["codex"]["resetCredits"]["count"], 2)

    def test_listed_credits_are_sorted_and_redeemed_ones_skipped(self):
        credits = [
            {"status": "available", "title": "Later", "expiresAt": 1790000000},
            {"status": "redeemed", "title": "Used", "expiresAt": 1},
            {"status": "available", "title": "Sooner", "expiresAt": 1786000000},
        ]
        r, chips = _chips({"availableCount": 2, "credits": credits})
        self.assertEqual(chips[0]["text"], "↻ 2 resets")
        self.assertLess(chips[0]["tooltip"].index("Sooner"), chips[0]["tooltip"].index("Later"))
        self.assertNotIn("Used", chips[0]["tooltip"])

    def test_single(self):
        self.assertEqual(_chips({"availableCount": 1})[1][0]["text"], "↻ 1 reset")


if __name__ == "__main__":
    unittest.main()
