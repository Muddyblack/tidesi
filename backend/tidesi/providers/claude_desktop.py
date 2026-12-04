"""Claude Desktop's own record of the plan usage it shows (issue #115).

Claude Desktop signs in with a login of its own, kept encrypted in the system
keyring, and writes no ``.credentials.json`` for this widget to read. It does
keep a plain-text history of the usage it fetches, though:
``<userData>/plan-usage-history.json``:

    {"version": 2, "samples": [{"t": <epoch ms>, "org": "<organization uuid>",
                                "u": {"fh": 20, "sd": 53, ...}}]}

``u`` holds the utilization percentages of the limits the API reports, under
short names (``EXPANDED`` below). The app appends a sample at most every 4.5
minutes per organisation, from a poll that runs every 5–15 minutes while it is
open, and drops samples after 30 days. Reset times are not kept.

Read, never written; no token is touched.
"""

import glob
import os

from .. import paths
from ..http import as_json

HISTORY_FILE = "plan-usage-history.json"

# The app's short names, back to the field names of the usage API response.
EXPANDED = {
    "fh": "five_hour",
    "sd": "seven_day",
    "so": "seven_day_opus",
    "sn": "seven_day_sonnet",
    "cw": "seven_day_cowork",
    "oa": "seven_day_oauth_apps",
}
# Weekly budgets scoped to one model or surface, shown as rows of their own.
SCOPED = {"so": "Opus", "sn": "Sonnet", "cw": "Cowork"}

# The app polls every 15 minutes at most while it runs; a sample much older
# than that means it is closed or the machine was idle, and a five-hour
# percentage from then says nothing about now.
MAX_AGE_MS = 60 * 60 * 1000


def user_data_dirs():
    """Where Claude Desktop keeps its data (Electron's userData), best first.

    On Windows the MSIX package's writes to %APPDATA% are redirected into the
    package's own folder, so those are looked in after the plain one."""
    dirs = [os.path.join(base, "Claude") for base in paths.electron_app_data_dirs()]
    if paths.IS_WINDOWS:
        local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        pattern = os.path.join(local, "Packages", "*Claude*", "LocalCache", "Roaming", "Claude")
        dirs.extend(sorted(glob.glob(pattern)))
    return list(dict.fromkeys(dirs))


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _latest_sample(org_uuid):
    """The newest sample for ``org_uuid`` (any organisation when it is empty),
    across the install folders, or None."""
    best = None
    for directory in user_data_dirs():
        path = os.path.join(directory, HISTORY_FILE)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                parsed = as_json(f.read())
        except OSError:
            continue
        samples = parsed.get("samples") if isinstance(parsed, dict) else None
        for sample in samples if isinstance(samples, list) else ():
            if not isinstance(sample, dict) or not isinstance(sample.get("u"), dict):
                continue
            t = _number(sample.get("t"))
            if t is None:
                continue
            # A sample with no organisation is from the app's first file format,
            # written before it recorded one: it can only be the one login's.
            if org_uuid and sample.get("org") not in (org_uuid, None):
                continue
            if best is None or t > best[0]:
                best = (t, sample)
    return best


def plan_usage(org_uuid, now_ms):
    """The newest usage Claude Desktop recorded, in the usage API's shape.

    ``{"usage": {...}, "sampledAt": <epoch ms>}``: ``usage`` as
    ``api/oauth/usage`` answers it, with ``resets_at`` unknown, and scoped weekly
    budgets as ``limits`` entries. None when there is no sample, or the newest
    one is too old to stand for the current usage.
    """
    found = _latest_sample(org_uuid)
    if found is None:
        return None
    sampled_at, sample = found
    if now_ms - sampled_at > MAX_AGE_MS:
        return None
    short = sample["u"]
    usage = {}
    for key, name in EXPANDED.items():
        pct = _number(short.get(key))
        if pct is not None:
            usage[name] = {"utilization": pct, "resets_at": None}
    limits = [
        {"kind": "weekly_scoped", "group": "weekly", "percent": short[key], "resets_at": None, "scope": {"model": {"display_name": label}}}
        for key, label in SCOPED.items()
        if _number(short.get(key)) is not None
    ]
    if limits:
        usage["limits"] = limits
    if not usage:
        return None
    return {"usage": usage, "sampledAt": int(sampled_at)}
