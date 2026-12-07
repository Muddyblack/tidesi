"""OpenCode account-mode detection and Go quota collection.

OpenCode stores API credentials in ``$XDG_DATA_HOME/opencode/auth.json`` (or
``~/.local/share/opencode/auth.json``) as a top-level provider map. Two
provider ids matter here: ``opencode`` (Zen) and ``opencode-go`` (Go). Only
entries with ``type == "api"`` and a non-empty string ``key`` are valid
credentials.

Mode selection is deterministic: Go wins whenever a valid ``opencode-go``
entry exists, otherwise the provider is Zen. Zen has no public account-level
usage API, so Zen mode stays local-only; Go mode reads the authoritative
account endpoint.

OpenCode V2 no longer writes ``auth.json``: credentials live in the
database's ``credential`` table, all under ``integration_id`` ``opencode``,
so a V2 credential alone cannot say whether the account has Go. Those
credentials are therefore only a *probe*: the Go endpoint is asked once and
the provider switches to Go only when it answers with usage windows. Any
other answer keeps Zen mode with no error, so Zen-only accounts never get
stuck showing a Go failure. An explicit ``opencode-go`` credential keeps the
strict behaviour (Go mode, errors surfaced).

The key is held privately inside this module and never returned, logged, or
included in exceptions or output.
"""

import json
import os
import sqlite3
import time

from ..http import as_json, clean_credential, fetch_json, http_error_text

GO_USAGE_URL = "https://opencode.ai/zen/go/v1/usage"
_GO_TIMEOUT_SECONDS = 12


def _auth_path():
    # OpenCode uses xdg-basedir on every OS, including Windows. Our native
    # paths.data_home() would point at AppData there and miss its auth file.
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(data_home, "opencode", "auth.json")


def _read_auth():
    try:
        with open(_auth_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _valid_key(entry):
    """The cleaned API key for a provider entry, or "" when it is not a valid
    ``{type: "api" | "key", key: <non-empty string>}`` credential.
    ``auth.json`` writes ``"api"``; V2's credential table writes ``"key"``."""
    if not isinstance(entry, dict):
        return ""
    if entry.get("type") not in ("api", "key"):
        return ""
    return _clean_token(entry.get("key"))


def _clean_token(key):
    if not isinstance(key, str):
        return ""
    key = clean_credential(key)
    if not key or any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        return ""
    try:
        key.encode("latin-1")
    except UnicodeEncodeError:
        return ""
    return key


def _oauth_token(entry):
    """The console OAuth ``access`` token, or "" when missing or expired."""
    if not isinstance(entry, dict) or entry.get("type") != "oauth":
        return ""
    expires = entry.get("expires")
    if isinstance(expires, (int, float)) and not isinstance(expires, bool) and 0 < expires <= time.time() * 1000:
        return ""
    return _clean_token(entry.get("access"))


def _database_credentials():
    """``(go_tokens, probe_tokens)`` from OpenCode V2's ``credential`` table.

    ``opencode-go`` rows are explicit Go credentials; ``opencode`` rows may be
    Zen or Go and are only probed. Within each list API keys (which do not
    expire) come before console OAuth tokens. ``active`` is ignored on
    purpose: V2 stores the API-key row with ``active = 0``.
    """
    from . import opencode as opencode_provider

    found = {"opencode-go": ([], []), "opencode": ([], [])}
    for path in opencode_provider.discover_database_paths():
        try:
            with opencode_provider._connect_readonly(path) as connection:
                if not {"integration_id", "value"} <= opencode_provider._table_columns(connection, "credential"):
                    continue
                rows = connection.execute(
                    "SELECT integration_id, value FROM credential WHERE integration_id IN ('opencode', 'opencode-go')"
                ).fetchall()
        except (OSError, sqlite3.Error):
            continue
        for integration, raw in rows:
            entry = as_json(raw) if isinstance(raw, str) else None
            keys, oauth = found.get(integration, ([], []))
            key = _valid_key(entry)
            if key:
                keys.append(key)
                continue
            token = _oauth_token(entry)
            if token:
                oauth.append(token)

    def ordered(keys, oauth):
        return list(dict.fromkeys(keys + oauth))

    return ordered(*found["opencode-go"]), ordered(*found["opencode"])


def _credentials():
    """``(go_key, probe_tokens)``: an explicit Go credential, else the
    ambiguous V2 ``opencode`` tokens to probe. ``auth.json`` wins over the
    database; its ``opencode`` (Zen) entry is never probed."""
    auth = _read_auth()
    if isinstance(auth, dict):
        key = _valid_key(auth.get("opencode-go"))
        if key:
            return key, []
    go_tokens, probe_tokens = _database_credentials()
    if go_tokens:
        return go_tokens[0], []
    return "", probe_tokens


def _fetch_go_usage(key):
    result = fetch_json(
        GO_USAGE_URL,
        # opencode.ai sits behind Cloudflare, which answers the default
        # ``Python-urllib/x.y`` User-Agent with error 1010 ("access denied").
        headers={"Authorization": f"Bearer {key}", "User-Agent": "kde-ai-usage/opencode"},
        timeout=_GO_TIMEOUT_SECONDS,
        fixture_path=os.environ.get("OPENCODE_GO_USAGE_RESPONSE_FILE"),
    )
    if result.status != 200:
        return None, http_error_text(result.status)
    body = as_json(result.body)
    if not isinstance(body, dict):
        return None, "parse error"
    return body, ""


def resolve_account():
    """``(mode, goUsage, goError)`` for the collector.

    Explicit Go: one request, failures stay Go mode with a stable error and
    never fall back to Zen or a fabricated zero. Probe: each V2 token is tried
    until one returns usage windows (-> Go); anything else is Zen with no
    error, because a Zen-only account is expected to fail there.
    """
    key, probe_tokens = _credentials()
    if key:
        usage, error = _fetch_go_usage(key)
        return "go", usage, error
    for token in probe_tokens:
        usage, error = _fetch_go_usage(token)
        if usage is not None and isinstance(usage.get("usage"), dict):
            return "go", usage, ""
        if error == http_error_text(0):
            break  # offline: the next token would only wait out another timeout
    return "zen", None, ""

