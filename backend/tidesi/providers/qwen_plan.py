"""QwenCloud Token Plan (Individual) quota, from the official QwenCloud CLI.

A Token Plan API key cannot read its own quota. ``qwencloud subscription
tokenplan status`` can, with the login the CLI keeps for itself, so no
credential is handled here. It makes no model call and spends no credits.

The same login returns the plan's usage history, one row per day, through
``qwencloud usage summary``.

Off unless the user asks for it (settings -> Plan quota, or WIDGET_QWEN_PLAN=1),
because that login can also write the account's configuration. Only these two
read commands are ever run, and the login is never started from here.
"""

import datetime
import json
import shutil
import subprocess

from .. import paths
from ..contract import epoch_of

ARGS = ("subscription", "tokenplan", "status", "--edition", "individual", "--format", "json")
USAGE_ARGS = ("usage", "summary")
# The CLI hands out at most 14 calendar days, which is all a weekly row needs.
USAGE_DAYS = 7
METRICS = {"input": "uncached_input_tokens", "cacheRead": "cached_tokens", "output": "output_tokens"}
_TIMEOUT = 20
# The CLI's exit code for a missing or expired login.
_NOT_SIGNED_IN = 2


def _binary():
    return shutil.which("qwencloud") or ""


def _call(args):
    """(exit code, stdout) of one CLI call, or the result of one that could not answer."""
    binary = _binary()
    if not binary:
        return {"error": "missing"}
    try:
        done = subprocess.run(
            [binary, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT,
            **paths.no_window(),
        )
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except OSError:
        return {"error": "missing"}
    except subprocess.SubprocessError:
        return {}
    return done.returncode, done.stdout


def _result(done, parse):
    """What the CLI said through ``parse``, or the error that kept it from saying."""
    if isinstance(done, dict):
        return done
    code, stdout = done
    if code == _NOT_SIGNED_IN:
        return {"error": "login"}
    if code != 0:
        return {"error": "unavailable"}
    return parse(stdout) or {}


def _count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 2**63 or value != int(value):
        return None
    return int(value)


def parse_status(text):
    """The active Individual plan's monthly window, or None without one."""
    try:
        plan = json.loads(text).get("individual")
    except (ValueError, AttributeError):
        return None
    if not isinstance(plan, dict) or plan.get("status") != "active":
        return None
    tiers = plan.get("tiers")
    for window in tiers if isinstance(tiers, list) else []:
        if not isinstance(window, dict) or window.get("windowType") != "monthly":
            continue
        used = window.get("usedPct")
        if isinstance(used, bool) or not isinstance(used, (int, float)) or not 0 <= used <= 100:
            continue
        name = plan.get("name")
        return {"name": name if isinstance(name, str) else "", "usedPct": used, "resetAt": epoch_of(window.get("resetAt"))}
    return None


def usage_args(now):
    """``usage summary`` for the last USAGE_DAYS calendar days, in local time."""
    today = datetime.datetime.fromtimestamp(now).date()
    start = today - datetime.timedelta(days=USAGE_DAYS - 1)
    return (*USAGE_ARGS, "--from", start.isoformat(), "--to", today.isoformat(), "--format", "json")


def parse_days(text):
    """What the account used per calendar day, oldest first: ``from``, ``to`` and
    the counts ``input``, ``cacheRead`` and ``output``, which add up to
    ``total``. None unless every day of the reading is complete."""
    try:
        plan = json.loads(text)["token_plan_usage"]
        rows = plan["rows"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(plan, dict) or not isinstance(rows, list) or not rows:
        return None
    if any(plan.get(field) != "complete" for field in ("data_status", "collection_status")):
        return None
    days = []
    for row in rows:
        period = row.get("period") if isinstance(row, dict) else None
        usage = row.get("usage") if isinstance(row, dict) else None
        if not isinstance(period, dict) or not isinstance(usage, list):
            return None
        start, end = epoch_of(period.get("from")), epoch_of(period.get("to"))
        metrics = {item.get("metric"): item.get("value") for item in usage if isinstance(item, dict)}
        counts = {key: _count(metrics.get(metric)) for key, metric in METRICS.items()}
        if not 0 < start < end or None in counts.values():
            return None
        days.append({"from": start, "to": end, **counts, "total": sum(counts.values())})
    return {"days": sorted(days, key=lambda day: day["from"])}


def last_days(days, now):
    """The last USAGE_DAYS days of a reading, the one holding ``now`` last, or
    [] unless it holds today and every day before that without a gap."""
    days = sorted(days, key=lambda day: day["from"])
    index = next((i for i, day in enumerate(days) if day["from"] <= now < day["to"]), None)
    if index is None or index + 1 < USAGE_DAYS:
        return []
    week = days[index + 1 - USAGE_DAYS : index + 1]
    if any(later["from"] != earlier["to"] for earlier, later in zip(week, week[1:])):
        return []
    return week


def get_qwen_plan():
    """The plan, ``{"error": …}`` when the CLI cannot say, or {} without either."""
    return _result(_call(ARGS), parse_status)


def get_qwen_plan_usage(now):
    """The account's day counts as ``{"days": […]}``, ``{"error": …}`` when the
    CLI cannot say, or {} without either."""
    return _result(_call(usage_args(now)), parse_days)
