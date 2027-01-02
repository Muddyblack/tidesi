"""CLI-to-envelope E2Es for providers that read local files, databases or a local executable."""

import json
import time
import unittest
from datetime import datetime, timezone

from _e2e import E2ETest


class SessionFileE2ETest(E2ETest):
    """Providers that total tokens from an agent's on-disk session history."""

    def test_junie_event_log(self):
        session = "session-261001-080000-e2e"
        self.write(".junie/sessions/index.jsonl", json.dumps({"sessionId": session, "createdAt": 1790755200000, "updatedAt": 1790841600000}))
        usage = {"model": "fixture", "inputTokens": 100, "outputTokens": 20}
        event = {
            "kind": "SessionA2uxEvent",
            "timestampMs": 1790841600000,
            "event": {"agentEvent": {"kind": "LlmResponseMetadataEvent", "modelUsage": [usage]}},
        }
        self.write(f".junie/sessions/{session}/events.jsonl", json.dumps(event))
        self.assertEqual(self.provider("junie")["details"]["stats"]["totalTokens"], 120)

    def test_qwen_session(self):
        usage = {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 5, "totalTokenCount": 120}
        turn = {"uuid": "turn", "timestamp": "2026-10-01T08:00:00Z", "type": "assistant", "model": "fixture", "usageMetadata": usage}
        self.write(".qwen/projects/-work-demo/chats/e2e.jsonl", json.dumps(turn))
        self.assertEqual(self.provider("qwen")["details"]["stats"]["totalTokens"], 120)

    def qwencloud(self, **answers):
        """A stand-in for the QwenCloud CLI that logs every call's arguments and
        answers each by its first word. Returns the log's path."""
        log = self.home / "qwencloud-calls"
        self.fake_cli(
            "qwencloud",
            "import json, pathlib, sys\n"
            f"with pathlib.Path({str(log)!r}).open('a') as calls:\n"
            "    calls.write(json.dumps(sys.argv[1:]) + chr(10))\n"
            f"print(json.dumps({answers!r}[sys.argv[1]]))\n",
        )
        return log

    def calls(self, log):
        return [json.loads(line) for line in log.read_text().splitlines()]

    def test_qwen_token_plan_is_off_by_default(self):
        log = self.qwencloud(subscription={}, usage={})
        self.test_qwen_session()
        for config in ({"qwenPlan": False}, {"qwenPlan": "true"}):
            self.assertEqual(self.provider("qwen", config=config)["historyValues"], {})
        self.assertFalse(log.exists(), "the QwenCloud CLI was started without being asked for")
        self.provider("qwen", WIDGET_QWEN_PLAN="1")
        self.assertEqual(len(self.calls(log)), 2)

    def test_qwen_token_plan_falls_back_to_the_transcripts(self):
        self.test_qwen_session()
        on = {"config": {"qwenPlan": True}}
        # No CLI at all, then one whose login has expired.
        no_cli = self.provider("qwen", **on)
        self.assertEqual((no_cli["details"]["stats"]["totalTokens"], no_cli["details"]["planError"]), (120, "missing"))
        self.assertIn("qwencloud", no_cli["sections"][0]["text"].lower())
        log = self.home / "qwencloud-calls"
        self.fake_cli(
            "qwencloud",
            "import pathlib, sys\n"
            f"with pathlib.Path({str(log)!r}).open('a') as calls:\n"
            "    calls.write(' '.join(sys.argv[1:3]) + chr(10))\n"
            "sys.exit(2)\n",
        )
        provider = self.provider("qwen", **on)
        self.assertEqual((provider["details"]["stats"]["totalTokens"], provider["details"]["planError"]), (120, "login"))
        self.assertEqual(log.read_text().splitlines(), ["subscription tokenplan", "usage summary"])

    def test_qwen_token_plan(self):
        window = {"tier": "essential", "windowType": "monthly", "usedPct": 12.5, "resetAt": "2099-01-01T00:00:00.000Z"}
        plan = {"individual": {"status": "active", "name": "Essential", "tiers": [window]}}
        log = self.qwencloud(subscription=plan, usage={"token_plan_usage": {"rows": []}})
        provider = self.provider("qwen", config={"qwenPlan": True})
        self.assertEqual((provider["ok"], provider["summary"]["pct"]), (True, 12.5))
        self.assertEqual([call[:2] for call in self.calls(log)], [["subscription", "tokenplan"], ["usage", "summary"]])
        self.assertEqual([row["key"] for row in provider["quotaWindows"]], ["qwen_plan"])

    def test_qwen_token_plan_days(self):
        window = {"tier": "essential", "windowType": "monthly", "usedPct": 12.5, "resetAt": "2099-01-01T00:00:00.000Z"}
        plan = {"individual": {"status": "active", "name": "Essential", "tiers": [window]}}
        log = self.home / "qwencloud-calls"
        self.fake_cli(
            "qwencloud",
            "import datetime, json, pathlib, sys\n"
            f"with pathlib.Path({str(log)!r}).open('a') as calls:\n"
            "    calls.write(json.dumps(sys.argv[1:]) + chr(10))\n"
            "if sys.argv[1] != 'usage':\n"
            f"    print({json.dumps(plan)!r})\n"
            "else:\n"
            "    midnight = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)\n"
            "    utc = datetime.timezone.utc\n"
            "    counts = {'uncached_input_tokens': 100000, 'cached_tokens': 800000, 'output_tokens': 100000}\n"
            "    rows = []\n"
            "    for back in range(6, -1, -1):\n"
            "        start = midnight - datetime.timedelta(days=back)\n"
            "        end = start + datetime.timedelta(days=1)\n"
            "        period = {'from': start.astimezone(utc).isoformat(), 'to': end.astimezone(utc).isoformat()}\n"
            "        rows.append({'period': period, 'usage': [{'metric': k, 'unit': 'tokens', 'value': v} for k, v in counts.items()]})\n"
            "    print(json.dumps({'token_plan_usage': {'data_status': 'complete', 'collection_status': 'complete', 'rows': rows}}))\n",
        )
        # No local session here: the plan's rows stand on their own.
        provider = self.provider("qwen", config={"qwenPlan": True})
        self.assertEqual(
            [(row["key"], row["detail"], row.get("note", "")) for row in provider["quotaWindows"]],
            [
                ("qwen_plan", "13% used", ""),
                ("today", "1M tokens", "Token Plan account"),
                ("7d", "7M tokens", "Token Plan account"),
            ],
        )
        self.assertEqual(len(provider["details"]["planDays"]), 7)
        args = self.calls(log)[-1]
        self.assertEqual((args[:2], args[-1], args[args.index("--to") + 1]), (["usage", "summary"], "json", datetime.now().date().isoformat()))

    def test_pi_session(self):
        header = {"type": "session", "version": 3, "id": "e2e", "cwd": "/tmp/work/demo"}
        usage = {"input": 100, "output": 20, "cacheRead": 0, "cacheWrite": 0}
        message = {"role": "assistant", "provider": "anthropic", "model": "fixture", "usage": usage}
        turn = {"type": "message", "id": "turn", "timestamp": "2026-10-01T08:00:00Z", "message": message}
        self.write(".pi/agent/sessions/--work-demo--/2026-10-01T08-00-00_e2e.jsonl", "\n".join(map(json.dumps, (header, turn))))
        self.assertEqual(self.provider("pi")["details"]["stats"]["totalTokens"], 120)

    def test_cline_session(self):
        self.write(
            ".cline/data/sessions/e2e/e2e.json",
            {
                "started_at": "2026-09-17T00:00:00Z",
                "workspace_root": "/workspace/demo",
                "metadata": {"aggregateUsage": {"inputTokens": 100, "outputTokens": 10}},
            },
        )
        row = self.provider("cline", CLINE_SESSIONS_DIR=str(self.home / ".cline/data/sessions"))
        self.assertEqual(row["details"]["stats"]["totalTokens"], 110)


