"""The materialized contribution table is the envelope's fast path.

These tests pin the SQL path to the same contract the full-row fallback
produces, and prove the envelope never materializes every row when the
contribution table is available.
"""

import datetime
import tempfile
import unittest
from unittest import mock

import _support  # noqa: F401 — puts the backend package on sys.path
from _support import seed_session_index
from tidesi import config, envelope
from tidesi.session_index import _accumulate_group, _row_cost_groups, project_groups_from_rows, usage_only_groups


def _fallback_spend(sessions):
    """The old full-row path, kept as the reference implementation."""
    return {
        "actual": _accumulate_group(
            (group[2:] for session in sessions for group in _row_cost_groups(session, "actual") if group[0] == "api"),
            "actual",
        ),
        "estimated": _accumulate_group(
            (group[2:] for session in sessions for group in _row_cost_groups(session, "estimated") if group[0] == "api"),
            "estimated",
        ),
        "subscription": _accumulate_group(
            (group[2:] for session in sessions for group in _row_cost_groups(session, "estimated") if group[0] == "subscription"),
            "estimated",
        ),
        "subscriptionActual": _accumulate_group(
            (group[2:] for session in sessions for group in _row_cost_groups(session, "actual") if group[0] == "subscription"),
            "actual",
        ),
        "usageOnly": usage_only_groups(sessions),
        "byProject": project_groups_from_rows(sessions),
    }


class LocalSpendAggregatesTest(unittest.TestCase):
    def _spend(self, sessions):
        with tempfile.TemporaryDirectory() as directory:
            seed_session_index(directory, sessions)
            with mock.patch.object(config, "cache_dir", return_value=directory):
                return envelope._local_spend()

    def test_sql_path_matches_the_full_row_fallback(self):
        sessions = [
            {"provider": "opencode", "source": "opencode", "costUSD": 0.42, "costStatus": "exact", "costProvenance": "actual"},
            {"provider": "cline", "source": "cline", "costUSD": 0.13, "costStatus": "partial", "costProvenance": "estimated"},
            {
                "provider": "claude",
                "source": "claude",
                "costUSD": 12.0,
                "costStatus": "exact",
                "costProvenance": "estimated",
                "costBilling": "subscription",
            },
        ]
        self.assertEqual(self._spend(sessions), _fallback_spend(sessions))

    def test_multi_provider_opencode_splits_tokens_across_rollups(self):
        sessions = [
            {
                "provider": "opencode",
                "source": "opencode",
                "costUSD": 0.55,
                "costStatus": "exact",
                "costProvenance": "actual",
                "lastActivityAt": 1_789_046_340,
                "tokens": 300,
                "providerCosts": {
                    "ollama-cloud": {"costUSD": 0.42, "costStatus": "exact", "costProvenance": "actual"},
                    "openai": {"costUSD": 0.13, "costStatus": "exact", "costProvenance": "actual"},
                },
            }
        ]
        # The index buckets by local day, so derive the expected date the same way.
        day = datetime.datetime.fromtimestamp(1_789_046_340).strftime("%Y-%m-%d")
        spend = self._spend(sessions)
        self.assertEqual(spend["actual"]["totalUSD"], 0.55)
        self.assertEqual(
            spend["actual"]["providers"]["ollama-cloud::opencode"]["dailyTokens"],
            [{"date": day, "total": 150}],
        )
        self.assertEqual(
            spend["actual"]["providers"]["openai::opencode"]["dailyTokens"],
            [{"date": day, "total": 150}],
        )

    def test_stale_cache_falls_back_to_full_rows(self):
        import importlib

        storage = importlib.import_module("tidesi.session_index_storage")
        sessions = [
            {"provider": "cline", "source": "cline", "costUSD": 1.0, "costStatus": "exact", "costProvenance": "estimated"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            seed_session_index(directory, sessions)
            with (
                mock.patch.object(config, "cache_dir", return_value=directory),
                mock.patch.object(storage, "_schema_version", lambda: 123456),
                mock.patch("tidesi.sessions.all_session_rows", return_value=sessions) as unpaged,
            ):
                spend = envelope._local_spend()

        self.assertEqual(spend["estimated"]["totalUSD"], 1.0)
        unpaged.assert_called_once_with()

    def test_projects_split_by_tool_day_and_who_pays(self):
        day = "2026-03-18"
        at = datetime.datetime(2026, 3, 18, 12).timestamp()
        base = {"costStatus": "exact", "costProvenance": "estimated", "lastActivityAt": at, "tokens": 100}
        sessions = [
            {**base, "provider": "claude", "source": "claude", "project": "tidesi", "costUSD": 2.0, "costBilling": "subscription"},
            {**base, "provider": "cline", "source": "cline", "project": "tidesi", "costUSD": 1.0},
            {**base, "provider": "cline", "source": "cline", "project": "tidesi", "costUSD": 0.5},
            {**base, "provider": "cline", "source": "cline", "costUSD": 4.0},
        ]
        projects = {p["name"]: p for p in self._spend(sessions)["byProject"]["projects"]}
        self.assertEqual(
            projects["tidesi"]["daily"],
            [
                {"date": day, "source": "claude", "usd": 0.0, "planUSD": 2.0, "tokens": 100, "sessions": 1},
                {"date": day, "source": "cline", "usd": 1.5, "planUSD": 0.0, "tokens": 200, "sessions": 2},
            ],
        )
        self.assertEqual(projects[""]["daily"][0]["usd"], 4.0)

    def test_only_a_folders_own_name_leaves_the_backend(self):
        sessions = [
            {"provider": "cline", "source": "cline", "project": path, "costUSD": 1.0, "costStatus": "exact", "costProvenance": "estimated"}
            for path in ("/home/jane/secret/app", "C:\\Users\\jane\\app", "app/")
        ]
        block = self._spend(sessions)["byProject"]
        self.assertEqual([p["name"] for p in block["projects"]], ["app"])
        self.assertNotIn("jane", str(block))

    def test_corrupt_cache_falls_back_to_full_rows(self):
        sessions = [
            {"provider": "cline", "source": "cline", "costUSD": 1.0, "costStatus": "exact", "costProvenance": "estimated"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            seed_session_index(directory, sessions)
            cache = __import__("pathlib").Path(directory) / "sessions.sqlite3"
            cache.write_bytes(b"not a sqlite database")
            with (
                mock.patch.object(config, "cache_dir", return_value=directory),
                mock.patch("tidesi.sessions.all_session_rows", return_value=sessions) as unpaged,
            ):
                spend = envelope._local_spend()

        self.assertEqual(spend["estimated"]["totalUSD"], 1.0)
        unpaged.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
