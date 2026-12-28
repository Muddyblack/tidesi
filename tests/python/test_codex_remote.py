import json
import unittest
from unittest import mock

import _support  # noqa: F401  (sys.path)
from tidesi import collect
from tidesi.contract import finalize
from tidesi.http import HttpResult
from tidesi.normalize import normalize
from tidesi.providers import codex_remote


def row(name, online=True, **extra):
    return {
        "env_id": "env_secret",
        "installation_id": "install_secret",
        "display_name": name,
        "online": online,
        "busy": False,
        "os": "Linux",
        "os_version": "1.0",
        "client_name": "Codex Desktop",
        "client_version": "2.0",
        "last_seen_at": "2026-12-28T12:19:11.674509Z",
        **extra,
    }


def page(items, cursor=None):
    return HttpResult(200, json.dumps({"items": items, "cursor": cursor}))


class CodexRemoteFetchTest(unittest.TestCase):
    def fetch(self, *replies):
        with mock.patch.object(codex_remote, "fetch_json", side_effect=list(replies)) as fetch:
            return codex_remote.get_environments("token", "acct"), fetch

    def test_keeps_only_shown_fields_and_sorts_online_first(self):
        devices, fetch = self.fetch(page([row("b", online=False), row("a")]))
        self.assertEqual([d["name"] for d in devices], ["a", "b"])
        self.assertNotIn("secret", json.dumps(devices))
        self.assertEqual(fetch.call_args.kwargs["headers"]["chatgpt-account-id"], "acct")

    def test_follows_the_cursor(self):
        devices, fetch = self.fetch(page([row("a")], "next +/"), page([row("b")]))
        self.assertEqual([d["name"] for d in devices], ["a", "b"])
        self.assertTrue(fetch.call_args.args[0].endswith("?cursor=next+%2B%2F"))

    def test_endless_cursor_stops(self):
        _, fetch = self.fetch(*[page([row("a")], "again")] * codex_remote.MAX_PAGES)
        self.assertEqual(fetch.call_count, codex_remote.MAX_PAGES)

    def test_failures_and_unexpected_shapes_are_unavailable(self):
        for reply in (HttpResult(0, ""), HttpResult(401, "{}"), HttpResult(200, "<html>"), HttpResult(200, "[]"), HttpResult(200, "{}")):
            with self.subTest(reply=(reply.status, reply.body)):
                self.assertIsNone(self.fetch(reply)[0])

    def test_collector_asks_only_with_a_codex_login(self):
        with mock.patch.object(collect, "get_codex_environments") as get:
            self.assertIsNone(collect._codex_devices_in_background("", "")())
        get.assert_not_called()


class CodexRemoteTabTest(unittest.TestCase):
    def tab(self, devices):
        raw = {"id": "openai", "now": 1, "inputs": {"credentials": {"codexLoggedIn": True}, "remote": devices}}
        return finalize(normalize(raw))["details"]["remote"]

    def test_online_busy_and_offline_rows(self):
        tab = self.tab(
            [
                {"name": "desk", "online": True, "busy": True, "app": "Codex Desktop 2.0", "os": "Linux 1.0"},
                {"name": "laptop", "online": False, "lastSeenAt": "2026-12-28T12:19:11.674509Z"},
            ]
        )
        self.assertEqual(tab["state"], "online")
        self.assertEqual(tab["detail"], "1 online · 2 devices")
        self.assertEqual([r["state"] for r in tab["instances"]], ["busy", "offline"])
        self.assertEqual(tab["instances"][0]["detail"], "Online · Codex Desktop 2.0 · Linux 1.0")
        self.assertTrue(tab["instances"][1]["detail"].startswith("Offline · last seen "))
        self.assertIn("detailI18n", tab["instances"][0])

    def test_all_offline(self):
        tab = self.tab([{"name": "desk", "online": False}])
        self.assertEqual((tab["state"], tab["detail"]), ("offline", "0 online · 1 device"))

    def test_empty_list_is_distinct_from_unavailable(self):
        tab = self.tab([])
        self.assertEqual(tab["state"], "off")
        self.assertEqual(tab["instances"], [])
        self.assertIn("No devices", tab["detail"])
        self.assertIsNone(self.tab(None))


if __name__ == "__main__":
    unittest.main()
