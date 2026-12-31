"""Synthetic Qwen Code 0.34.0 transcripts; no account or model request is needed."""

import json
import os
import subprocess
from unittest import mock

from _support import IsolatedHomeTest, fixture
from tidesi import session_manifest, sessions
from tidesi.normalize.qwen import normalize_qwen
from tidesi.providers import qwen

NOW = 1790841600
SID = "472b832e-d0ba-4265-8d43-a051e5d10d63"
FORK = "9fbb4894-734f-48a7-9a43-f56d48b68a00"
NESTED = "11111111-734f-48a7-9a43-f56d48b68a00"  # sorts before both
PROJECT = ".qwen/projects/-work-demo"


def record(kind, uuid, at="2026-10-01T08:00:00.000Z", **fields):
    return {"uuid": uuid, "sessionId": SID, "timestamp": at, "type": kind, "cwd": "/work/demo", "version": "0.34.0", **fields}


def prompt(text="Explain calc.py", uuid="u1", **fields):
    return record("user", uuid, message={"role": "user", "parts": [{"text": text}]}, **fields)


def turn(uuid="a1", prompt_tokens=100, output=20, thoughts=5, cached=40, total=None, model="qwen3.5-9b", **fields):
    usage = {"promptTokenCount": prompt_tokens, "candidatesTokenCount": output, "thoughtsTokenCount": thoughts, "cachedContentTokenCount": cached}
    usage["totalTokenCount"] = prompt_tokens + output if total is None else total
    if model:
        fields["model"] = model
    return record("assistant", uuid, usageMetadata=usage, **fields)


