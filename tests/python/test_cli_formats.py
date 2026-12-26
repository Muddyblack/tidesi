"""tidesi-cli --format waybar | tmux, --left, and the limits they colour by."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import _support  # noqa: F401  (sys.path)
from tidesi import cli, render


def provider(label, text, pct, **extra):
    return {"id": label.lower(), "label": label, "ok": True, "summary": {"text": text, "pct": pct}, "quotaWindows": [], **extra}


class FormatsTest(unittest.TestCase):
    def setUp(self):
        self.settings = {}

    def run_cli(self, providers, *args):
        env = {"schemaVersion": 1, "providers": providers}
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config = os.path.join(directory, "settings.json")
            with open(config, "w", encoding="utf-8") as fh:
                json.dump(self.settings, fh)
            with (
                mock.patch.dict(os.environ, {"TIDESI_CONFIG": config}),
                mock.patch.object(cli, "_stdin_envelope_waiting", return_value=True),
                mock.patch("sys.stdin", io.StringIO(json.dumps(env))),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def waybar(self, providers, *args):
        code, out, _ = self.run_cli(providers, "--format", "waybar", *args)
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n"), 1)
        return json.loads(out)

    def test_waybar_line(self):
        windows = [
            {"key": "session", "label": "Session", "pct": 23, "showMeter": True},
            {"key": "gone", "label": "Gone", "pct": 1, "showMeter": True, "available": False},
            {"key": "balance", "label": "Balance", "detail": "$4", "showMeter": False},
        ]
        data = self.waybar([provider("Claude", "23%", 23, quotaWindows=windows), provider("Z.AI", "71%", 71)])
        self.assertEqual(data["text"], "Claude 23%  Z.AI 71%")
        self.assertEqual((data["class"], data["percentage"]), ("warning", 71))
        self.assertIn("  Session: 23%", data["tooltip"])
        self.assertIn("  Balance: $4", data["tooltip"])
        self.assertNotIn("Gone", data["tooltip"])

    def test_waybar_classes(self):
        self.assertEqual(self.waybar([provider("A", "5%", 5)])["class"], "ok")
        self.assertEqual(self.waybar([provider("A", "90%", 90)])["class"], "critical")
        failed = {"id": "a", "label": "A", "ok": False, "error": "not <logged> in & out"}
        data = self.waybar([failed])
        self.assertEqual((data["class"], data["text"]), ("error", "A —"))
        # Both fields are markup to waybar.
        self.assertIn("not &lt;logged&gt; in &amp; out", data["tooltip"])

    def test_tmux_line(self):
        code, out, _ = self.run_cli([provider("A#1", "5%", 5), provider("B", "75%", 75), provider("C", "95%", 95)], "--format=tmux")
        self.assertEqual(code, 0)
        self.assertEqual(out, "A##1 5%  B #[fg=yellow]75%#[fg=default]  C #[fg=red]95%#[fg=default]\n")

    def test_left_turns_percentages_only_and_keeps_the_colour_of_used(self):
        providers = [provider("A", "95%", 95), provider("B", "$4.20", 10)]
        self.assertEqual(self.run_cli(providers, "--format", "tmux", "--left")[1], "A #[fg=red]5%#[fg=default]  B $4.20\n")
        self.assertEqual(self.run_cli(providers, "--compact", "--left")[1], "A 5%  B $4.20\n")
        self.assertEqual(self.waybar(providers, "--left")["class"], "critical")
        # Never without asking, whatever the widget shows.
        self.settings = {"showLeft": True}
        self.assertEqual(self.run_cli(providers, "--compact")[1], "A 95%  B $4.20\n")

    def test_limits_come_from_the_settings(self):
        self.settings = {"alerts": {"warn": 40, "critical": 50}}
        self.assertEqual(self.waybar([provider("A", "45%", 45)])["class"], "warning")
        self.assertEqual(self.waybar([provider("A", "50%", 50)])["class"], "critical")

    def test_limits_follow_the_rule_of_the_frontends(self):
        for alerts, expected in (
            (None, (70, 90)),
            ({"warn": 80, "critical": 60}, (80, 81)),
            ({"warn": "x", "critical": 400}, (70, 100)),
            ({"warn": True}, (70, 90)),
        ):
            with self.subTest(alerts=alerts):
                self.assertEqual(render.limits({"alerts": alerts}), expected)

    def test_an_unknown_format_is_refused(self):
        for args in (("--format", "polybar"), ("--format",), ("--format=",)):
            code, out, err = self.run_cli([], *args)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("waybar or tmux", err)


if __name__ == "__main__":
    unittest.main()
