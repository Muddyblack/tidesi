"""QwenCloud Token Plan quota and day counts, from synthetic output of the QwenCloud CLI 1.10.0."""

import datetime
import json
import subprocess
import unittest
from unittest import mock

from _support import fixture
from tidesi.contract import finalize
from tidesi.normalize.qwen import normalize_qwen
from tidesi.providers import qwen_plan

NOW = 1790841600
# 2026-10-01 12:00 UTC: the same calendar day in every time zone but the edges.
NOON = 1790884800
RESET = "2026-10-29T20:57:02.000Z"
PLAN = {"name": "Essential", "usedPct": 12.4, "resetAt": 1792569600}
UNANSWERED = "Token Plan quota: the QwenCloud CLI did not answer. The local numbers are unaffected."


def status(state="active", **window):
    tier = {"tier": "essential", "windowType": "monthly", "usedPct": 0.0019, "remainingPct": 99.9981, "resetAt": RESET, **window}
    return json.dumps({"product": "Token Plan Team Edition", "individual": {"status": state, "name": "Essential", "tiers": [tier]}})


def stamp(at):
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def day(start, **counts):
    """One row of `usage summary`: the day that begins at epoch `start`, empty unless told."""
    counts = {"uncached_input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, **counts}
    begin = datetime.datetime.fromtimestamp(start, datetime.timezone.utc)
    return {
        "period": {"from": stamp(begin), "to": stamp(begin + datetime.timedelta(days=1))},
        "usage": [{"metric": metric, "unit": "tokens", "value": value} for metric, value in counts.items()],
    }


def million(start):
    return day(start, uncached_input_tokens=100000, cached_tokens=800000, output_tokens=100000)


def usage(days=7, **plan):
    """What the account used on `days` days ending in the one that holds NOON: a million tokens each."""
    rows = [million(NOON - back * 86400) for back in reversed(range(days))]
    return json.dumps({"token_plan_usage": {"data_status": "complete", "collection_status": "complete", "rows": rows, **plan}})


def run(stdout="", code=0, function="get_qwen_plan", **kwargs):
    done = subprocess.CompletedProcess([], code, stdout, "")
    args = (NOW,) if function == "get_qwen_plan_usage" else ()
    with (
        mock.patch.object(qwen_plan, "_binary", return_value="/bin/qwencloud"),
        mock.patch.object(qwen_plan.subprocess, "run", **(kwargs or {"return_value": done})) as called,
    ):
        return getattr(qwen_plan, function)(*args), called


def rows(r):
    """(key, detail, note) of every row, after finalizing."""
    return [(row["key"], row["detail"], row.get("note", "")) for row in r["quotaWindows"]]


LOCAL = [
    {
        "provider": "qwen",
        "model": "qwen3.5-9b",
        "input": 100,
        "output": 20,
        "cacheRead": 40,
        "cacheWrite": 10,
        "timestamp": NOON,
        "costStatus": "unavailable",
    }
]


def normalized(plan, reading, sessions=LOCAL):
    """A finalized row from what the collectors would hand the normalizer."""
    session = [] if sessions is None else [{"id": "session", "createdAt": NOON, "lastActivity": NOON, "directory": "demo", "usage": sessions}]
    raw = {"id": "qwen", "now": NOON, "inputs": {"usage": {"sessions": session}, "plan": plan, "planUsage": reading}}
    return finalize(normalize_qwen(raw))


class QwenPlanTest(unittest.TestCase):
    def test_reads_the_monthly_window(self):
        plan, called = run(status())
        self.assertEqual(plan, {"name": "Essential", "usedPct": 0.0019, "resetAt": 1793307422})
        self.assertEqual(called.call_args.args[0], ["/bin/qwencloud", *qwen_plan.ARGS])
        self.assertEqual(called.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_a_missing_cli_is_named_and_no_subscription_adds_nothing(self):
        with mock.patch.object(qwen_plan, "_binary", return_value=""):
            self.assertEqual(qwen_plan.get_qwen_plan(), {"error": "missing"})
        self.assertEqual(run(status("not_subscribed"))[0], {})

    def test_a_plan_row_without_a_reset_or_a_name_still_shows(self):
        for plan in ({"usedPct": 12.4}, {"usedPct": 12.4, "resetAt": 0, "name": ""}):
            with self.subTest(plan):
                self.assertEqual(rows(normalized(plan, None))[:1], [("qwen_plan", "12% used", "")])

    def test_unusable_output_is_never_a_percentage(self):
        cases = ["", "[]", "null", '{"individual": null}', '{"individual": {"status": "active", "tiers": 3}}']
        cases += [status(usedPct=value) for value in (None, True, "5", -1, 101)] + [status(windowType="weekly")]
        for text in cases:
            with self.subTest(text):
                self.assertEqual(run(text)[0], {})

    def test_failures_are_told_apart(self):
        self.assertEqual(run("{}", code=2)[0], {"error": "login"})
        self.assertEqual(run("{}", code=3)[0], {"error": "unavailable"})
        self.assertEqual(run(side_effect=subprocess.TimeoutExpired("qwencloud", 20))[0], {"error": "timeout"})
        self.assertEqual(run(side_effect=OSError())[0], {"error": "missing"})

    def test_plan_leads_and_local_rows_stay(self):
        r = fixture("qwen-plan")
        self.assertEqual([row["key"] for row in r["quotaWindows"]], ["qwen_plan", "today", "7d", "30d", "all"])
        self.assertEqual([row["showMeter"] for row in r["quotaWindows"]], [True, False, False, False, False])
        self.assertEqual((r["summary"]["text"], r["summary"]["pct"]), ("12%", 12.4))
        self.assertEqual(r["historyValues"], {"qw": 12.4})
        self.assertEqual({row["key"] for row in r["chartWindows"]}, {"qw"})
        self.assertEqual([chip["text"] for chip in r["account"]["chips"]], ["ESSENTIAL"])
        self.assertEqual(r["details"]["stats"]["totalTokens"], 170)

    def test_signed_out_keeps_the_local_numbers_and_says_so(self):
        r = fixture("qwen-plan-signed-out")
        self.assertTrue(r["ok"])
        self.assertEqual((r["historyValues"], r["details"]["planError"]), ({}, "login"))
        self.assertIn("qwencloud auth login", r["sections"][0]["text"])
        self.assertEqual(fixture("qwen-success")["sections"], [])

    def test_plan_without_local_sessions(self):
        r = normalize_qwen({"id": "qwen", "now": NOW, "inputs": {"usage": {"sessions": []}, "plan": {**PLAN, "usedPct": 0.012988}}})
        self.assertEqual(r["summary"]["pct"], 0.01)
        self.assertEqual((r["ok"], r["error"], [row["key"] for row in r["quotaWindows"]]), (True, "", ["qwen_plan"]))


class QwenPlanDaysTest(unittest.TestCase):
    def reading(self, days=7):
        return qwen_plan.parse_days(usage(days))["days"]

    def test_asks_for_seven_calendar_days_in_local_time(self):
        self.assertEqual(qwen_plan.usage_args(NOON), ("usage", "summary", "--from", "2026-09-25", "--to", "2026-10-01", "--format", "json"))

    def test_reads_the_days_oldest_first(self):
        reading, called = run(usage(), function="get_qwen_plan_usage")
        self.assertEqual(called.call_args.args[0], ["/bin/qwencloud", *qwen_plan.usage_args(NOW)])
        self.assertEqual(called.call_args.kwargs["stdin"], subprocess.DEVNULL)
        days = reading["days"]
        self.assertEqual([day_["from"] for day_ in days], [NOON - back * 86400 for back in range(6, -1, -1)])
        self.assertEqual(
            {key: days[-1][key] for key in ("input", "cacheRead", "output", "total")},
            {"input": 100000, "cacheRead": 800000, "output": 100000, "total": 1000000},
        )
        self.assertTrue(all(day_["total"] == day_["input"] + day_["cacheRead"] + day_["output"] for day_ in days))

    def test_unusable_output_is_never_a_day(self):
        complete = json.loads(usage())["token_plan_usage"]

        def with_rows(*rows):
            return json.dumps({"token_plan_usage": {**complete, "rows": list(rows)}})

        broken = [
            "",
            "[]",
            "null",
            "{}",
            '{"token_plan_usage": null}',
            usage(days=0),
            usage(data_status="partial"),
            usage(collection_status="pending"),
        ]
        # No rows, or rows that are not one complete day each.
        broken += [with_rows(), with_rows("a day"), with_rows({"usage": []}), with_rows({"period": "soon", "usage": []})]
        broken += [with_rows(million(NOW), {"usage": []}), with_rows({**million(NOW), "usage": million(NOW)["usage"][:2]})]
        # A reading that does not report itself complete is not taken for one.
        broken += [
            json.dumps({"token_plan_usage": {k: v for k, v in complete.items() if k != field}}) for field in ("data_status", "collection_status")
        ]
        # A count that is no count, in the oldest day.
        needle = '"uncached_input_tokens", "unit": "tokens", "value": 100000'
        broken += [usage().replace(needle, needle.replace("100000", json.dumps(value)), 1) for value in (None, True, -1, 1.5, "1000")]
        for text in broken:
            with self.subTest(text=text[:70]):
                self.assertEqual(run(text, function="get_qwen_plan_usage")[0], {})

    def test_a_day_needs_both_of_its_ends(self):
        today = million(NOW)
        start, end = today["period"]["from"], today["period"]["to"]
        for period in ({"from": start}, {"to": end}, {"from": end, "to": start}, {"from": "not a date", "to": end}):
            with self.subTest(period=period):
                text = json.dumps({"token_plan_usage": {"rows": [{**today, "period": period}]}})
                self.assertIsNone(qwen_plan.parse_days(text))

    def test_failures_are_told_apart(self):
        self.assertEqual(run("{}", code=2, function="get_qwen_plan_usage")[0], {"error": "login"})
        # Exit 4 is what the CLI answers a span of more than 14 days.
        self.assertEqual(run("{}", code=4, function="get_qwen_plan_usage")[0], {"error": "unavailable"})
        self.assertEqual(run(side_effect=subprocess.TimeoutExpired("qwencloud", 20), function="get_qwen_plan_usage")[0], {"error": "timeout"})
        self.assertEqual(run(side_effect=OSError(), function="get_qwen_plan_usage")[0], {"error": "missing"})
        with mock.patch.object(qwen_plan, "_binary", return_value=""):
            self.assertEqual(qwen_plan.get_qwen_plan_usage(NOW), {"error": "missing"})

    def test_the_week_needs_today_and_every_day_before_it(self):
        full = self.reading()
        tomorrow = {**full[-1], "from": NOON + 86400, "to": NOON + 2 * 86400}
        self.assertEqual(qwen_plan.last_days(full, NOON), full)
        self.assertEqual(qwen_plan.last_days(list(reversed(full)), NOON), full)
        self.assertEqual(qwen_plan.last_days(full + [tomorrow], NOON), full)
        self.assertEqual(qwen_plan.last_days(full, NOON + 86400), [])
        self.assertEqual(qwen_plan.last_days(full + [tomorrow], NOON + 86400), full[1:] + [tomorrow])
        self.assertEqual(qwen_plan.last_days(full, NOON - 6 * 86400 - 1), [])
        self.assertEqual(qwen_plan.last_days(self.reading(6), NOON), [])
        self.assertEqual(qwen_plan.last_days(full[:6], NOON), [])
        self.assertEqual(qwen_plan.last_days(full[:3] + full[4:], NOON), [])

    def test_the_fixture_puts_the_account_first_and_marks_the_rest_local(self):
        r = fixture("qwen-plan-days")
        self.assertEqual(
            rows(r),
            [
                ("qwen_plan", "12% used", ""),
                ("today", "1M tokens", "Token Plan account · 1 local session"),
                ("7d", "7M tokens", "Token Plan account · 1 local session"),
                ("30d", "170 tokens", "local transcripts · 1 session"),
                ("all", "170 tokens", "local transcripts · 1 session"),
            ],
        )
        self.assertEqual([row["showMeter"] for row in r["quotaWindows"]], [True, False, False, False, False])
        self.assertEqual((r["summary"]["text"], r["summary"]["pct"]), ("12%", 12.4))
        self.assertEqual((len(r["details"]["planDays"]), r["details"]["planDays"][-1]["total"]), (7, 1000000))
        # The statistics of the device keep counting its own transcripts.
        self.assertEqual([(period["tokens"], period["sessions"]) for period in r["details"]["periods"]], [(170, 1)] * 4)
        self.assertEqual(r["details"]["stats"]["totalTokens"], 170)
        self.assertEqual((r["details"]["planError"], r["sections"]), ("", []))

    def test_without_local_sessions_the_account_rows_follow_the_plan(self):
        r = normalized(PLAN, {"days": self.reading()}, sessions=None)
        self.assertEqual(
            rows(r),
            [("qwen_plan", "12% used", ""), ("today", "1M tokens", "Token Plan account"), ("7d", "7M tokens", "Token Plan account")],
        )
        self.assertTrue(r["ok"])

    def test_an_incomplete_reading_leaves_every_row_local(self):
        r = normalized(PLAN, {"days": self.reading(6)})
        self.assertEqual(
            rows(r),
            [
                ("qwen_plan", "12% used", ""),
                *(
                    ("today", "170 tokens · 1 session", ""),
                    ("7d", "170 tokens · 1 session", ""),
                    ("30d", "170 tokens · 1 session", ""),
                    ("all", "170 tokens · 1 session", ""),
                ),
            ],
        )
        self.assertNotIn("planDays", r["details"])

    def test_days_without_a_plan_add_no_rows(self):
        # Signed out: as before the day counts existed.
        r = normalized({"error": "login"}, {"days": self.reading()})
        self.assertEqual((r["ok"], r["details"]["planError"]), (True, "login"))
        self.assertEqual(
            rows(r),
            [
                ("today", "170 tokens · 1 session", ""),
                ("7d", "170 tokens · 1 session", ""),
                ("30d", "170 tokens · 1 session", ""),
                ("all", "170 tokens · 1 session", ""),
            ],
        )
        self.assertNotIn("planDays", r["details"])

    def test_a_reading_that_failed_is_named_beside_the_plan(self):
        r = normalized(PLAN, {"error": "unavailable"})
        self.assertEqual((r["details"]["planError"], r["sections"][0]["text"]), ("unavailable", UNANSWERED))
        self.assertEqual([key for key, _detail, _note in rows(r)], ["qwen_plan", "today", "7d", "30d", "all"])
        self.assertNotIn("planDays", r["details"])

    def test_every_note_is_one_translatable_sentence(self):
        raw = normalize_qwen({"id": "qwen", "now": NOON, "inputs": {"usage": {"sessions": []}, "plan": PLAN, "planUsage": {"days": self.reading()}}})
        today, week = raw["quotaWindows"][1:]
        self.assertEqual(
            (today["detail"].template, today["detail"].args, today["note"].template, today["note"].args),
            ("%1 tokens", ["1M"], "Token Plan account", []),
        )
        self.assertEqual(week["note"].template, "Token Plan account")
        raw = normalize_qwen(
            {"id": "qwen", "now": NOON, "inputs": {"usage": {"sessions": [{"usage": LOCAL}]}, "plan": PLAN, "planUsage": {"days": self.reading()}}}
        )
        self.assertEqual(
            [row["note"].template for row in raw["quotaWindows"][1:]],
            ["Token Plan account · %1 local session"] * 2 + ["local transcripts · %1 session"] * 2,
        )


if __name__ == "__main__":
    unittest.main()
