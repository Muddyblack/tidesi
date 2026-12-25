"""Shared history: what one machine writes into the folder, and what it takes
from the files of the others."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import _support  # noqa: F401  (sys.path)
from tidesi import historyio, machines, paths

NOW = 1_800_000_000
T = NOW * 1000


def provider(pid="claude", login="8d0e4f11", series=(("session", "s"), ("weekly", "w"))):
    return {"id": pid, "login": {"key": login}, "series": [{"window": window, "key": key} for window, key in series]}


class MachinesTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = os.path.join(self.root, "shared")
        os.mkdir(self.folder)

    def machine(self, name, points, providers, days=(), now=NOW, folder=None):
        """One sync as machine `name`, whose own history holds `points`."""
        home = os.path.join(self.root, name)
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "usage-history-latest.json"), "w", encoding="utf-8") as fh:
            json.dump(points, fh)
        payload = {"folder": folder or self.folder, "providers": providers, "days": list(days)}
        with mock.patch.object(paths, "history_dir", return_value=home), mock.patch.object(machines.platform, "node", return_value=name + ".lan"):
            return machines.sync(payload, now)

    def files(self):
        return sorted(os.listdir(self.folder))

    def test_two_machines_see_each_others_readings_of_the_same_account(self):
        self.machine("laptop", [{"t": T - 1000, "s": 40, "w": 5}], [provider()], [{"date": "2027-01-15", "tokens": 9}])
        desk = self.machine("desk", [{"t": T - 500, "s": 41}], [provider()])
        self.assertEqual(desk["points"], [{"t": T - 1000, "s": 40, "w": 5}])
        self.assertEqual([(m["name"], m["self"]) for m in desk["machines"]], [("desk", True), ("laptop", False)])
        self.assertEqual(desk["machines"][1]["days"], [{"date": "2027-01-15", "tokens": 9}])
        # What was read is not passed on: every file holds its own machine's only.
        laptop = self.machine("laptop", [{"t": T - 1000, "s": 40, "w": 5}], [provider()])
        self.assertEqual(laptop["points"], [{"t": T - 500, "s": 41}])
        self.assertEqual(len(self.files()), 2)

    def test_another_account_is_listed_but_not_joined(self):
        self.machine("laptop", [{"t": T - 1000, "s": 40}], [provider(login="ffffffff")])
        desk = self.machine("desk", [], [provider()])
        self.assertEqual(desk["points"], [])
        self.assertEqual(len(desk["machines"]), 2)

    def test_series_names_are_translated_between_machines(self):
        # The laptop has the account as its second one.
        self.machine("laptop", [{"t": T - 1000, "s@2": 40, "s": 99}], [provider("claude@2", series=(("session", "s@2"),))])
        desk = self.machine("desk", [], [provider()])
        self.assertEqual(desk["points"], [{"t": T - 1000, "s": 40}])

    def test_a_series_without_a_known_login_stays_at_home(self):
        self.machine("laptop", [{"t": T - 1000, "s": 40}], [{"id": "claude", "series": [{"window": "session", "key": "s"}]}])
        with open(os.path.join(self.folder, self.files()[0]), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual((data["series"], data["points"]), ({}, []))

    def test_a_failed_provider_and_an_early_sync_keep_what_was_shared(self):
        points = [{"t": T - 1000, "s": 40}]
        self.machine("laptop", points, [provider()], [{"date": "2027-01-15", "tokens": 9}])
        again = self.machine("laptop", points, [])
        self.assertEqual(again["machines"][0]["days"], [{"date": "2027-01-15", "tokens": 9}])
        self.assertEqual(self.machine("desk", [], [provider()])["points"], points)

    def test_old_points_and_foreign_or_broken_files_are_left_out(self):
        self.machine("laptop", [{"t": T - 40 * 86400_000, "s": 1}, {"t": T - 1000, "s": 2}], [provider()])
        for name, text in {
            "tidesi-broken.json": "{",
            "tidesi-list.json": "[]",
            "tidesi-x.json": '{"tidesi": 1, "id": "../../x"}',
            "notes.json": "{}",
        }.items():
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as fh:
                fh.write(text)
        desk = self.machine("desk", [], [provider()])
        self.assertEqual(desk["points"], [{"t": T - 1000, "s": 2}])
        self.assertEqual(len(desk["machines"]), 2)

    def test_the_newer_of_two_conflicting_copies_counts(self):
        self.machine("laptop", [{"t": T - 1000, "s": 2}], [provider()])
        shutil.copy(os.path.join(self.folder, self.files()[0]), os.path.join(self.folder, "tidesi-conflict.json"))
        self.machine("laptop", [{"t": T - 1000, "s": 2}, {"t": T - 10, "s": 3}], [provider()], now=NOW + 60)
        desk = self.machine("desk", [], [provider()])
        self.assertEqual([p["s"] for p in desk["points"]], [2, 3])
        self.assertEqual(len(desk["machines"]), 2)

    def test_a_missing_share_is_an_error_not_a_new_folder(self):
        for folder in ("", "relative/dir", os.path.join(self.root, "not", "mounted")):
            with self.subTest(folder=folder):
                payload = {"folder": folder, "providers": [], "days": []}
                self.assertIn("error", machines.sync(payload, NOW))
        self.assertFalse(os.path.exists(os.path.join(self.root, "not")))
        self.assertIn("error", machines.sync(None, NOW))
        self.assertTrue(self.machine("desk", [], [], folder=os.path.join(self.folder, "new"))["ok"])

    def test_the_file_names_no_folder_and_no_project(self):
        self.machine("laptop", [{"t": T, "s": 2}], [dict(provider(), label="me@example.com", details={"cwd": "/home/me/secret"})])
        with open(os.path.join(self.folder, self.files()[0]), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("example", text)
        self.assertNotIn("secret", text)


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_cmd(self, command, payload=""):
        return json.loads(historyio.run(command, payload, self.dir))

    def test_notes_are_merged_by_key(self):
        self.assertEqual(self.run_cmd("recall"), {"ok": True, "data": {}})
        self.run_cmd("remember", '{"recap": "2026-03-09"}')
        self.run_cmd("remember", '{"alertsSent": {"claude/session": {"level": 1}}}')
        self.assertEqual(self.run_cmd("recall")["data"], {"recap": "2026-03-09", "alertsSent": {"claude/session": {"level": 1}}})

    def test_nonsense_changes_nothing(self):
        self.run_cmd("remember", '{"a": 1}')
        for payload in ("", "[]", "{"):
            self.assertIn("error", self.run_cmd("remember", payload))
        self.assertEqual(self.run_cmd("recall")["data"], {"a": 1})

    def test_notes_do_not_touch_the_history(self):
        self.run_cmd("autosave", '[{"t":1,"w":40}]')
        self.run_cmd("remember", '{"a": 1}')
        self.assertEqual(self.run_cmd("autoload")["data"], [{"t": 1, "w": 40}])


if __name__ == "__main__":
    unittest.main()