class SqliteE2ETest(E2ETest):
    OPENCODE_SCHEMA = (
        "CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)",
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, data TEXT)",
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, data TEXT)",
    )

    def test_opencode_database(self):
        now_ms = int(time.time() * 1000)
        message = {"role": "assistant", "providerID": "opencode", "modelID": "fixture-model", "cost": 0.42, "tokens": {"input": 80, "output": 20}}
        db = self.database(
            "opencode.db",
            *self.OPENCODE_SCHEMA,
            ("INSERT INTO session VALUES (?, ?, ?, ?, ?)", ("s", "Fixture session", str(self.home), now_ms, now_ms)),
            ("INSERT INTO message VALUES (?, ?, ?)", ("m", "s", json.dumps(message))),
        )
        stats = self.provider("opencode", OPENCODE_DB=str(db))["details"]["stats"]
        self.assertTrue(stats["available"])
        self.assertEqual(stats["totalTokens"], 100)

    def test_mimo_database(self):
        message = {"role": "assistant", "providerID": "mimo", "modelID": "mimo-fixture", "tokens": {"input": 87, "output": 13}}
        db = self.database(
            "mimo.db",
            "CREATE TABLE session (id TEXT, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)",
            "CREATE TABLE message (id TEXT, session_id TEXT, agent_id TEXT, data TEXT)",
            "CREATE TABLE part (id TEXT, message_id TEXT, data TEXT)",
            ("INSERT INTO session VALUES (?, ?, ?, ?, ?)", ("s", "fixture", str(self.home), 1700000000000, 1700000000000)),
            ("INSERT INTO message VALUES (?, ?, ?, ?)", ("m", "s", "main", json.dumps(message))),
        )
        self.assertEqual(self.provider("mimo", MIMO_DB=str(db))["details"]["stats"]["totalTokens"], 100)

    def test_windsurf_state_database(self):
        plan = {"planName": "E2E Plan", "quotaUsage": {"dailyRemainingPercent": 23, "weeklyRemainingPercent": 47}}
        db = self.database(
            "state.vscdb",
            "CREATE TABLE ItemTable (key TEXT, value TEXT)",
            ("INSERT INTO ItemTable VALUES (?, ?)", ("windsurf.settings.cachedPlanInfo", json.dumps(plan))),
        )
        row = self.provider("windsurf", WINDSURF_STATE_DB=str(db))
        self.assertEqual(row["details"]["plan"], "E2E Plan")
        self.assertEqual(row["quotaWindows"][0]["pct"], 77)

    def test_zed_threads_database_lists_sessions_without_leaking_content(self):
        updated = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        thread = {
            "title": "Private thread title",
            "updated_at": updated,
            "cumulative_token_usage": {"input_tokens": 12, "output_tokens": 3},
            "model": {"provider": "zed.dev", "model": "zed-session-fixture"},
            "messages": [{"text": "PRIVATE_ZED_TRANSCRIPT"}],
        }
        db = self.database(
            "xdg-data/zed/threads/threads.db",
            "CREATE TABLE threads (id TEXT PRIMARY KEY, summary TEXT, updated_at TEXT, data_type TEXT, data BLOB, "
            "parent_id TEXT, folder_paths TEXT, folder_paths_order TEXT, created_at TEXT)",
            (
                "INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "PRIVATE_ZED_SESSION_ID",
                    "Zed E2E session",
                    updated,
                    "json",
                    json.dumps(thread).encode(),
                    None,
                    "/private/workspace/zed-project",
                    "0",
                    updated,
                ),
            ),
        )
        result = self.cli("--sessions", "--source", "zed", TIDESI_ZED_THREADS_DB=str(db))
        self.assertEqual(result.returncode, 0, result.stderr)
        response = json.loads(result.stdout)
        self.assertEqual((response["total"], response["sources"]), (1, [{"id": "zed", "label": "Zed Editor"}]))
        session = response["sessions"][0]
        self.assertEqual((session["provider"], session["title"], session["detail"], session["tokens"]), ("zed", "Zed E2E session", "zed-project", 15))
        for private in ("PRIVATE_ZED_SESSION_ID", "PRIVATE_ZED_TRANSCRIPT", "/private/workspace"):
            self.assertNotIn(private, result.stdout)


