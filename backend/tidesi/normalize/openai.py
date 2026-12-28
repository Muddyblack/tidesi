from ..billing import empty_org_usage, price_models
from ..contract import (
    account,
    chart_window,
    chip,
    effort_chip,
    epoch_of,
    flat_window,
    jround,
    money,
    plan_chip,
    provider_base,
    provider_error,
    quota_window,
    remote_info,
    reset_text,
    resetting,
    rolling_windows,
    short_model_name,
    short_stamp,
    unavailable_window,
    window_value,
)
from ..messages import tr
from ..stats import codex_stats

REMOTE_URL = "https://chatgpt.com/codex"


def _additional_series(name, suffix):
    """The history series of an additional (per-model) Codex limit: "cx_<model>_s"
    for its 5-hour window, "_w" for its weekly one, "_m" for its 30-day one."""
    slug = "".join(c if c.isalnum() else "_" for c in str(name).lower()).strip("_") or "model"
    return f"cx_{slug}_{suffix}"


# The plan windows Codex reports, keyed by duration. Some plans (seen on Go)
# have only a 30-day window; an unknown duration used to drop the whole plan to
# the "API" fallback.
_KINDS = (("session", 300, 18000), ("weekly", 10080, 604800), ("monthly", 43200, 2592000))
_KIND_NAMES = tuple(kind for kind, _, _ in _KINDS)


def _empty_windows():
    return {kind: unavailable_window() for kind in _KIND_NAMES}


def _codex_window(w):
    if not isinstance(w, dict):
        return {"kind": "", "value": unavailable_window()}
    mins = w.get("windowDurationMins")
    mins = mins if isinstance(mins, (int, float)) and not isinstance(mins, bool) else None
    secs = w.get("limit_window_seconds")
    secs = secs if isinstance(secs, (int, float)) and not isinstance(secs, bool) else None
    kind = next((k for k, m, sec in _KINDS if mins == m or secs == sec), "")
    pct = w["usedPercent"] if w.get("usedPercent") is not None else w.get("used_percent")
    reset = w["resetsAt"] if w.get("resetsAt") is not None else w.get("reset_at")
    value = unavailable_window() if kind == "" else window_value(pct, reset, True)
    # A duration alone is not evidence of an active session allowance. Treat
    # zero usage without a reset as a placeholder; keep zero with a reset
    # (including Spark), and keep nonzero usage even if its reset is missing.
    if kind == "session" and value["pct"] == 0 and value["resetAt"] <= 0:
        value = unavailable_window()
    return {"kind": kind, "value": value}


def _assign_codex_window(base, w):
    c = _codex_window(w)
    # Never let a second window of the same length (or an empty placeholder)
    # overwrite one already read.
    if c["kind"] != "" and not base[c["kind"]]["available"]:
        base[c["kind"]] = c["value"]


def _reset_credits(p):
    """Banked rate-limit resets the app-server reports: how many are available
    and, when it lists them, when each expires. Absent on plans without them."""
    rc = p.get("rateLimitResetCredits")
    if not isinstance(rc, dict):
        return {"count": 0, "credits": []}
    credits = []
    for c in rc.get("credits") or []:
        if isinstance(c, dict) and c.get("status") in (None, "available"):
            credits.append({"title": str(c.get("title") or ""), "expiresAt": c.get("expiresAt") or 0})
    count = rc.get("availableCount")
    count = count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 0
    return {"count": max(count, len(credits)), "credits": sorted(credits, key=lambda c: c["expiresAt"] or float("inf"))}


def _reset_credit_chip(rc):
    if rc["count"] <= 0:
        return None
    lines = [tr("%1 usage-limit reset available. Redeem it in Codex with /usage or at chatgpt.com/codex/settings/usage.", rc["count"])]
    for c in rc["credits"]:
        lines.append((c["title"] or tr("Reset")) + (tr(" · expires %1", reset_text(c["expiresAt"])) if c["expiresAt"] else ""))
    text = tr("↻ %1 reset", rc["count"]) if rc["count"] == 1 else tr("↻ %1 resets", rc["count"])
    return chip(text, "good", "\n".join(lines))


