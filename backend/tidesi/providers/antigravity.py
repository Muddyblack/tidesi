"""Runs the antigravity-usage CLI if present, else scans the process table for
the Antigravity language server and probes its local API directly.

Ported from tools/sh/get-antigravity-usage. The bash version shelled out to
`ss`/`netstat` to find the language server's listening ports; on Linux this
reads /proc/[pid]/fd and /proc/net/tcp[6] directly instead, which is both more
portable (no external tool required) and avoids a process fork per probe.

Platforms without /proc (Windows, macOS) go through psutil instead. It is an
optional import: the Windows build bundles it, and without it the provider
says what is missing rather than claiming Antigravity is not running.
"""

import datetime
import json
import os
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request

from .. import config as _config
from .. import paths, sources
from ..http import as_json
from ..messages import tr

_HAS_PROC = os.path.isdir("/proc/self")


def _ttl():
    # Keep this below the widget's 300-second default poll so a cache entry
    # cannot make a later poll permanently display an old quota snapshot.
    try:
        return max(0, int(os.environ.get("ANTIGRAVITY_TTL_SECONDS", "90")))
    except ValueError:
        return 90


def _cache_path():
    return os.path.join(_config.cache_dir(), "antigravity.json")


def _read_cache(ttl):
    try:
        with open(_cache_path(), encoding="utf-8", errors="replace") as stream:
            cached = json.load(stream)
    except (OSError, ValueError):
        return None
    if not isinstance(cached, dict) or not isinstance(cached.get("usage"), dict):
        return None
    usage = cached["usage"]
    if usage.get("method") != "cli":
        return None
    try:
        # Use the same clock for cache reads and writes; datetime.now() can
        # have different precision on Windows and make fresh entries look future-dated.
        age = time.time() - float(cached.get("fetchedAt") or 0)
    except (TypeError, ValueError):
        return None
    if not 0 <= age < ttl:
        return None
    safe_usage = dict(usage)
    safe_usage["email"] = _account_email()
    return safe_usage


def _write_cache(usage):
    if "error" in usage:
        return
    safe_usage = dict(usage)
    # The live formatter also reports the account email. Keep the cache to the
    # CLI usage shape, but never persist identity data (or language-server data).
    safe_usage["email"] = None
    try:
        os.makedirs(_config.cache_dir(), exist_ok=True)
        with open(_cache_path(), "w", encoding="utf-8") as stream:
            json.dump(
                {"fetchedAt": time.time(), "usage": safe_usage},
                stream,
            )
    except (OSError, ValueError):
        pass


def _psutil():
    try:
        import psutil
    except ImportError:
        return None
    return psutil


def _proc_cmdlines():
    """(pid, argv) for every process whose command line is readable, read
    straight out of /proc."""
    try:
        pids = [e for e in os.listdir("/proc") if e.isdigit()]
    except OSError:
        return
    for pid in pids:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                raw = f.read()
        except OSError:
            continue
        parts = raw.split(b"\x00")
        if parts and parts[-1] == b"":
            parts = parts[:-1]
        yield pid, [a.decode("utf-8", "replace") for a in parts]


def _psutil_cmdlines():
    psutil = _psutil()
    if psutil is None:
        return
    # process_iter() with an attribute list reports a process it may not
    # inspect as None instead of raising AccessDenied.
    for proc in psutil.process_iter(["pid", "cmdline"]):
        args = proc.info.get("cmdline")
        if args:
            yield proc.info["pid"], list(args)