class FileAndExecutableE2ETest(E2ETest):
    def test_jetbrains_quota_file(self):
        quota = json.dumps({"type": "Available", "tariffQuota": {"current": 7, "maximum": 10}}).replace('"', "&quot;")
        path = self.write("quota.xml", f'<application><option name="quotaInfo" value="{quota}" /></application>')
        self.assertEqual(self.provider("jetbrains", JETBRAINS_QUOTA_FILE=str(path))["quotaWindows"][0]["pct"], 70)

    def test_zed_response_file(self):
        plan = {
            "plan_v3": "zed_pro",
            "usage": {"edit_predictions": {"used": 321, "limit": 1000}},
            "subscription_period": {"ended_at": "2030-01-01T00:00:00Z"},
        }
        path = self.write("zed-response.json", {"plan": plan})
        row = self.provider("zed", ZED_USAGE_RESPONSE_FILE=str(path))
        self.assertEqual((row["details"]["plan"], row["details"]["used"]), ("Pro", 321))

    def test_coderabbit_cli_is_invoked_with_usage(self):
        marker = self.home / "invoked.json"
        output = (
            "CodeRabbit Usage — current billing period\n\nOrganization: Example Org\n"
            "Usage billing: active\nUser: example\nYour reviews: 12\nPeriod resets: 2026-11-01\n"
        )
        self.fake_cli(
            "coderabbit", f"import json, pathlib, sys\npathlib.Path({str(marker)!r}).write_text(json.dumps(sys.argv[1:]))\nprint({output!r})"
        )
        self.assertEqual(self.provider("coderabbit")["details"]["reviews"], 12)
        self.assertEqual(json.loads(marker.read_text(encoding="utf-8")), ["usage"])

    def test_selfhosted_ollama_probes_version_and_loaded_models_only(self):
        self.server.routes = {"/api/version": {"version": "fixture"}, "/api/ps": {"models": [{"name": "fixture-model"}]}}
        row = self.provider("selfhosted", WIDGET_SELFHOSTED_ENDPOINT=self.server.url, WIDGET_SELFHOSTED_ENGINE="ollama")
        self.assertEqual([request.path for request in self.server.requests], ["/api/version", "/api/ps"])
        self.assertEqual(row["details"]["models"][0]["name"], "fixture-model")


if __name__ == "__main__":
    unittest.main()