def codex_normalize(p):
    main = p.get("rateLimits") or p.get("rate_limit")
    base = _empty_windows()
    if main is not None:
        _assign_codex_window(base, main.get("primary") or main.get("primary_window"))
        _assign_codex_window(base, main.get("secondary") or main.get("secondary_window"))

    by_id = p.get("rateLimitsByLimitId")
    additional = []
    if by_id is not None:
        for key, s in by_id.items():
            if key == "codex":
                continue
            entry = {
                "name": s.get("limitName") or s.get("limitId") or key,
                **_empty_windows(),
                "limitReached": s.get("rateLimitReachedType") is not None,
            }
            _assign_codex_window(entry, s.get("primary"))
            _assign_codex_window(entry, s.get("secondary"))
            additional.append(entry)
    else:
        for i, lim in enumerate(p.get("additional_rate_limits") or []):
            r = lim.get("rate_limit") or {}
            entry = {
                "name": lim.get("limit_name") or f"Model {i + 1}",
                **_empty_windows(),
                "limitReached": r.get("limit_reached") is True,
            }
            _assign_codex_window(entry, r.get("primary_window"))
            _assign_codex_window(entry, r.get("secondary_window"))
            additional.append(entry)

    m = main or {}
    return {
        **base,
        "limitReached": (m.get("limit_reached") is True) or (m.get("rateLimitReachedType") is not None),
        "planType": m.get("planType") or p.get("plan_type") or "",
        "additional": additional,
        "resetCredits": _reset_credits(p),
    }


def openai_account(creds, plan, stats, reset_credits=None):
    """Codex / ChatGPT identity: the account, the live model and reasoning
    effort of the newest rollout, the plan."""
    model = (stats or {}).get("model") or ""
    return account(
        creds.get("email") or creds.get("accountId") or tr("Codex / ChatGPT User"),
        [
            chip(short_model_name(model), "accent") if model else None,
            effort_chip((stats or {}).get("effortLevel")),
            plan_chip(plan),
            _reset_credit_chip(reset_credits or {"count": 0}),
        ],
    )


def _remote(devices):
    """Distinguish an empty device list from an unavailable lookup."""
    if devices is None:
        return None
    rows = []
    for device in devices:
        if not isinstance(device, dict) or not device.get("name"):
            continue
        online = device.get("online") is True
        about = " · ".join(filter(None, (device.get("app"), device.get("os"))))
        seen = short_stamp(epoch_of(device.get("lastSeenAt")))
        # One whole template per case: a translated part inside another
        # message's argument would stay in English.
        if online:
            detail = tr("Online · %1", about) if about else tr("Online")
        else:
            detail = tr("Offline · last seen %1", seen) if seen else tr("Offline")
        state = ("busy" if device.get("busy") is True else "online") if online else "offline"
        rows.append({"name": device["name"], "state": state, "detail": detail, "url": REMOTE_URL})
    if not rows:
        return remote_info("off", tr("Remote devices"), tr("No devices are set up for Codex remote control on this account."))
    online_count = sum(row["state"] != "offline" for row in rows)
    return remote_info(
        "online" if online_count else "offline",
        tr("Remote devices"),
        tr("%1 online · %2 devices", online_count, len(rows)) if len(rows) != 1 else tr("%1 online · 1 device", online_count),
        REMOTE_URL,
        tr("Open chatgpt.com/codex ↗"),
        tr("Devices with Codex remote control set up on this account."),
        instances=rows,
    )


