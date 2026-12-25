// How a quota is doing against the clock. A window that is 40% over with 40% of
// its quota used is on an even pace; the pace marker on a usage bar stands at
// the first number, so the bar's end beside it says who is ahead.

// Closer than this many points is on pace: neither number is that exact.
var EVEN_MARGIN = 3;
// Earlier in the window than this (percent) there is no pace to speak of.
var MIN_ELAPSED = 5;

// How much of the window has gone by, in percent, or -1 when it is not known:
// no reset time, no fixed length, or a reset further off than one window.
function elapsedPct(window, nowMs) {
    if (!window || window.showMeter === false || !(window.periodMs > 0) || !(window.resetAt > 0))
        return -1;
    var left = window.resetAt * 1000 - nowMs;
    if (left <= 0 || left > window.periodMs * 1.02)
        return -1;
    return Math.max(0, Math.min(100, 100 * (1 - left / window.periodMs)));
}

// {elapsed, points, state}: `points` ahead of (positive) or behind an even
// pace, `state` "ahead", "even" or "spare". null when there is nothing to say.
function compare(window, nowMs) {
    var elapsed = elapsedPct(window, nowMs);
    if (elapsed < MIN_ELAPSED)
        return null;
    var points = Math.round((Number(window.pct) || 0) - elapsed);
    return {
        elapsed: elapsed,
        points: points,
        state: Math.abs(points) < EVEN_MARGIN ? "even" : points > 0 ? "ahead" : "spare"
    };
}

// ── Used or left ─────────────────────────────────────────────────────────
// Every percentage tideSI holds is "used". With settings.showLeft the readouts
// show what is left instead; colours, alerts and history keep to what is used.

function shownPct(pct, showLeft) {
    var used = Number(pct) || 0;
    return showLeft === true ? Math.max(0, 100 - used) : used;
}

// Backend text that is nothing but a percentage ("23%") turned the same way;
// anything else (a balance, a token count, "∞") is null: there is nothing to turn.
function shownText(text, showLeft) {
    var match = /^(\d+(?:\.\d+)?)\s*%$/.exec(String(text === undefined || text === null ? "" : text).trim());
    if (!match)
        return null;
    return Math.round(shownPct(Number(match[1]), showLeft)) + "%";
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        elapsedPct: elapsedPct,
        compare: compare,
        shownPct: shownPct,
        shownText: shownText
    };
}
