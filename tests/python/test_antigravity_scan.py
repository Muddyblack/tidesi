"""Finding the Antigravity language server: its CSRF token from the command
line and its port from the listening sockets — through /proc on Linux and
psutil everywhere else. A stand-in process plays the server."""

import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

try:
    import _support  # noqa: F401  (sys.path)
except ModuleNotFoundError:
    from tests.python import _support  # noqa: F401  (sys.path)
from tidesi.providers import antigravity

try:
    import psutil
except ImportError:
    psutil = None

STAND_IN = (
    "import socket, sys, time\ns = socket.socket()\ns.bind(('127.0.0.1', 0))\ns.listen()\nprint(s.getsockname()[1], flush=True)\ntime.sleep(60)\n"
)


class AntigravityScanTest(unittest.TestCase):
    def setUp(self):
        remote = mock.patch("tidesi.providers.antigravity_remote.fetch_instances", return_value=("", None))
        remote.start()
        self.addCleanup(remote.stop)
        self.cache_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache_dir.cleanup)
        self.environment = mock.patch.dict(
            os.environ,
            {"TIDESI_CACHE_DIR": self.cache_dir.name, "ANTIGRAVITY_TTL_SECONDS": "120"},
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        # A Windows venv's python.exe is a launcher that spawns the real
        # interpreter; the socket would belong to the child, not to this pid.
        interpreter = getattr(sys, "_base_executable", sys.executable) if sys.prefix != sys.base_prefix else sys.executable
        self.proc = subprocess.Popen(
            [interpreter, "-c", STAND_IN, "antigravity-language-server", "--csrf_token", "tok123"],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop)
        self.port = int(self.proc.stdout.readline())

    def stop(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()

    def check(self):
        found = {str(pid): token for pid, token, _port in antigravity._scan_processes()}
        self.assertEqual(found.get(str(self.proc.pid)), "tok123")
        self.assertIn(self.port, antigravity._pid_listening_ports(self.proc.pid))

    @unittest.skipUnless(psutil, "psutil not installed")
    def test_through_psutil(self):
        with mock.patch.object(antigravity, "_HAS_PROC", False):
            self.check()

    @unittest.skipUnless(os.path.isdir("/proc/self"), "no /proc on this platform")
    def test_through_proc(self):
        with mock.patch.object(antigravity, "_HAS_PROC", True):
            self.check()

    def test_says_what_is_missing_without_either(self):
        no_proc = mock.patch.object(antigravity, "_HAS_PROC", False)
        no_psutil = mock.patch.object(antigravity, "_psutil", lambda: None)
        no_cli = mock.patch.object(antigravity.shutil, "which", lambda _name: None)
        with no_proc, no_psutil, no_cli:
            self.assertIn("psutil", antigravity.get_antigravity_usage()["error"])

    def test_no_process_error_is_not_masked_by_cache(self):
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), "w", encoding="utf-8") as stream:
            json.dump(
                {
                    "fetchedAt": time.time(),
                    "usage": {"method": "cli", "email": None},
                },
                stream,
            )
        no_proc = mock.patch.object(antigravity, "_HAS_PROC", False)
        no_psutil = mock.patch.object(antigravity, "_psutil", lambda: None)
        no_cli = mock.patch.object(antigravity.shutil, "which", lambda _name: None)
        with no_proc, no_psutil, no_cli:
            result = antigravity.get_antigravity_usage()
        self.assertIn("psutil", result["error"])


