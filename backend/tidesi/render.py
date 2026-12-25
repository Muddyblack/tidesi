"""Terminal rendering of the provider contract.

Presentation only, the same rule the two QML frontends follow: every function
here takes a finished envelope and returns text. No network, no config, no
provider knowledge, no quota arithmetic — see docs/provider-contract.md for the
schema being rendered.

ANSI sequences are applied last, after column widths have been measured on the
plain text, so colour can never shift the layout.
"""

import json
import re
import time

from .contract import num, pct_clamp

# The panel indicators in both frontends switch colour at these percentages
# (package/contents/ui/PanelSlot.qml, ui/PanelSlot.qml,
# package/contents/ui/main.qml). Kept identical here so a quota that reads red
# in the panel does not read yellow in the terminal. Below the warning
# threshold the frontends use the plain text colour, and so does this. They are
# the defaults: limits() reads the user's own.
WARN_PCT = 70
DANGER_PCT = 90

METER_WIDTH = 10

# The line formats of --format, beside the plain one of --compact.
FORMATS = ("waybar", "tmux")

_ANSI = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "yellow": "\033[33m",
}
_RESET = "\033[0m"

HEADERS = ("PROVIDER", "PLAN", "WINDOW", "USAGE", "NOTE", "RESET")

# Columns dropped entirely when no row fills them, rather than printing a
# header over a column of blanks. USAGE is kept even if a provider reports
# nothing, because its error text goes there.
OPTIONAL_COLUMNS = (1, 4, 5)


class Style:
    """Applies ANSI names, or returns the text untouched when colour is off."""

    def __init__(self, enabled):
        self.enabled = enabled

    def __call__(self, text, *names):
        names = [n for n in names if n]
        if not self.enabled or not names or text == "":
            return text
        return "".join(_ANSI[n] for n in names) + text + _RESET


def _cell(*fragments):
    """A cell as (text, *styles) fragments — width is measured on text alone."""
    return list(fragments)


def _width(cell):
    return sum(len(f[0]) for f in cell)


def _paint(cell, style, width):
    body = "".join(style(f[0], *f[1:]) for f in cell)
    return body + " " * max(0, width - _width(cell))