class QwenTest(IsolatedHomeTest):
    def seed(self, *records, path=f"{PROJECT}/chats/{SID}.jsonl"):
        return self.write(path, "\n".join(json.dumps(row) for row in records))

    def normalized(self):
        return normalize_qwen({"id": "qwen", "now": NOW, "inputs": {"usage": qwen.usage_snapshot()}})

    def session_tokens(self):
        return {row["id"]: sum(bucket[key] for bucket in row["usage"] for key in qwen.TOKEN_FIELDS) for row in qwen.read_sessions()}

    def test_turns_are_split_into_additive_buckets(self):
        self.seed(prompt(), turn(), turn("a2"))
        stats = self.normalized()["details"]["stats"]
        self.assertEqual(stats["totalTokens"], 240)
        bucket = qwen.read_sessions()[0]["usage"][0]
        self.assertEqual({key: bucket[key] for key in qwen.TOKEN_FIELDS}, {"input": 60, "output": 15, "cacheRead": 40, "reasoning": 5})

    def test_reasoning_is_counted_once_on_every_wire_api(self):
        cases = {
            "included in the output": (turn(total=120), 120),
            "reported beside the output": (turn(total=125), 125),
            "no total, reasoning fits the output": (turn(total=0), 120),
            "no total, reasoning exceeds the output": (turn(thoughts=50, total=0), 170),
        }
        for name, (row, expected) in cases.items():
            with self.subTest(name):
                self.seed(prompt(), row)
                self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], expected)

    def test_turn_with_only_a_total_is_counted(self):
        for name, thoughts, reasoning in (("no reasoning", 0, 0), ("some reasoning", 30, 30), ("more reasoning than the total", 900, 500)):
            with self.subTest(name):
                row = turn(thoughts=thoughts, cached=0, total=500)
                del row["usageMetadata"]["promptTokenCount"], row["usageMetadata"]["candidatesTokenCount"]
                self.seed(prompt(), row)
                bucket = qwen.read_sessions()[0]["usage"][0]
                expected = {"input": 500 - reasoning, "output": 0, "cacheRead": 0, "reasoning": reasoning}
                self.assertEqual({key: bucket[key] for key in qwen.TOKEN_FIELDS}, expected)

    def test_subagent_transcripts_count_towards_their_session(self):
        self.seed(prompt(), turn())
        agent = f"{PROJECT}/subagents/{SID}/agent-Explore-x"
        self.seed(prompt(isSidechain=True), turn("s1", model=""), path=f"{agent}.jsonl")
        self.write(f"{agent}.meta.json", {"model": "qwen-small"})
        stats = self.normalized()["details"]["stats"]
        self.assertEqual((stats["totalTokens"], stats["totalSessions"]), (240, 1))
        self.assertEqual({row["model"] for row in qwen.read_sessions()[0]["usage"]}, {"qwen3.5-9b", "qwen-small"})

    def test_branched_session_does_not_repeat_the_copied_turns(self):
        self.seed(prompt(), turn())
        copied = {"forkedFrom": {"sessionId": SID, "messageUuid": "a1"}}
        fork = f"{PROJECT}/chats/{FORK}.jsonl"
        self.seed(prompt(**copied), turn(**copied), turn("b1", prompt_tokens=10, output=1, thoughts=0, cached=0), path=fork)
        self.assertEqual(self.session_tokens(), {SID: 120, FORK: 11})
        # With the original gone, the copy is the only record of those turns.
        (self.home / PROJECT / "chats" / f"{SID}.jsonl").unlink()
        self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], 131)

    def test_branch_of_a_branch_leaves_each_turn_with_its_session(self):
        def small(uuid, tokens, **fields):
            return turn(uuid, prompt_tokens=tokens, output=0, thoughts=0, cached=0, **fields)

        def copied(source, uuid):
            return {"forkedFrom": {"sessionId": source, "messageUuid": uuid}}

        chats = f"{PROJECT}/chats"
        self.seed(prompt(), small("a1", 100))
        self.seed(prompt(**copied(SID, "u1")), small("a1", 100, **copied(SID, "a1")), small("b1", 7), path=f"{chats}/{FORK}.jsonl")
        self.seed(
            prompt(**copied(FORK, "u1")),
            small("a1", 100, **copied(FORK, "a1")),
            small("b1", 7, **copied(FORK, "b1")),
            small("c1", 1),
            path=f"{chats}/{NESTED}.jsonl",
        )
        self.assertEqual(self.session_tokens(), {SID: 100, FORK: 7, NESTED: 1})
        # Without the original, its turns stay with the branch made from it.
        (self.home / chats / f"{SID}.jsonl").unlink()
        self.assertEqual(self.session_tokens(), {FORK: 107, NESTED: 1})
        (self.home / chats / f"{FORK}.jsonl").unlink()
        self.assertEqual(self.session_tokens(), {NESTED: 108})

    def test_malformed_lines_and_counts_keep_valid_data(self):
        bad = turn("a2", prompt_tokens=-1, output=True, thoughts=None, cached=1.5, total="x")
        path = self.seed(prompt(), turn(), bad, record("assistant", "a3", usageMetadata=[]))
        with path.open("a", encoding="utf-8") as stream:
            stream.write('\nnull\n[]\n{"incomplete":')
        self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], 120)

    def test_usage_dates_follow_the_turns(self):
        self.seed(prompt(at="2026-08-01T08:00:00.000Z"), turn(at="2026-08-01T08:00:00.000Z"), turn("a2"))
        periods = {row["key"]: row["tokens"] for row in self.normalized()["details"]["stats"]["periods"]}
        self.assertEqual((periods["7d"], periods["all"]), (120, 240))

    def test_no_cost_or_quota_is_inferred(self):
        self.seed(prompt(), turn())
        result = self.normalized()
        self.assertEqual(result["details"]["stats"]["costStatus"], "unavailable")
        self.assertEqual((result["historyValues"], result["chartWindows"]), ({}, []))
        self.assertTrue(all(not row["showMeter"] for row in result["quotaWindows"]))
        self.assertNotIn("costUSD", sessions._qwen_entries()[0])

    def test_sessions_are_redacted_and_resumable(self):
        self.seed(prompt(), turn())
        row = sessions._qwen_entries()[0]
        self.assertEqual((row["title"], row["detail"], row["sessionName"], row["tokens"]), ("Explain calc.py", "demo", "qwen3.5-9b", 120))
        self.assertNotIn("/work", json.dumps(row))
        self.assertNotIn(SID, json.dumps(row))
        target = sessions.collect_open_targets()[row["openKey"]]
        self.assertEqual((target["id"], target["cwd"]), (SID, "/work/demo"))
        with mock.patch.object(sessions.shutil, "which", return_value="/bin/qwen"):
            self.assertEqual(sessions._resume_argv("qwen", SID), ["/bin/qwen", "--resume", SID])

    def test_archived_session_counts_but_cannot_be_resumed(self):
        self.seed(prompt(), turn(), path=f"{PROJECT}/chats/archive/{SID}.jsonl")
        self.seed(prompt(), turn("s1"), path=f"{PROJECT}/subagents/{SID}/agent-x.jsonl")
        self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], 240)
        self.assertEqual(sessions._qwen_entries()[0]["openKey"], "")
        self.assertEqual(sessions._qwen_targets(), [])

    def test_renamed_session_uses_its_latest_title(self):
        titles = [record("system", f"t{i}", subtype="custom_title", systemPayload={"customTitle": name}) for i, name in enumerate(("Old", "New"))]
        self.seed(prompt(), turn(), *titles)
        self.assertEqual(sessions._qwen_entries()[0]["title"], "New")

    def test_hook_context_stays_out_of_the_title(self):
        context = {"text": "<qwen:user-prompt-submit-context>\nprivate hook text\n</qwen:user-prompt-submit-context>"}
        cases = {
            "display text": ([{"text": "hi"}, context], {"displayText": "hi", "hookContext": "private hook text"}, "hi"),
            "display text beside an expanded file": (
                [{"text": "hi @a.py"}, {"text": "file body"}],
                {"displayText": "hi @a.py", "hookContext": ""},
                "hi @a.py",
            ),
            "no payload": ([{"text": "hi"}, context], None, "hi"),
            "empty display text": ([{"text": "hi"}, context], {"displayText": "", "hookContext": "private hook text"}, "hi"),
            "tag typed by the user": ([context], None, context["text"]),
        }
        for name, (parts, payload, expected) in cases.items():
            with self.subTest(name):
                row = record("user", "u1", message={"role": "user", "parts": parts}, **({"systemPayload": payload} if payload else {}))
                self.seed(row, turn())
                self.assertEqual(qwen.read_sessions()[0]["title"], expected)

    def test_runtime_dir_wins_over_qwen_home(self):
        self.seed(prompt(), turn(), path=f"runtime/projects/p/chats/{SID}.jsonl")
        home, runtime = str(self.home / "other"), str(self.home / "runtime")
        with mock.patch.dict(os.environ, {"QWEN_HOME": home, "QWEN_RUNTIME_DIR": runtime}):
            self.assertEqual(qwen.read_sessions()[0]["id"], SID)
        with mock.patch.dict(os.environ, {"QWEN_HOME": runtime}):
            self.assertEqual(qwen.read_sessions()[0]["id"], SID)

    def test_appends_invalidate_parser_and_session_manifest(self):
        path = self.seed(prompt(), turn())
        before = {row.source_id: row for row in session_manifest.build_manifests()}["qwen"]
        self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], 120)
        with path.open("a", encoding="utf-8") as stream:
            stream.write("\n" + json.dumps(turn("a2")))
        after = {row.source_id: row for row in session_manifest.build_manifests()}["qwen"]
        self.assertNotEqual(before, after)
        self.assertEqual(self.normalized()["details"]["stats"]["totalTokens"], 240)

    def test_collection_does_not_launch_cli_or_expose_credentials(self):
        self.seed(prompt("private-prompt"), turn())
        self.write(".qwen/settings.json", {"env": {"OPENAI_API_KEY": "do-not-read"}})
        self.write(".qwen/oauth_creds.json", {"access_token": "do-not-read"})
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("launched CLI")):
            result = json.dumps(self.normalized())
        self.assertNotIn("do-not-read", result)
        self.assertNotIn("private-prompt", result)

    def test_empty_and_success_fixtures(self):
        self.assertTrue(fixture("qwen-success")["ok"])
        for name in ("qwen-missing-data", "qwen-malformed"):
            self.assertFalse(fixture(name)["ok"])
