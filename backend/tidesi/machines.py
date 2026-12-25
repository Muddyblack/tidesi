"""Usage history shared between one person's machines, through a synced folder.

A quota belongs to an account, not to a machine: what a laptop used this
morning is missing from the desktop's chart, whose line then jumps. With a
folder set (Settings → Data), every machine writes one file of its own into it
and reads the others'; something else — Syncthing, Nextcloud, a network share —
carries the files. tideSI itself sends nothing anywhere.

``tidesi-<id>.json``, the only file a machine ever writes::

    {"tidesi": 1, "id": "3f9a1c2b", "name": "desk", "updatedAt": 1.7e9,
     "series": {"s": {"provider": "claude", "login": "8d0e4f11", "window": "session"}},
     "points": [{"t": 1.7e12, "s": 23}, …],
     "days": [{"date": "2026-01-31", "tokens": 1200000}, …]}

Nothing is counted twice: a machine's points are what it recorded itself, never
what it read here, and what it read is handed to the frontend to draw but not
stored in its own history. Readings are only joined where both machines know
they are signed in to the same account (tidesi.identity's digest of the login),
because the same series name on two machines can be two people's quotas. The
file holds percentages, times, token totals and the machine's name — no
prompts, no folder or project names, no credentials.
"""

import glob
import json
import os
import platform
import secrets
import time

from . import accounts, history, paths
from .contract import finite_number

VERSION = 1
ID_FILE = "machine-id"
FILE_GLOB = "tidesi-*.json"
# The charts look back a month; a little more keeps their left edge filled.
KEEP_DAYS = 35
# A file bigger than this is not one of ours.
MAX_BYTES = 8 * 1024 * 1024
MAX_MACHINES = 32


def _is_id(value):
    return isinstance(value, str) and len(value) == 8 and all(char in "0123456789abcdef" for char in value)


