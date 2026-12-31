"""Qwen Code local activity, shared by every frontend."""

from ..stats import opencode_stats
from .local_activity import normalize_local_activity


def normalize_qwen(raw):
    stats = opencode_stats(raw["inputs"].get("usage"), raw["now"], billed_providers=None)
    return normalize_local_activity(
        raw["now"], stats, provider_id="qwen", label="Qwen Code", accent="#8a85ff", mode="local", source="local Qwen Code transcripts"
    )
