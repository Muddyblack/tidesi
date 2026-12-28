"""The devices of a ChatGPT account that Codex can be remote-controlled on.

Read with Codex's own sign-in from the list the ChatGPT apps use. This is a
private API: any failure only hides the Remote tab, never the quota. Only the
fields shown are kept (no environment or installation ids), and nothing is
written to disk or enabled on any device.
"""

import os
import urllib.parse

from ..http import as_json, fetch_json

ENVIRONMENTS_URL = "https://chatgpt.com/backend-api/wham/remote/control/environments"
MAX_PAGES = 5  # a runaway cursor must not hold up the refresh
TIMEOUT_SECONDS = 5


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _device(row):
    name = _text(row.get("display_name")) or _text(row.get("name")) or _text(row.get("host_name"))
    if not name:
        return None
    return {
        "name": name,
        "online": row.get("online") is True,
        "busy": row.get("busy") is True,
        "app": " ".join(filter(None, (_text(row.get("client_name")), _text(row.get("client_version"))))),
        "os": " ".join(filter(None, (_text(row.get("os")), _text(row.get("os_version"))))),
        "lastSeenAt": _text(row.get("last_seen_at")),
    }


def get_environments(token, account_id=""):
    """The account's devices, online ones first, or None when unavailable."""
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "codex-cli", "Accept": "application/json"}
    if account_id:
        headers["chatgpt-account-id"] = account_id
    devices, cursor = [], ""
    for _ in range(MAX_PAGES):
        url = ENVIRONMENTS_URL + ("?" + urllib.parse.urlencode({"cursor": cursor}) if cursor else "")
        result = fetch_json(url, headers=headers, timeout=TIMEOUT_SECONDS, fixture_path=os.environ.get("CODEX_REMOTE_RESPONSE_FILE"))
        body = as_json(result.body) if result.status == 200 else None
        if not isinstance(body, dict) or not isinstance(body.get("items"), list):
            return None
        devices += filter(None, (_device(row) for row in body["items"] if isinstance(row, dict)))
        cursor = _text(body.get("cursor"))
        if not cursor:
            break
    return sorted(devices, key=lambda d: (not d["online"], d["name"].casefold()))
