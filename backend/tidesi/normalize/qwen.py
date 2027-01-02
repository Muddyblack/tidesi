"""Qwen Code: local activity, plus the quota and the day counts of a QwenCloud
Token Plan.

The transcripts do not say which account served a turn, so the two stay
separate: the plan window and its day counts are the plan's, not this
device's. While the reading holds today and the six days before it, its sums
stand in for the Today and Last 7 days rows, and the other period rows say
that they count this device. ``details.stats`` always
counts this device's transcripts.
"""

from ..contract import (
    MONTH,
    account,
    compact_tokens,
    flat_window,
    jround,
    monthly_window,
    note_section,
    pct_clamp,
    plan_chip,
    provider_base,
    sections,
)
from ..messages import tr
from ..providers.qwen_plan import last_days
from ..stats import opencode_stats
from .local_activity import normalize_local_activity

ACCENT = "#8a85ff"
PLAN_KEY = "qw"
# The period rows beyond what a reading of the account can hold.
LOCAL_ROWS = ("30d", "all")


def _plan_note(error):
    if error == "login":
        return tr("Token Plan quota: not signed in. Run qwencloud auth login.")
    if error == "missing":
        return tr("Token Plan quota: the QwenCloud CLI was not found. Install it, or keep Plan quota on Local.")
    if error:
        return tr("Token Plan quota: the QwenCloud CLI did not answer. The local numbers are unaffected.")
    return ""


def _add_plan(r, plan):
    pct = pct_clamp(round(plan["usedPct"], 2))
    reset_at = plan.get("resetAt", 0)
    used = tr("%1% used", jround(pct))
    r["account"] = account("", [plan_chip(plan.get("name", ""))])
    r["summary"] = {"pct": pct, "text": f"{jround(pct)}%", "detail": tr("Token Plan, this month"), "hasChart": True}
    r["quotaWindows"].insert(0, flat_window("qwen_plan", tr("Monthly credits"), pct, reset_at, used, True, history=PLAN_KEY, period=MONTH))
    r["slots"] = [{"pct": pct, "color": ACCENT, "text": f"{jround(pct)}%", "tooltip": tr("Qwen Code Token Plan: %1% used", jround(pct))}]
    r["chartWindows"] = monthly_window("qwen_plan", PLAN_KEY, False)
    r["historyValues"] = {PLAN_KEY: pct}


def _row(key, label, tokens, note):
    return flat_window(key, label, 0, 0, tr("%1 tokens", compact_tokens(tokens)), False, note=note)


def _account_note(count):
    """Where an account row's figure comes from, and how many of this device's
    sessions ran in the same time."""
    if not count:
        return tr("Token Plan account")
    if count == 1:
        return tr("Token Plan account · %1 local session", count)
    return tr("Token Plan account · %1 local sessions", count)


def _local_note(count):
    if count == 1:
        return tr("local transcripts · %1 session", count)
    return tr("local transcripts · %1 sessions", count)


def _add_days(r, days, now, periods):
    """Today and the last 7 days as the plan's usage history holds them, in place
    of the rows counted here. The rows beyond that span keep their counts and say so."""
    week = last_days(days, now)
    if not week:
        return
    local = {period["key"]: period for period in periods}
    rows = [window for window in r["quotaWindows"] if window["key"] == "qwen_plan"]
    for key, total in (("today", week[-1]["total"]), ("7d", sum(day["total"] for day in week))):
        period = local.get(key, {})
        label = period.get("label") or (tr("Today") if key == "today" else tr("Last 7 days"))
        rows.append(_row(key, label, total, _account_note(period.get("sessions", 0))))
    rows.extend(
        _row(period["key"], period["label"], period["tokens"], _local_note(period["sessions"])) for period in periods if period["key"] in LOCAL_ROWS
    )
    r["quotaWindows"] = rows
    r["details"]["planDays"] = days


def normalize_qwen(raw):
    now = raw["now"]
    plan = raw["inputs"].get("plan")
    plan = plan if isinstance(plan, dict) else {}
    has_plan = "usedPct" in plan
    usage = raw["inputs"].get("planUsage")
    days = usage.get("days") if isinstance(usage, dict) else None
    stats = opencode_stats(raw["inputs"].get("usage"), now, billed_providers=None)
    r = normalize_local_activity(now, stats, provider_id="qwen", label="Qwen Code", accent=ACCENT, mode="local", source="local Qwen Code transcripts")
    if has_plan and not r["ok"]:
        r = {**provider_base("qwen", "Qwen Code", ACCENT, now), "details": r["details"]}
    if has_plan:
        _add_plan(r, plan)
        if isinstance(days, list):
            _add_days(r, days, now, stats.get("periods") or [])
    error = plan.get("error") or (usage.get("error") or "" if isinstance(usage, dict) else "")
    r["sections"] = sections(note_section(_plan_note(error or "")))
    r["details"]["planError"] = error or ""
    return r