def limits(settings):
    """(amber, red) percentages: the user's own from Settings → Alerts, the same
    rule as ui/js/Alerts.js, so the terminal colours what the panel colours."""
    alerts = settings.get("alerts")
    alerts = alerts if isinstance(alerts, dict) else {}

    def whole(value, fallback, low, high):
        number = num(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else fallback
        return max(low, min(high, int(number + 0.5)))

    warn = whole(alerts.get("warn"), WARN_PCT, 1, 99)
    return warn, whole(alerts.get("critical"), DANGER_PCT, warn + 1, 100)


def _level(pct, marks=(WARN_PCT, DANGER_PCT)):
    """Colour name for a percentage, or "" below the warning threshold."""
    if pct >= marks[1]:
        return "red"
    if pct >= marks[0]:
        return "yellow"
    return ""


def _pct_text(pct):
    return f"{pct:g}%"


def _meter(pct, unicode_ok, level):
    full, empty = ("█", "░") if unicode_ok else ("#", "-")
    filled = int(round(pct / 100.0 * METER_WIDTH))
    filled = max(0, min(METER_WIDTH, filled))
    # A quota that has been touched at all should not render as an empty bar.
    if filled == 0 and pct > 0:
        filled = 1
    frags = [("[", "dim")]
    if filled:
        frags.append((full * filled, level))
    if filled < METER_WIDTH:
        frags.append((empty * (METER_WIDTH - filled), "dim"))
    frags.append(("]", "dim"))
    return frags


def _provider_rows(p, unicode_ok, marks):
    label = p.get("label") or p.get("id") or "?"
    summary = p.get("summary") or {}
    windows = p.get("quotaWindows") or []

    if p.get("ok") is not True or not windows:
        # A provider that cannot report still gets a row. A missing key or an
        # offline endpoint is precisely what someone runs this to find out, and
        # dropping the row would make the provider look absent instead of broken.
        reason = (p.get("error") or "").strip() or (summary.get("detail") or "").strip() or "no data"
        return [[_cell((label, "bold")), _cell(("—", "dim")), _cell(("—", "dim")), _cell((reason, "red")), _cell(), _cell()]]

    plan = _cell(((summary.get("detail") or "").strip(),))
    if p.get("stale") is True:
        plan.append((" (stale)", "dim"))

    rows = []
    for w in windows:
        detail = (w.get("detail") or "").strip()
        note = detail
        if w.get("available") is False:
            usage = _cell(("—", "dim"))
        elif w.get("showMeter"):
            pct = pct_clamp(num(w.get("pct")))
            level = _level(pct, marks)
            usage = _meter(pct, unicode_ok, level)
            usage.append((" " + _pct_text(pct).rjust(4), level))
        else:
            # Providers reporting money rather than a percentage (a balance, a
            # spend) put the value itself in `detail` and clear showMeter, so it
            # becomes the usage value rather than a note beside it.
            usage = _cell((detail or "—",))
            note = ""

        # An explicit note wins over the derived one, which is what lets a
        # meterless row keep an aside after `detail` became the value.
        if w.get("note"):
            note = str(w["note"]).strip()

        rows.append(
            [
                _cell((label, "bold")),
                list(plan),
                _cell(((w.get("label") or w.get("key") or "").strip(),)),
                usage,
                _cell((note, "dim")),
                _cell(((w.get("resetText") or "").strip(), "dim")),
            ]
        )
    return rows


def render_table(env, style, unicode_ok=True, marks=(WARN_PCT, DANGER_PCT)):
    """The full table: one row per quota window, grouped by provider."""
    groups = [_provider_rows(p, unicode_ok, marks) for p in (env.get("providers") or [])]
    groups = [g for g in groups if g]
    if not groups:
        return "no providers selected — enable some in the settings file or pass --provider"

    keep = [i for i in range(len(HEADERS)) if i not in OPTIONAL_COLUMNS or any(_width(row[i]) for g in groups for row in g)]
    groups = [[[row[i] for i in keep] for row in g] for g in groups]

    header = [_cell((HEADERS[i], "bold")) for i in keep]
    columns = len(keep)
    widths = [max(_width(r[i]) for r in [header] + [row for g in groups for row in g]) for i in range(columns)]
    rule = ("─" if unicode_ok else "-") * (sum(widths) + 2 * (columns - 1))

    def line(row):
        # The last column is not padded, so no row carries trailing whitespace.
        return "  ".join(_paint(c, style, widths[i]) if i < columns - 1 else _paint(c, style, 0) for i, c in enumerate(row)).rstrip()

    out = [line(header), style(rule, "dim")]
    for i, g in enumerate(groups):
        if i:
            out.append(style(rule, "dim"))
        out.extend(line(row) for row in g)
    return "\n".join(out)


def _headline(p, left):
    """A provider's headline value as (text, percent used or None).

    `left` turns a percentage into what remains of it; a balance or a "∞" has
    nothing to turn. The number beside it stays what is used, which is what
    colours and classes go by."""
    summary = p.get("summary") or {}
    if p.get("ok") is not True:
        return "—", None
    text = (summary.get("text") or "").strip() or "—"
    plain = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", text)
    if plain and left:
        text = f"{max(0.0, 100 - float(plain.group(1))):.0f}%"
    return text, pct_clamp(num(summary.get("pct")))


def _label(p):
    return str(p.get("label") or p.get("id") or "?")


def render_compact(env, style, marks=(WARN_PCT, DANGER_PCT), left=False):
    """One line, headline value per provider — for status bars and prompts."""
    parts = []
    for p in env.get("providers") or []:
        text, pct = _headline(p, left)
        parts.append(_label(p) + " " + (style(text, "dim") if pct is None else style(text, _level(pct, marks))))
    return "  ".join(parts)


def _tmux_text(text):
    # "#" starts a format in a status line; doubled it is the character.
    return text.replace("#", "##")


def render_tmux(env, marks=(WARN_PCT, DANGER_PCT), left=False):
    """The same line in tmux's own colour codes, for status-right: a program's
    ANSI colours are not read there."""
    parts = []
    for p in env.get("providers") or []:
        text, pct = _headline(p, left)
        colour = "dim" if pct is None else {"red": "fg=red", "yellow": "fg=yellow"}.get(_level(pct, marks), "")
        value = _tmux_text(text)
        reset = "nodim" if colour == "dim" else "fg=default"
        parts.append(_tmux_text(_label(p)) + " " + (f"#[{colour}]{value}#[{reset}]" if colour else value))
    return "  ".join(parts)


def _markup(text):
    # waybar reads text and tooltip as Pango markup.
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _window_lines(p, left):
    """A provider's quota windows, one plain line each, for a tooltip."""
    if p.get("ok") is not True:
        return ["  " + ((p.get("error") or "").strip() or "no data")]
    lines = []
    for w in p.get("quotaWindows") or []:
        if w.get("available") is False:
            continue
        name = (w.get("label") or w.get("key") or "").strip()
        if w.get("showMeter"):
            pct = pct_clamp(num(w.get("pct")))
            value = f"{100 - pct:g}% left" if left else f"{pct:g}%"
        else:
            value = (w.get("detail") or "—").strip()
        reset = num(w.get("resetAt"))
        when = f" · resets {time.strftime('%a %H:%M', time.localtime(reset))}" if reset > 0 else ""
        lines.append(f"  {name}: {value}{when}")
    return lines


def render_waybar(env, marks=(WARN_PCT, DANGER_PCT), left=False):
    """One line of JSON for a waybar custom module with `return-type: json`.

    `percentage` is the highest of the values shown, always as used, and `class`
    what it means: ok, warning, critical, or error when no provider answered."""
    parts, tooltip, used = [], [], []
    for p in env.get("providers") or []:
        text, pct = _headline(p, left)
        if pct is not None:
            used.append(pct)
        parts.append(f"{_label(p)} {text}")
        tooltip.append(_label(p) + (" (last known)" if p.get("stale") is True else ""))
        tooltip.extend(_window_lines(p, left))
    highest = max(used, default=0)
    state = {"red": "critical", "yellow": "warning"}.get(_level(highest, marks), "ok") if used else "error"
    return json.dumps(
        {
            "text": _markup("  ".join(parts)),
            "tooltip": _markup("\n".join(tooltip)),
            "class": state,
            "percentage": int(highest + 0.5),
        },
        ensure_ascii=False,
    )