def machine_id():
    """This machine's own random id, made on first use and kept beside the
    history. Not the hostname: two machines may well share one."""
    path = os.path.join(paths.history_dir(), ID_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            stored = fh.read().strip()
        if _is_id(stored):
            return stored
    except OSError:
        pass
    fresh = secrets.token_hex(4)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(fresh + "\n")
    return fresh


def _name():
    return (platform.node() or "").split(".", 1)[0][:60] or "?"


def _text(value, limit=60):
    text = value.strip() if isinstance(value, str) else ""
    return text[:limit] if text.isprintable() else ""


def _series(providers):
    """{history key: which quota it is} for every series whose account is known."""
    found = {}
    for provider in providers if isinstance(providers, list) else []:
        if not isinstance(provider, dict):
            continue
        login = provider.get("login")
        login = _text(login.get("key")) if isinstance(login, dict) else ""
        base = accounts.base_id(_text(provider.get("id")))
        if not login or not base:
            continue
        for entry in provider.get("series") or []:
            if not isinstance(entry, dict):
                continue
            key, window = _text(entry.get("key")), _text(entry.get("window"))
            if key and window:
                found[key] = {"provider": base, "login": login, "window": window}
    return found


def _quota(entry):
    """What makes two series the same quota, or None for a malformed entry."""
    if not isinstance(entry, dict):
        return None
    parts = tuple(_text(entry.get(field)) for field in ("provider", "login", "window"))
    return parts if all(parts) else None


def _days(value):
    out = []
    for day in value if isinstance(value, list) else []:
        if not isinstance(day, dict):
            continue
        tokens = finite_number(day.get("tokens"), minimum=0)
        date = _text(day.get("date"), 10)
        if tokens and len(date) == 10:
            out.append({"date": date, "tokens": int(tokens)})
    return out[-KEEP_DAYS:]


def _read(path):
    """One machine's file, or None when it is missing, half-synced or not ours."""
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return None
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("tidesi") != VERSION or not _is_id(data.get("id")):
        return None
    return data


def _own_points(keys, since):
    stored = history.normalize(history._read(os.path.join(paths.history_dir(), "usage-history-latest.json")) or [])
    out = []
    for point in stored:
        if point["t"] < since:
            continue
        kept = {key: point[key] for key in keys if finite_number(point.get(key)) is not None}
        if kept:
            out.append({"t": point["t"], **kept})
    return out


def _translated(data, mine, since):
    """Another machine's points under this machine's series names, leaving out
    every quota this machine does not have."""
    names = {}
    series = data.get("series")
    for key, entry in series.items() if isinstance(series, dict) else ():
        own = mine.get(_quota(entry))
        if own:
            names[key] = own
    if not names:
        return []
    out = []
    for point in data.get("points") if isinstance(data.get("points"), list) else []:
        t = history.point_time(point)
        if t is None or t < since:
            continue
        values = {names[key]: point[key] for key in names if finite_number(point.get(key)) is not None}
        if values:
            out.append({"t": t, **values})
    return out


def _error(message):
    return {"error": message}


def sync(payload, now=None):
    """Write this machine's file and read the others'.

    ``payload`` is what only the frontend knows: ``{"folder", "providers": [{id,
    login, series: [{window, key}]}], "days": [{date, tokens}]}``. Returns
    ``{"ok", "folder", "points", "machines"}`` or ``{"error"}``."""
    now = time.time() if now is None else now
    asked = payload.get("folder") if isinstance(payload, dict) else None
    if not isinstance(asked, str) or not asked.strip():
        return _error("no folder to share the history through")
    folder = os.path.expanduser(asked.strip())
    if not os.path.isabs(folder):
        return _error("the shared folder needs a full path")
    if not os.path.isdir(folder):
        # Its last part may be new; a missing parent is a typo, or a share that
        # is not mounted, and a folder made there would be shared with nobody.
        try:
            os.mkdir(folder)
        except OSError:
            return _error(f"could not open {folder}")

    since = (now - KEEP_DAYS * 86400) * 1000
    try:
        own_id = machine_id()
    except OSError as exc:
        return _error(f"could not write to {paths.history_dir()}: {exc.strerror}")
    own_path = os.path.join(folder, f"tidesi-{own_id}.json")
    series = _series(payload.get("providers"))
    # A provider that failed just now names no series; what it had before stands.
    # The same goes for the totals, before the first refresh after a start.
    previous = _read(own_path) or {}
    known = previous.get("series")
    for key, entry in known.items() if isinstance(known, dict) else ():
        if _quota(entry):
            series.setdefault(key, {"provider": entry["provider"], "login": entry["login"], "window": entry["window"]})
    own = {
        "tidesi": VERSION,
        "id": own_id,
        "name": _name(),
        "updatedAt": int(now),
        "series": series,
        "points": _own_points(list(series), since),
        "days": _days(payload.get("days")) or _days(previous.get("days")),
    }
    tmp = os.path.join(folder, f".tidesi-{own_id}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(own, fh, separators=(",", ":"), ensure_ascii=False)
        history.replace(tmp, own_path)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return _error(f"could not write to {folder}: {exc.strerror}")

    # One entry per machine: a sync conflict leaves a second copy of a file
    # beside it, and the newer of the two is the machine's own last word.
    others = {}
    for path in glob.glob(os.path.join(glob.escape(folder), FILE_GLOB)):
        data = _read(path)
        if data is None or data["id"] == own_id:
            continue
        other = others.get(data["id"])
        if other is None or (finite_number(data.get("updatedAt")) or 0) > (finite_number(other.get("updatedAt")) or 0):
            others[data["id"]] = data
    recent = sorted(others.values(), key=lambda data: finite_number(data.get("updatedAt")) or 0, reverse=True)[:MAX_MACHINES]

    mine = {_quota(entry): key for key, entry in series.items()}
    points = []
    machines = [{"id": own_id, "name": own["name"], "updatedAt": own["updatedAt"], "days": own["days"], "self": True}]
    for data in recent:
        points = history.union(points, _translated(data, mine, since))
        machines.append(
            {
                "id": data["id"],
                "name": _text(data.get("name")) or data["id"],
                "updatedAt": int(finite_number(data.get("updatedAt"), minimum=0) or 0),
                "days": _days(data.get("days")),
                "self": False,
            }
        )
    return {"ok": True, "folder": asked, "points": points, "machines": machines}