def _scan_processes():
    found = []
    for pid, args in _proc_cmdlines() if _HAS_PROC else _psutil_cmdlines():
        text = " ".join(args)
        argv0_name = os.path.basename(args[0]) if args else ""
        if not _HAS_PROC:
            # Case-insensitive file systems: the install folder is
            # "Antigravity", and the CLI is agy.exe.
            text = text.lower()
            argv0_name = os.path.splitext(argv0_name)[0].lower()
        # The standalone IDE (and, when active, the VS Code extension's
        # language server) mention "antigravity" in their cmdline and carry
        # a --csrf_token flag we can read straight out of /proc. The
        # Antigravity CLI's "agy --hub" process is also Antigravity, but
        # doesn't expose its CSRF token via cmdline or (thanks to Yama
        # ptrace_scope) environ, so it can never be queried here - it's
        # still matched so we can report it as "found but unreachable"
        # instead of falsely claiming Antigravity isn't running at all.
        if "antigravity" not in text and argv0_name != "agy":
            continue

        csrf_token, ext_port = "", ""
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--csrf_token" and i + 1 < len(args):
                i += 1
                csrf_token = args[i]
            elif a.startswith("--csrf_token="):
                csrf_token = a.split("=", 1)[1]
            elif a in ("--extension_server_port", "--hub-port") and i + 1 < len(args):
                i += 1
                ext_port = args[i]
            elif a.startswith("--extension_server_port=") or a.startswith("--hub-port="):
                ext_port = a.split("=", 1)[1]
            i += 1

        found.append((pid, csrf_token, ext_port))
    return found


def _pid_listening_ports(pid):
    return _proc_listening_ports(pid) if _HAS_PROC else _psutil_listening_ports(pid)


def _psutil_listening_ports(pid):
    psutil = _psutil()
    if psutil is None:
        return []
    try:
        proc = psutil.Process(int(pid))
        # net_connections() is the psutil 6 name; connections() the older one.
        lister = getattr(proc, "net_connections", None) or proc.connections
        conns = lister(kind="tcp")
    except (psutil.Error, ValueError):
        return []
    return sorted({c.laddr.port for c in conns if c.status == psutil.CONN_LISTEN and c.laddr})


def _proc_listening_ports(pid):
    inodes = set()
    fd_dir = f"/proc/{pid}/fd"
    try:
        for entry in os.listdir(fd_dir):
            try:
                target = os.readlink(os.path.join(fd_dir, entry))
            except OSError:
                continue
            if target.startswith("socket:["):
                inodes.add(target[8:-1])
    except OSError:
        return []

    ports = set()
    for proc_net in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(proc_net, encoding="utf-8") as f:
                lines = f.readlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10 or fields[3] != "0A" or fields[9] not in inodes:
                continue
            try:
                port = int(fields[1].split(":")[1], 16)
            except (IndexError, ValueError):
                continue
            ports.add(port)
    return sorted(ports)


def _probe(url, token, body, timeout, ctx):
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1", "X-Codeium-Csrf-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body_text = e.read().decode("utf-8", "replace")
        except Exception:
            body_text = ""
        return e.code, body_text
    except Exception:
        return None, None


def _probe_port(port, token):
    body = json.dumps({"wrapper_data": {}}).encode()
    for scheme in ("https", "http"):
        url = f"{scheme}://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/GetUnleashData"
        ctx = ssl._create_unverified_context() if scheme == "https" else None
        status, _ = _probe(url, token, body, 1, ctx)
        if status in (200, 401):
            return scheme
    return None


def _fetch_user_status(scheme, port, token):
    body = json.dumps({"metadata": {"ideName": "antigravity", "extensionName": "antigravity", "locale": "en"}}).encode()
    url = f"{scheme}://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/GetUserStatus"
    ctx = ssl._create_unverified_context() if scheme == "https" else None
    status, text = _probe(url, token, body, 2, ctx)
    if not text or "error" in text:
        return None
    return as_json(text)


def _format_user_status(data):
    us = data.get("userStatus") or {}
    ps = us.get("planStatus") or {}
    plan_info = ps.get("planInfo") or {}
    configs = (us.get("cascadeModelConfigData") or {}).get("clientModelConfigs") or []

    prompt_credits = None
    avail = ps.get("availablePromptCredits")
    monthly = plan_info.get("monthlyPromptCredits")
    if avail is not None and monthly is not None and monthly > 0:
        prompt_credits = {
            "available": avail,
            "monthly": monthly,
            "usedPercentage": (monthly - avail) / monthly,
            "remainingPercentage": avail / monthly,
        }

    models = []
    for c in configs:
        model_or_alias = c.get("modelOrAlias") or {}
        model_id = model_or_alias.get("model") or "unknown"
        label = c.get("label") or model_or_alias.get("model")
        quota = c.get("quotaInfo") or {}
        remaining = quota.get("remainingFraction")
        models.append(
            {
                "label": label,
                "modelId": model_id,
                "remainingPercentage": remaining,
                "isExhausted": remaining == 0,
                "resetTime": quota.get("resetTime"),
                "isAutocompleteOnly": ("gemini-2.5" in (model_or_alias.get("model") or "")) or ("Gemini 2.5" in (c.get("label") or "")),
            }
        )

    user_tier = us.get("userTier") or {}
    plan_type = user_tier.get("name") if user_tier.get("name") else None

    return {
        # Local time with a literal "Z", matching what the jq version emitted
        # via strflocaltime. Nothing in normalize/ reads this field; it exists
        # to mirror the antigravity-usage CLI's output shape.
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "method": "local",
        "email": us.get("email"),
        "planType": plan_type,
        "promptCredits": prompt_credits,
        "models": models,
    }


