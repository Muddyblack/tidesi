// Quota alerts: when to say something, and only that. AppState words the
// notification and the host delivers it.
//
// Every alert fires once per quota window. What has been said is kept in
// AppState.memory.alertsSent, so a restart does not say it again, as one entry per
// window that has something to remember:
//
//     { "claude/session": {level: 0|1|2, full: bool, forecast: bool, resetAt: s} }

// The amber and red limits of every tideSI readout (js/PanelColor.js), which
// the alerts share: a quota that notifies is one that already looks the part.
var DEFAULT_WARN = 70;
var DEFAULT_CRITICAL = 90;
// A reading this far back under a limit may cross it again and count as new; a
// rolling window that sheds a point or two and regains it does not.
var REARM_MARGIN = 5;
// A forecast this early in a window is one burst, not a pace.
var FORECAST_MIN_PCT = 25;
// Full, as far as a rounded percentage can tell; and free again below this.
var FULL_PCT = 99.5;
var FREE_PCT = 90;
// What was said about a window that reset this long ago is forgotten.
var FORGET_MS = 60 * 86400000;

function whole(value, fallback, low, high) {
    var n = Number(value);
    if (value === undefined || value === null || value === "" || !isFinite(n))
        n = fallback;
    return Math.max(low, Math.min(high, Math.round(n)));
}

// {warn, critical} from the settings, critical always above warn.
function limits(settings) {
    var a = (settings || {}).alerts || {};
    var warn = whole(a.warn, DEFAULT_WARN, 1, 99);
    return {
        warn: warn,
        critical: whole(a.critical, DEFAULT_CRITICAL, warn + 1, 100)
    };
}

// Off until switched on; the kinds of alert are then on until switched off.
function options(settings) {
    var a = (settings || {}).alerts || {};
    var both = limits(settings);
    return {
        enabled: a.enabled === true,
        warn: both.warn,
        critical: both.critical,
        forecast: a.forecast !== false,
        reset: a.reset !== false,
        quiet: a.quiet === true,
        quietFrom: whole(a.quietFrom, 22, 0, 23),
        quietTo: whole(a.quietTo, 8, 0, 23)
    };
}

// Whether `date` (local time) is inside the quiet hours, which usually run
// across midnight. From and to being the same hour means none at all.
function isQuiet(opts, date) {
    if (!opts.quiet || opts.quietFrom === opts.quietTo)
        return false;
    var hour = date.getHours();
    return opts.quietFrom < opts.quietTo ? hour >= opts.quietFrom && hour < opts.quietTo : hour >= opts.quietFrom || hour < opts.quietTo;
}

function levelOf(pct, warn, critical) {
    return pct >= critical ? 2 : pct >= warn ? 1 : 0;
}

// Whether the window an entry speaks of has ended. A reading that still names
// the old reset is an old reading, not a new window.
function hasReset(entry, reading, nowMs) {
    if (!(entry.resetAt > 0) || nowMs < entry.resetAt * 1000)
        return false;
    return !(reading.resetAt > 0) || reading.resetAt > entry.resetAt + 60;
}

// What there is to say about `readings` that `sent` does not hold yet.
//
// A reading is {key, pct, resetAt (s, 0 unknown), hoursToFull (null when it will
// not fill before the reset)}, with its own `warn` / `critical` where the shared
// limits do not apply and `silentReset` where getting free again is no news.
// Returns {sent, events: [{type, reading}]}, `type` being
// "warning", "critical", "forecast" or "free". During quiet hours nothing is
// said and nothing is marked as said, so what still holds is said afterwards.
function evaluate(sent, readings, opts, nowMs) {
    var before = sent || {};
    if (!opts.enabled || isQuiet(opts, new Date(nowMs)))
        return {
            sent: before,
            events: []
        };

    var after = {};
    for (var old in before) {
        var kept = before[old];
        if (kept && !(kept.resetAt > 0 && nowMs - kept.resetAt * 1000 > FORGET_MS))
            after[old] = kept;
    }

    var events = [];
    for (var i = 0; i < (readings || []).length; i++) {
        var reading = readings[i];
        var pct = Number(reading.pct);
        if (!reading.key || !isFinite(pct))
            continue;
        var warn = reading.warn || opts.warn;
        var critical = reading.critical || opts.critical;
        var entry = after[reading.key] || {
            level: 0,
            full: false,
            forecast: false,
            resetAt: 0
        };
        var fresh = hasReset(entry, reading, nowMs);
        var wasFull = entry.full === true;
        var said = fresh ? 0 : Math.min(entry.level || 0, levelOf(pct + REARM_MARGIN, warn, critical));
        var forecast = !fresh && entry.forecast === true;
        var level = levelOf(pct, warn, critical);

        if (wasFull && pct < FREE_PCT && opts.reset && reading.silentReset !== true)
            events.push({
                type: "free",
                reading: reading
            });
        if (level > said) {
            events.push({
                type: level === 2 ? "critical" : "warning",
                reading: reading
            });
            // Its text already says when it will be full.
            forecast = true;
        } else if (opts.forecast && !forecast && level < 2 && pct >= FORECAST_MIN_PCT && reading.resetAt > 0 && typeof reading.hoursToFull === "number") {
            events.push({
                type: "forecast",
                reading: reading
            });
            forecast = true;
        }

        var next = {
            level: Math.max(level, said),
            full: pct >= FULL_PCT || (wasFull && pct >= FREE_PCT),
            forecast: forecast,
            resetAt: !fresh && entry.resetAt > 0 ? entry.resetAt : (reading.resetAt || 0)
        };
        if (next.level > 0 || next.full || next.forecast)
            after[reading.key] = next;
        else
            delete after[reading.key];
    }
    return {
        sent: after,
        events: events
    };
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        limits: limits,
        options: options,
        isQuiet: isQuiet,
        evaluate: evaluate
    };
}
