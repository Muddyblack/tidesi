"""Claude Desktop's plan-usage history as the Claude row's fallback (issue #115)."""

import unittest
from unittest import mock

from _support import IsolatedHomeTest
from tidesi import collect
from tidesi.normalize.claude import normalize_claude
from tidesi.providers import claude_desktop

ORG = "ef97e2eb-db28-4422-9ec4-b70e15a3c090"
OTHER_ORG = "00000000-0000-0000-0000-000000000000"
NOW = 1_796_382_000.0  # seconds
NOW_MS = NOW * 1000
HISTORY = ".config/Claude/plan-usage-history.json"


def sample(minutes_ago, org=ORG, **u):
    return {"t": int(NOW_MS - minutes_ago * 60_000), "org": org, "u": u}


class PlanUsageTest(IsolatedHomeTest):
    def history(self, *samples, version=2):
        self.write(HISTORY, {"version": version, "samples": list(samples)})

    def test_newest_sample_of_the_organisation_in_the_usage_api_shape(self):
        self.history(
            sample(40, fh=10, sd=50),
            sample(5, fh=20, sd=53, sn=7),
            sample(1, org=OTHER_ORG, fh=99, sd=99),
        )
        found = claude_desktop.plan_usage(ORG, NOW_MS)
        self.assertEqual(found["sampledAt"], int(NOW_MS - 5 * 60_000))
        usage = found["usage"]
        self.assertEqual(usage["five_hour"], {"utilization": 20, "resets_at": None})
        self.assertEqual(usage["seven_day"], {"utilization": 53, "resets_at": None})
        self.assertEqual(
            usage["limits"],
            [{"kind": "weekly_scoped", "group": "weekly", "percent": 7, "resets_at": None, "scope": {"model": {"display_name": "Sonnet"}}}],
        )

    def test_without_a_known_organisation_the_newest_sample_wins(self):
        self.history(sample(5, fh=20, sd=53), sample(1, org=OTHER_ORG, fh=30, sd=60))
        self.assertEqual(claude_desktop.plan_usage("", NOW_MS)["usage"]["five_hour"]["utilization"], 30)

    def test_a_stale_sample_is_not_current_usage(self):
        self.history(sample(61, fh=20, sd=53))
        self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))

    def test_first_format_samples_carry_no_organisation_and_still_count(self):
        self.history({"t": int(NOW_MS - 60_000), "org": None, "u": {"fh": 4}})
        self.assertEqual(claude_desktop.plan_usage(ORG, NOW_MS)["usage"]["five_hour"]["utilization"], 4)

    def test_windows_msix_install_is_read_from_its_package_folder(self):
        msix = "AppData/Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude/plan-usage-history.json"
        self.write(msix, {"version": 2, "samples": [sample(1, fh=33)]})
        with mock.patch.object(claude_desktop.paths, "IS_WINDOWS", False):
            self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))
        with mock.patch.object(claude_desktop.paths, "IS_WINDOWS", True):
            self.assertEqual(claude_desktop.plan_usage(ORG, NOW_MS)["usage"]["five_hour"]["utilization"], 33)

    def test_missing_or_malformed_files_are_no_usage(self):
        self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))
        self.write(HISTORY, "not json")
        self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))
        self.write(HISTORY, {"version": 2, "samples": [{"t": "x", "u": {"fh": 1}}, {"t": NOW_MS, "u": "x"}, 5]})
        self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))
        self.history(sample(1, fh=True, sd="50"))
        self.assertIsNone(claude_desktop.plan_usage(ORG, NOW_MS))


def raw(desktop, credentials=None):
    return {
        "id": "claude",
        "now": NOW,
        "inputs": {
            "credentials": credentials or {},
            "oauthAccount": {"accountUuid": "acct", "organizationUuid": ORG, "emailAddress": "a@example.com"},
            "usage": None,
            "usageError": "",
            "desktopUsage": desktop,
            "orgUsage": None,
            "settings": {},
            "stats": {},
            "status": None,
            "remote": [],
        },
    }


class NormalizeTest(unittest.TestCase):
    def test_desktop_usage_fills_the_row_when_claude_code_is_not_logged_in(self):
        desktop = {
            "usage": {"five_hour": {"utilization": 20, "resets_at": None}, "seven_day": {"utilization": 53, "resets_at": None}},
            "sampledAt": NOW_MS - 60_000,
        }
        r = normalize_claude(raw(desktop))
        self.assertTrue(r["ok"])
        self.assertEqual(r["summary"]["pct"], 20)
        self.assertEqual(str(r["summary"]["detail"]), "via Claude Desktop")
        self.assertEqual(r["details"]["weekly"]["pct"], 53)
        self.assertEqual(r["details"]["usageSource"], "claude-desktop")
        self.assertEqual(r["details"]["usageSampledAt"], NOW - 60)
        self.assertEqual(r["historyValues"], {"s": 20, "w": 53})

    def test_without_desktop_usage_it_is_still_not_logged_in(self):
        r = normalize_claude(raw(None))
        self.assertFalse(r["ok"])

    def test_a_claude_code_login_outranks_the_desktop_reading(self):
        creds = {"claudeAiOauth": {"accessToken": "tok"}}
        desktop = {"usage": {"five_hour": {"utilization": 20}}, "sampledAt": NOW_MS}
        r = normalize_claude(raw(desktop, creds))
        # The API answered nothing, and that is what is reported: the desktop
        # reading is only for when there is no login to ask with.
        self.assertFalse(r["ok"])
        self.assertEqual(r["details"]["usageSource"], "api")


class CollectTest(IsolatedHomeTest):
    def setUp(self):
        super().setUp()
        for patch in (
            mock.patch.object(collect, "provider_status", return_value=None),
            mock.patch.object(collect, "remote_sessions", return_value=[]),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_no_claude_code_login_reads_claude_desktop(self):
        self.write(".claude.json", {"oauthAccount": {"accountUuid": "acct", "organizationUuid": ORG}})
        self.write(HISTORY, {"version": 2, "samples": [sample(2, fh=20, sd=53)]})
        inputs = collect.collect_claude(NOW)["inputs"]
        self.assertEqual(inputs["desktopUsage"]["usage"]["five_hour"]["utilization"], 20)
        self.assertEqual(inputs["oauthAccount"]["organizationUuid"], ORG)
        self.assertTrue(normalize_claude(collect.collect_claude(NOW))["ok"])

    def test_nothing_installed_reads_nothing(self):
        inputs = collect.collect_claude(NOW)["inputs"]
        self.assertIsNone(inputs["desktopUsage"])
        self.assertEqual(inputs["oauthAccount"], {})


if __name__ == "__main__":
    unittest.main()