class AntigravityCacheTest(unittest.TestCase):
    def setUp(self):
        devices = mock.patch("tidesi.providers.antigravity_remote.fetch_instances", return_value=("", None))
        devices.start()
        self.addCleanup(devices.stop)
        self.cache_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache_dir.cleanup)
        self.environment = mock.patch.dict(
            os.environ,
            {"TIDESI_CACHE_DIR": self.cache_dir.name, "ANTIGRAVITY_TTL_SECONDS": "120"},
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.scan = mock.patch.object(antigravity, "_scan_processes", return_value=[("1", "", "")])
        self.scan.start()
        self.addCleanup(self.scan.stop)
        # The real Remote Control log of whoever runs the tests must not leak in.
        remote = mock.patch.object(antigravity, "remote_control", return_value=None)
        remote.start()
        self.addCleanup(remote.stop)

    @staticmethod
    def _which(name):
        return "/usr/bin/agy" if name == "agy" else None

    @staticmethod
    def _usage():
        return {
            "timestamp": "2026-09-22T12:00:00.000Z",
            "method": "cli",
            "email": None,
            "planType": None,
            "promptCredits": None,
            "models": [{"label": "Gemini", "remainingPercentage": 0.5}],
        }

    def _write_cache(self, usage, fetched_at):
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), "w", encoding="utf-8") as stream:
            json.dump({"fetchedAt": fetched_at, "usage": usage}, stream)

    def test_default_ttl_remains_ninety_seconds_and_override_is_respected(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(antigravity._ttl(), 90)
        with mock.patch.dict(os.environ, {"ANTIGRAVITY_TTL_SECONDS": "45"}):
            self.assertEqual(antigravity._ttl(), 45)

    def test_fresh_cache_avoids_external_probe(self):
        cached = self._usage()
        self._write_cache(cached, time.time())
        expected = dict(cached)
        expected["email"] = "account@example.com"
        expected["source"] = "agy"
        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
            mock.patch.object(antigravity, "_run_agy_usage", side_effect=AssertionError("fresh cache must skip agy")),
            mock.patch.object(antigravity, "_account_email", return_value="account@example.com"),
        ):
            result = antigravity.get_antigravity_usage()
        self.assertEqual(result, expected)
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), encoding="utf-8") as stream:
            self.assertIsNone(json.load(stream)["usage"]["email"])

    def test_fresh_cache_precedes_agy_discovery_and_uses_current_account(self):
        cached = self._usage()
        self._write_cache(cached, time.time())
        discovered = []

        def which(name):
            discovered.append(name)
            return None

        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=which),
            mock.patch.object(antigravity, "_account_email", return_value="changed@example.com"),
        ):
            result = antigravity.get_antigravity_usage()
        self.assertEqual(result["email"], "changed@example.com")
        self.assertEqual(result["models"], cached["models"])
        self.assertEqual(discovered, ["aiu", "antigravity-usage"])

    def test_fresh_cache_survives_different_clock_precision(self):
        now = 1_790_078_400.123456
        coarse_now = datetime.datetime.fromtimestamp(now - 0.01, datetime.timezone.utc)
        with (
            mock.patch.object(antigravity.datetime, "datetime", wraps=datetime.datetime) as datetime_clock,
            mock.patch("time.time", return_value=now),
            mock.patch.object(antigravity, "_account_email", return_value=None),
        ):
            # On Windows, datetime.now() can lag time.time() in precision.
            datetime_clock.now.return_value = coarse_now
            self._write_cache(self._usage(), now)
            self.assertEqual(antigravity._read_cache(120), self._usage())
            antigravity._write_cache(self._usage())
            with open(os.path.join(self.cache_dir.name, "antigravity.json"), encoding="utf-8") as stream:
                self.assertEqual(json.load(stream)["fetchedAt"], now)

    def test_malformed_and_future_cache_fall_through_to_agy(self):
        for fetched_at, contents in ((time.time(), "{"), (time.time() + 1, None)):
            with self.subTest(fetched_at=fetched_at):
                if contents is None:
                    self._write_cache(self._usage(), fetched_at)
                else:
                    with open(os.path.join(self.cache_dir.name, "antigravity.json"), "w", encoding="utf-8") as stream:
                        stream.write(contents)
                with (
                    mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
                    mock.patch.object(antigravity, "_run_agy_usage", return_value={"groups": []}) as run_agy,
                    mock.patch.object(antigravity, "_format_agy_usage", return_value=self._usage()),
                ):
                    antigravity.get_antigravity_usage()
                run_agy.assert_called_once_with("/usr/bin/agy")
                run_agy.reset_mock()

    def test_account_change_never_persists_email_identity(self):
        live = self._usage()
        live["email"] = "old@example.com"
        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
            mock.patch.object(antigravity, "_run_agy_usage", return_value={"groups": []}),
            mock.patch.object(antigravity, "_format_agy_usage", return_value=live),
        ):
            antigravity.get_antigravity_usage()
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), encoding="utf-8") as stream:
            persisted = json.load(stream)
        self.assertIsNone(persisted["usage"]["email"])
        with mock.patch.object(antigravity, "_account_email", return_value="new@example.com"):
            self.assertEqual(antigravity._read_cache(120)["email"], "new@example.com")

    def test_expired_cache_falls_through_to_external_probe(self):
        self._write_cache(self._usage(), time.time() - 121)
        live = self._usage()
        live["timestamp"] = "2026-09-22T12:02:00.000Z"
        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
            mock.patch.object(antigravity, "_run_agy_usage", return_value={"groups": []}) as run_agy,
            mock.patch.object(antigravity, "_format_agy_usage", return_value=live),
        ):
            result = antigravity.get_antigravity_usage()
        self.assertEqual(result, {**live, "source": "agy"})
        run_agy.assert_called_once_with("/usr/bin/agy")
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), encoding="utf-8") as stream:
            self.assertIsNone(json.load(stream)["usage"]["email"])

    def test_structural_empty_agy_success_is_cached(self):
        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
            mock.patch.object(antigravity, "_run_agy_usage", return_value={"groups": []}) as run_agy,
        ):
            result = antigravity.get_antigravity_usage()
        self.assertEqual(result["models"], [])
        run_agy.assert_called_once_with("/usr/bin/agy")
        with open(os.path.join(self.cache_dir.name, "antigravity.json"), encoding="utf-8") as stream:
            self.assertEqual(json.load(stream)["usage"]["models"], [])

    def test_error_result_is_not_cached(self):
        with (
            mock.patch.object(antigravity.shutil, "which", side_effect=self._which),
            mock.patch.object(antigravity, "_run_agy_usage", return_value=None),
        ):
            result = antigravity.get_antigravity_usage()
        self.assertIn("error", result)
        self.assertFalse(os.path.exists(os.path.join(self.cache_dir.name, "antigravity.json")))