def _account_email():
    path = os.path.expanduser("~/.gemini/google_accounts.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data.get("active") if isinstance(data, dict) else None


def _run_agy_usage(agy_path):
    try:
        proc = subprocess.run(
            [agy_path, "--output-format", "json", "--print=/usage"],
            capture_output=True,
            text=True,
            # Named, or Windows decodes the CLI's UTF-8 as its ANSI code page.
            encoding="utf-8",
            errors="replace",
            timeout=20,
            **paths.no_window(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    parsed = as_json(proc.stdout)
    if not isinstance(parsed, dict) or parsed.get("status") != "SUCCESS":
        return None
    command = parsed.get("command") or {}
    return command.get("data") if command.get("name") == "usage" else None


_AGY_WINDOW_ORDER = {"5h": 0, "weekly": 1}


def _format_agy_usage(data):
    models = []
    for group in data.get("groups") or []:
        group_name = group.get("name") or "Unknown"
        buckets = [b for b in (group.get("buckets") or []) if isinstance(b, dict)]
        buckets.sort(key=lambda b: _AGY_WINDOW_ORDER.get(b.get("window"), 99))
        for bucket in buckets:
            window = bucket.get("window") or ""
            remaining = bucket.get("remaining_fraction")
            remaining = remaining if isinstance(remaining, (int, float)) and not isinstance(remaining, bool) else None
            models.append(
                {
                    "label": group_name,
                    "modelId": bucket.get("id") or (f"{group_name}-{window}" if window else group_name),
                    "window": window,
                    "remainingPercentage": remaining,
                    "isExhausted": remaining == 0,
                    "resetTime": bucket.get("reset_time"),
                    "isAutocompleteOnly": False,
                }
            )
    return {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "method": "cli",
        "email": _account_email(),
        "planType": None,
        "promptCredits": None,
        "models": models,
    }


def _from_aiu():
    """The antigravity-usage CLI. None when it is absent or failed, so the next
    source gets its turn; {} when it answered with something that is not usage."""
    cli = shutil.which("aiu") or shutil.which("antigravity-usage")
    if not cli:
        return None
    try:
        proc = subprocess.run([cli, "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, **paths.no_window())
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    parsed = as_json(proc.stdout)
    return parsed if isinstance(parsed, dict) else {}


def _from_server():
    """The IDE's (or the VS Code extension's) language server, which answers with
    real per-model quota - richer than agy's /usage, which reports family-level
    5-hour and weekly buckets. Returns (usage or None, whether any Antigravity
    process was found at all)."""
    found_any_process = False
    for pid, csrf_token, ext_port in _scan_processes():
        found_any_process = True
        if not csrf_token:
            # No token available to us (e.g. the CLI's "agy --hub" process,
            # which doesn't put it on the cmdline) - any request would just
            # 401. Still counts as "found" for the error message.
            continue
        ports = _pid_listening_ports(pid)
        if not ports and ext_port:
            try:
                ports = [int(ext_port)]
            except ValueError:
                ports = []
        for port in ports:
            scheme = _probe_port(port, csrf_token)
            if scheme is None:
                continue
            data = _fetch_user_status(scheme, port, csrf_token)
            if data is not None:
                return _format_user_status(data), True
    return None, found_any_process


def _from_agy(found_any_process):
    """agy's own /usage command. It needs neither a running IDE nor the language
    server's CSRF token, just the CLI itself, but only reports coarse per-family
    quota — so a recent answer is reused while an IDE process is around."""
    ttl = _ttl()
    if found_any_process and ttl > 0:
        cached = _read_cache(ttl)
        if cached is not None:
            return cached
    agy = shutil.which("agy")
    if agy:
        agy_data = _run_agy_usage(agy)
        if agy_data is not None:
            usage = _format_agy_usage(agy_data)
            if ttl > 0:
                _write_cache(usage)
            return usage
    return None


SOURCES = (
    sources.Source("aiu", "cli", tr("antigravity-usage"), tr("The antigravity-usage CLI"), sources.has_program("aiu", "antigravity-usage")),
    sources.Source(
        "server",
        "server",
        tr("IDE language server"),
        tr("The local server a running Antigravity IDE or extension exposes"),
        sources.has_program("antigravity"),
    ),
    sources.Source("agy", "cli", tr("agy session"), tr("The agy CLI's own /usage report"), sources.has_program("agy")),
)


_REMOTE_TAIL = 128 * 1024
_REMOTE_EVENTS = re.compile(r"RemoteControlEnabled value: (true|false)|Connection status: (Connected)|(Connection loop exited|Connection ended)")


def _remote_log_paths():
    return [os.path.join(base, "Antigravity", "logs", "language_server.log") for base in paths.electron_app_data_dirs()]


def remote_control(log_paths=None):
    """Whether Antigravity 2's Remote Control is on and linked, from the tail of
    its language-server log; None when the log is not there.

    The log is read from the last 128 KiB only, so a refresh costs one small
    read. Account-wide device names are fetched separately by antigravity_remote.
    """
    for path in log_paths or _remote_log_paths():
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                f.seek(max(0, size - _REMOTE_TAIL))
                text = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        enabled, connected, seen = False, False, False
        for match in _REMOTE_EVENTS.finditer(text):
            seen = True
            if match.group(1):
                enabled = match.group(1) == "true"
                connected = connected and enabled
            elif match.group(2):
                connected = True
            else:
                connected = False
        return {"enabled": enabled, "connected": enabled and connected} if seen else None
    return None


def get_antigravity_usage():
    # The device list is a separate network round trip; overlap it with the
    # usage lookup instead of adding to it.
    from .antigravity_remote import fetch_instances

    box = []
    worker = threading.Thread(target=lambda: box.append(fetch_instances()), daemon=True)
    worker.start()
    usage = _get_antigravity_usage()
    if isinstance(usage, dict) and usage and "error" not in usage:
        remote = remote_control()
        worker.join(timeout=25)
        account, instances = box[0] if box else ("", None)
        expected = str(usage.get("email") or "").strip().casefold()
        if expected and account and expected != account:
            instances = None
        if instances is not None:
            remote = {**(remote or {}), "instances": instances}
        if remote is not None:
            usage = {**usage, "remote": remote}
    return usage


def _get_antigravity_usage():
    order = sources.candidates("antigravity", ("aiu", "server", "agy"))
    found_any_process = False
    for source in order:
        if source == "aiu":
            usage = _from_aiu()
        elif source == "server":
            usage, found_any_process = _from_server()
        else:
            usage = _from_agy(found_any_process)
        if usage is None:
            continue
        # {} is the CLI's "answered, but not with usage": keep it empty so the
        # normalizer reads it as no data rather than as a source with a name.
        return {**usage, "source": source} if usage else usage

    if len(order) == 1:
        # An explicit choice does not fall back, so say which one stayed silent.
        silent = {
            "aiu": tr("The antigravity-usage CLI did not answer"),
            "server": tr("Antigravity language server not reachable - open the IDE"),
            "agy": tr("agy did not answer - run agy once"),
        }
        if order[0] != "server" or not found_any_process:
            return {"error": silent[order[0]]}
    if found_any_process:
        return {"error": tr("Antigravity language server found but could not connect to API")}
    if not _HAS_PROC and _psutil() is None:
        return {"error": tr("Finding Antigravity on this platform needs the psutil package (pip install psutil)")}
    return {"error": tr("Antigravity is not running. Please open your IDE.")}
