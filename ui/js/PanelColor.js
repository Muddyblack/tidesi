// The compact panel readout's usage-level colour rule.
//
// The panel is the always-visible surface, so its thresholds are a contract:
// amber at 70%, red at 90%, on both ends inclusive, unless the user set limits
// of their own (Settings → Alerts), which the caller passes. Kept here rather than
// inline in PanelSlot.qml so the boundary values can be tested exactly and a
// later "optimization" cannot quietly shift them.

var DANGER = "#ff4d4d";
var WARNING = "#ffa64d";

function level(pct, warnPct, criticalPct) {
    var value = Number(pct);
    if (!isFinite(value) || value < 0)
        return "normal";
    if (value >= (criticalPct || 90))
        return "danger";
    if (value >= (warnPct || 70))
        return "warning";
    return "normal";
}

function colorFor(pct, normalColor, warnPct, criticalPct) {
    var name = level(pct, warnPct, criticalPct);
    if (name === "danger")
        return DANGER;
    if (name === "warning")
        return WARNING;
    return normalColor;
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        DANGER: DANGER,
        WARNING: WARNING,
        level: level,
        colorFor: colorFor
    };
}