class AgyWindowFormattingTests(unittest.TestCase):
    def test_format_agy_usage_emits_5h_before_weekly_for_each_group(self):
        payload = {
            "groups": [
                {
                    "name": "Gemini Models",
                    "buckets": [
                        {
                            "id": "gemini-weekly",
                            "window": "weekly",
                            "remaining_fraction": 0.75,
                            "reset_time": "2026-12-15T22:07:30Z",
                        },
                        {
                            "id": "gemini-5h",
                            "window": "5h",
                            "remaining_fraction": 0.15,
                            "reset_time": "2026-12-09T03:07:30Z",
                        },
                    ],
                },
                {
                    "name": "Claude and GPT models",
                    "buckets": [
                        {
                            "id": "3p-weekly",
                            "window": "weekly",
                            "remaining_fraction": 0.80,
                            "reset_time": "2026-12-16T00:36:08Z",
                        },
                        {
                            "id": "3p-5h",
                            "window": "5h",
                            "remaining_fraction": 0.60,
                            "reset_time": "2026-12-09T05:36:08Z",
                        },
                    ],
                },
            ]
        }
        with mock.patch.object(antigravity, "_account_email", return_value="dev@example.com"):
            formatted = antigravity._format_agy_usage(payload)

        self.assertEqual(
            [(m["modelId"], m["window"]) for m in formatted["models"]],
            [
                ("gemini-5h", "5h"),
                ("gemini-weekly", "weekly"),
                ("3p-5h", "5h"),
                ("3p-weekly", "weekly"),
            ],
        )

    def test_normalize_antigravity_renders_5h_and_weekly_rows_without_washing_out_weekly(self):
        from tidesi.normalize.antigravity import normalize_antigravity

        formatted = {
            "timestamp": "2026-12-09T01:00:00.000Z",
            "method": "cli",
            "email": "dev@example.com",
            "planType": None,
            "promptCredits": None,
            "models": [
                {
                    "label": "Gemini Models",
                    "modelId": "gemini-5h",
                    "window": "5h",
                    "remainingPercentage": 0.15,
                    "isExhausted": False,
                    "resetTime": "2026-12-09T03:07:30Z",
                    "isAutocompleteOnly": False,
                },
                {
                    "label": "Gemini Models",
                    "modelId": "gemini-weekly",
                    "window": "weekly",
                    "remainingPercentage": 0.75,
                    "isExhausted": False,
                    "resetTime": "2026-12-15T22:07:30Z",
                    "isAutocompleteOnly": False,
                },
                {
                    "label": "Claude and GPT models",
                    "modelId": "3p-5h",
                    "window": "5h",
                    "remainingPercentage": 0.60,
                    "isExhausted": False,
                    "resetTime": "2026-12-09T05:36:08Z",
                    "isAutocompleteOnly": False,
                },
                {
                    "label": "Claude and GPT models",
                    "modelId": "3p-weekly",
                    "window": "weekly",
                    "remainingPercentage": 0.80,
                    "isExhausted": False,
                    "resetTime": "2026-12-16T00:36:08Z",
                    "isAutocompleteOnly": False,
                },
            ],
        }

        norm = normalize_antigravity({"now": 1796778000, "inputs": {"usage": formatted, "stats": None}})

        self.assertEqual(norm["sections"], [])
        self.assertEqual(
            [w["key"] for w in norm["quotaWindows"]],
            ["gemini_5h", "gemini", "external_5h", "external"],
        )
        self.assertEqual(
            [round(w["pct"]) for w in norm["quotaWindows"]],
            [85, 25, 40, 20],
        )
        self.assertEqual(
            [w["periodMs"] for w in norm["quotaWindows"]],
            [18000000, 604800000, 18000000, 604800000],
        )
        self.assertEqual([w["color"] for w in norm["quotaWindows"]], ["#4285f4", "#4285f4", "#34a853", "#34a853"])
        # Weekly buckets drive slots and agg/age/ag history; 5h has its own history keys.
        self.assertAlmostEqual(norm["slots"][0]["pct"], 25)
        self.assertAlmostEqual(norm["slots"][1]["pct"], 20)
        self.assertIn("5-hour: 85%", norm["slots"][0]["tooltip"])
        self.assertIn("5-hour: 40%", norm["slots"][1]["tooltip"])
        self.assertAlmostEqual(norm["historyValues"]["ag"], 22.5)
        self.assertAlmostEqual(norm["historyValues"]["agg"], 25)
        self.assertAlmostEqual(norm["historyValues"]["age"], 20)
        self.assertAlmostEqual(norm["historyValues"]["agg_5h"], 85)
        self.assertAlmostEqual(norm["historyValues"]["age_5h"], 40)


if __name__ == "__main__":
    unittest.main()