def normalize_openai(raw):
    now = raw["now"]
    inp = raw["inputs"]
    creds = inp.get("credentials") or {}
    has_key = (creds.get("openaiApiKey") or "") != ""
    logged_in = (creds.get("codexLoggedIn") is True) or ((creds.get("codexAccessToken") or "") != "")
    codex = codex_normalize(inp.get("codex") or {})
    codex_available = any(codex[kind]["available"] for kind in _KIND_NAMES)
    stats = codex_stats(inp.get("stats"), now)
    org_error = inp.get("orgUsageError") or ""
    org_available = isinstance(inp.get("orgUsage"), dict) and isinstance(inp["orgUsage"].get("data"), list)
    if inp.get("orgUsage") is not None:
        entries = [item for r in (inp["orgUsage"].get("data") or []) for item in (r.get("results") or [])]
        org = price_models(entries, inp.get("pricing") or {})
    else:
        org = empty_org_usage()
    plan = codex.get("planType") or creds.get("planType") or ""

    details = {
        "hasApiKey": has_key,
        "codexLoggedIn": logged_in,
        "email": creds.get("email") or "",
        "planType": plan,
        "orgId": creds.get("orgId") or "",
        "accountId": creds.get("accountId") or "",
        "authMode": creds.get("authMode") or "",
        "codex": {
            "available": codex_available,
            "limitReached": codex["limitReached"],
            "session": codex["session"],
            "weekly": codex["weekly"],
            "monthly": codex["monthly"],
            "additional": codex["additional"],
            "resetCredits": codex["resetCredits"],
        },
        "organizationUsage": org,
        "organizationUsageAvailable": org_available,
        "organizationUsageError": org_error,
        "stats": stats,
        "remote": _remote(inp.get("remote")),
    }

    if not has_key and not logged_in:
        return provider_error("openai", "OpenAI", "#10a37f", now, tr("OpenAI: no API key or Codex login"), details)

    if codex_available:
        # Only the windows the plan actually reports. Plans without a 5-hour
        # window exist (OpenAI dropped it from some), and listing it anyway put
        # an empty "0%" row in the popups and a fake 0% on the pill.
        session_on, weekly_on, monthly_on = (codex[k]["available"] for k in ("session", "weekly", "monthly"))
        headline = codex["session"] if session_on else codex["weekly"] if weekly_on else codex["monthly"]
        r = provider_base("openai", "OpenAI", "#10a37f", now)
        r["account"] = openai_account(creds, plan, stats, codex["resetCredits"])
        r["summary"] = {
            "pct": headline["pct"],
            "text": f"{jround(headline['pct'])}%",
            "detail": plan + (f" · {creds.get('email')}" if (creds.get("email") or "") != "" else ""),
            "hasChart": True,
        }
        quota_windows = []
        if session_on:
            quota_windows.append(
                quota_window("codex_session", tr("Codex 5-hour"), codex["session"], tr("ChatGPT/Codex plan window"), history="cp", period=18000000)
            )
        if weekly_on:
            quota_windows.append(
                quota_window("codex_weekly", tr("Codex weekly"), codex["weekly"], tr("Secondary plan window"), history="cw", period=604800000)
            )
        if monthly_on:
            quota_windows.append(
                quota_window(
                    "codex_monthly",
                    tr("Codex 30-day"),
                    codex["monthly"],
                    tr("Limit reached") if codex["limitReached"] and codex["monthly"]["pct"] >= 100 else tr("ChatGPT/Codex plan window"),
                    history="cm",
                    period=2592000000,
                )
            )
        for a in codex["additional"]:
            if a["session"]["available"]:
                quota_windows.append(
                    quota_window(
                        "additional",
                        tr("%1 · 5-hour", a["name"]),
                        a["session"],
                        tr("Limit reached") if a["limitReached"] else "",
                        history=_additional_series(a["name"], "s"),
                        period=18000000,
                    )
                )
            if a["weekly"]["available"]:
                quota_windows.append(
                    quota_window(
                        "additional", tr("%1 · weekly", a["name"]), a["weekly"], "", history=_additional_series(a["name"], "w"), period=604800000
                    )
                )
            if a["monthly"]["available"]:
                quota_windows.append(
                    quota_window(
                        "additional", tr("%1 · 30-day", a["name"]), a["monthly"], "", history=_additional_series(a["name"], "m"), period=2592000000
                    )
                )
        r["quotaWindows"] = quota_windows
        if org_error:
            r["quotaWindows"].append(flat_window("openai_org_usage", tr("Organization usage unavailable"), 0, 0, org_error, False))
        r["slots"] = []
        if session_on:
            r["slots"].append(
                {
                    "pct": codex["session"]["pct"],
                    "color": "#10a37f",
                    "text": None,
                    "tooltip": tr("Codex 5h: %1% left", jround(100 - codex["session"]["pct"])),
                }
            )
        if weekly_on:
            r["slots"].append(
                {
                    "pct": codex["weekly"]["pct"],
                    "color": "#10a37f",
                    "text": None,
                    "tooltip": tr("Codex weekly: %1% left", jround(100 - codex["weekly"]["pct"])),
                }
            )
        if monthly_on:
            r["slots"].append(
                {
                    "pct": codex["monthly"]["pct"],
                    "color": "#10a37f",
                    "text": None,
                    "tooltip": tr("Codex 30-day: %1% left", jround(100 - codex["monthly"]["pct"])),
                }
            )
        if session_on or weekly_on:
            r["chartWindows"] = rolling_windows(
                "codex_primary",
                "codex_day",
                "codex_weekly",
                "cp",
                "cw",
                codex["session"],
                codex["weekly"],
                monthly_id="codex_monthly",
            )
        else:
            # A 30-day-only plan: the same four chart ranges, read off its series.
            r["chartWindows"] = [
                resetting(chart_window(id_, "cm", label, size, gran), 2592000000, codex["monthly"])
                for id_, label, size, gran in (
                    ("codex_primary", "5H", 18000000, "5h"),
                    ("codex_day", "24H", 86400000, "24h"),
                    ("codex_weekly", "7D", 604800000, "7d"),
                    ("codex_monthly", "30D", 2592000000, "30d"),
                )
            ]
        r["historyValues"] = {
            **{key: codex[kind]["pct"] for kind, key in (("session", "cp"), ("weekly", "cw"), ("monthly", "cm")) if codex[kind]["available"]},
            **{
                _additional_series(a["name"], suffix): a[window]["pct"]
                for a in codex["additional"]
                for window, suffix in (("session", "s"), ("weekly", "w"), ("monthly", "m"))
                if a[window]["available"]
            },
        }
        r["details"] = details
        return r

    # Signed in or keyed, but the plan windows are not exposed. Account status
    # and org billing still render, so this is not an error state.
    r = provider_base("openai", "OpenAI", "#10a37f", now)
    if logged_in:
        r["account"] = openai_account(creds, plan, stats, codex["resetCredits"])
    r["stale"] = bool(inp.get("codexError") or org_error)
    if inp.get("codexError"):
        r["error"] = (
            tr("Codex login expired. Run codex login to sign in again.")
            if inp.get("codexError") == "token expired"
            else tr("OpenAI usage refresh failed: %1", inp["codexError"])
        )
    elif org_error:
        r["error"] = org_error
    email = creds.get("email") or ""
    total_cost_text = money(org["totalCostUSD"], "USD") if org["totalCostUSD"] > 0 else tr("API")
    r["summary"] = {
        "pct": 0,
        "text": total_cost_text,
        "detail": email if email != "" else tr("API key configured"),
        "hasChart": False,
    }
    org_detail = tr("Codex signed in; no organization API key")
    if has_key:
        org_detail = tr("Organization usage available") if org_available else tr("Organization usage unavailable")
    if org_error:
        org_detail = org_error
    r["quotaWindows"] = [
        {
            "key": "account",
            "label": tr("API credentials"),
            "pct": 0,
            "available": True,
            "resetAt": 0,
            "resetText": "",
            "detail": org_detail,
            "showMeter": False,
        }
    ]
    r["slots"] = [{"pct": 0, "color": "#10a37f", "text": total_cost_text, "tooltip": email if email != "" else tr("API key configured")}]
    r["details"] = details
    return r
