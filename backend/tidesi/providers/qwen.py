"""Read Qwen Code's local session transcripts without running it or reading keys.

Checked against Qwen Code 0.34.0. Each model turn is one ``assistant`` record
carrying ``usageMetadata``. ``promptTokenCount`` includes the cached prompt
tokens on every wire API; whether ``candidatesTokenCount`` includes the
reasoning tokens depends on the API, so the recorded total decides.

Subagents write transcripts of their own, which the parent does not repeat.
``/branch`` copies the parent's records, usage included, into the new session
under the same uuid, so a turn is counted once across all sessions.
"""

import json
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path

TOKEN_FIELDS = ("input", "output", "cacheRead", "reasoning")


def projects_root():
    base = os.environ.get("QWEN_RUNTIME_DIR") or os.environ.get("QWEN_HOME") or "~/.qwen"
    return Path(os.path.expanduser(base)) / "projects"


def _count(value):
    # JSON floats, booleans and negative counts are not recorded token counts.
    return value if type(value) is int and 0 <= value < 2**63 else 0


def _text(value):
    return value if isinstance(value, str) else ""


def _timestamp(value):
    try:
        return datetime.fromisoformat(_text(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):
        return 0


def _tokens(usage):
    """One turn as additive buckets, or None when nothing was recorded."""
    prompt = _count(usage.get("promptTokenCount"))
    output = _count(usage.get("candidatesTokenCount"))
    thoughts = _count(usage.get("thoughtsTokenCount"))
    cached = min(_count(usage.get("cachedContentTokenCount")), prompt)
    generated = _count(usage.get("totalTokenCount")) - prompt
    if not output <= generated <= output + thoughts:
        # No usable total. OpenAI-compatible APIs, Qwen's own included, count
        # reasoning as output; only a larger reasoning count rules that out.
        generated = output if thoughts <= output else output + thoughts
    reasoning = min(thoughts, generated)
    if not prompt and not generated:
        return None
    return {"input": prompt - cached, "output": generated - reasoning, "cacheRead": cached, "reasoning": reasoning}


def _prompt_text(record):
    message = record.get("message")
    parts = message.get("parts") if isinstance(message, dict) else None
    texts = [_text(part.get("text")) for part in parts if isinstance(part, dict)] if isinstance(parts, list) else []
    return " ".join(text for text in texts if text)


@lru_cache(maxsize=2048)
def _read_transcript(path, mtime_ns, size, ctime_ns):
    # Cache only metadata and a title preview, never the conversation.
    turns = []
    created = last_activity = 0
    prompt = title = directory = ""
    forked = False
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict):
                    continue
                at = _timestamp(record.get("timestamp"))
                created = min(created, at) if created and at else created or at
                last_activity = max(last_activity, at)
                directory = directory or _text(record.get("cwd"))
                forked = forked or isinstance(record.get("forkedFrom"), dict)
                kind = record.get("type")
                if kind == "user" and not prompt and not record.get("subtype"):
                    prompt = _prompt_text(record)[:200]
                elif kind == "system" and record.get("subtype") == "custom_title":
                    payload = record.get("systemPayload")
                    title = _text(payload.get("customTitle"))[:200] if isinstance(payload, dict) else title
                elif kind == "assistant" and isinstance(record.get("usageMetadata"), dict):
                    tokens = _tokens(record["usageMetadata"])
                    if tokens:
                        turns.append((_text(record.get("uuid")), _text(record.get("model")), at, tokens))
    except OSError:
        pass
    return {
        "turns": tuple(turns),
        "createdAt": created,
        "lastActivity": last_activity,
        "title": title or prompt,
        "directory": directory,
        "forked": forked,
    }


def _transcript(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return _read_transcript(str(path), stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns)


def _agent_model(path):
    # Subagent records carry no model; the sidecar beside them does.
    try:
        with open(path.with_name(path.name[: -len(".jsonl")] + ".meta.json"), encoding="utf-8") as stream:
            meta = json.load(stream)
    except (OSError, ValueError):
        return ""
    return _text(meta.get("model")) if isinstance(meta, dict) else ""


def read_sessions():
    found = []
    root = projects_root()
    for path in sorted([*root.glob("*/chats/*.jsonl"), *root.glob("*/chats/archive/*.jsonl")]):
        transcript = _transcript(path)
        if transcript is None or transcript["lastActivity"] <= 0:
            continue
        archived = path.parent.name == "archive"
        project = path.parents[2] if archived else path.parents[1]
        sources = [(transcript, "")]
        for agent in sorted((project / "subagents" / path.stem).glob("agent-*.jsonl")):
            child = _transcript(agent)
            if child is not None:
                sources.append((child, _agent_model(agent)))
        found.append((path.stem, archived, transcript, sources))

    seen = set()
    sessions = []
    # Originals first, so a copied turn stays with the session that ran it.
    for session_id, archived, transcript, sources in sorted(found, key=lambda row: (row[2]["forked"], row[2]["createdAt"])):
        fallback = next((model for _uuid, model, _at, _tokens in transcript["turns"] if model), "")
        usage = []
        for source, source_model in sources:
            for uuid, model, at, tokens in source["turns"]:
                if uuid and uuid in seen:
                    continue
                seen.add(uuid)
                usage.append(
                    {
                        "provider": "qwen",
                        "model": model or source_model or fallback or "unknown",
                        **tokens,
                        "timestamp": at,
                        "costStatus": "unavailable",
                    }
                )
        sessions.append(
            {
                "id": session_id,
                "title": transcript["title"],
                "directory": transcript["directory"],
                "archived": archived,
                "createdAt": transcript["createdAt"],
                "lastActivity": max(source["lastActivity"] for source, _model in sources),
                "usage": usage,
            }
        )
    return sorted(sessions, key=lambda row: row["lastActivity"], reverse=True)


def workspace(directory):
    return directory.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def usage_snapshot():
    # Match the shared activity stats input, exposing only workspace basenames.
    return {"sessions": [{**row, "directory": workspace(row["directory"]), "title": ""} for row in read_sessions()]}
