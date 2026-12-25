const test = require("node:test");
const assert = require("node:assert/strict");
const Alerts = require("../ui/js/Alerts.js");
const Pace = require("../ui/js/Pace.js");
const Usage = require("../ui/js/Usage.js");
const UsageHistory = require("../ui/js/UsageHistory.js");
const PanelColor = require("../ui/js/PanelColor.js");

const HOUR = 3600000;
const DAY = 24 * HOUR;
const NOON = new Date(2026, 2, 18, 12).getTime(); // a Wednesday, local time
const RESET = NOON / 1000 + 7200;
const ON = { alerts: { enabled: true } };

function reading(pct, extra) {
    return { key: "claude/session", pct, resetAt: RESET, hoursToFull: null, ...extra };
}

// Feeds the readings one after the other and lists what was said for each.
function run(settings, readings, now = NOON, sent = {}) {
    const said = [];
    for (const r of readings) {
        const out = Alerts.evaluate(sent, [r], Alerts.options(settings), r.now || now);
        sent = out.sent;
        said.push(out.events.map(e => e.type).join("+"));
    }
    return { said, sent };
}

// ── Alerts ──────────────────────────────────────────────────────────────

test("alerts are off until switched on", () => {
    for (const settings of [undefined, {}, { alerts: {} }, { alerts: { enabled: "yes" } }]) {
        assert.equal(Alerts.options(settings).enabled, false);
        assert.deepEqual(run(settings, [reading(99)]).said, [""]);
    }
});

test("each level is said once per window", () => {
    const { said } = run(ON, [reading(60), reading(71), reading(75), reading(91), reading(95), reading(100)]);
    assert.deepEqual(said, ["", "warning", "", "critical", "", ""]);
});

test("a jump past both marks is one alert, the serious one", () => {
    assert.deepEqual(run(ON, [reading(97)]).said, ["critical"]);
});

test("what was said survives a restart", () => {
    const first = run(ON, [reading(72)]);
    const sent = JSON.parse(JSON.stringify(first.sent));
    assert.deepEqual(run(ON, [reading(73)], NOON, sent).said, [""]);
});

test("wobbling round a mark does not repeat it, a real drop re-arms it", () => {
    assert.deepEqual(run(ON, [reading(71), reading(68), reading(71)]).said, ["warning", "", ""]);
    assert.deepEqual(run(ON, [reading(71), reading(60), reading(71)]).said, ["warning", "", "warning"]);
});

test("a new window starts over, a late reading of the old one does not", () => {
    const later = RESET * 1000 + 60000;
    assert.deepEqual(run(ON, [reading(75), reading(75, { now: later })]).said, ["warning", ""]);
    assert.deepEqual(run(ON, [reading(75), reading(75, { now: later, resetAt: RESET + 18000 })]).said, ["warning", "warning"]);
});

test("a full limit that reset is announced, unless that is no news", () => {
    const after = { now: RESET * 1000 + 60000, resetAt: RESET + 18000 };
    assert.deepEqual(run(ON, [reading(100), reading(2, after)]).said, ["critical", "free"]);
    assert.deepEqual(run(ON, [reading(95), reading(2, after)]).said, ["critical", ""]);
    assert.deepEqual(run({ alerts: { enabled: true, reset: false } }, [reading(100), reading(2, after)]).said, ["critical", ""]);
    assert.deepEqual(run(ON, [reading(100), reading(2, { ...after, silentReset: true })]).said, ["critical", ""]);
});

test("a forecast is said once, not too early, and can be switched off", () => {
    const soon = { hoursToFull: 1.2 };
    assert.deepEqual(run(ON, [reading(20, soon), reading(50, soon), reading(55, soon)]).said, ["", "forecast", ""]);
    assert.deepEqual(run({ alerts: { enabled: true, forecast: false } }, [reading(50, soon)]).said, [""]);
    // The warning's own text already says when it will be full.
    assert.deepEqual(run(ON, [reading(72, soon), reading(74, soon)]).said, ["warning", ""]);
});

test("quiet hours hold an alert back rather than drop it", () => {
    const quiet = { alerts: { enabled: true, quiet: true, quietFrom: 22, quietTo: 8 } };
    const night = new Date(2026, 2, 18, 23).getTime();
    const morning = new Date(2026, 2, 19, 8).getTime();
    const reset = morning / 1000 + 7200;
    assert.deepEqual(run(quiet, [reading(80, { now: night, resetAt: reset }), reading(80, { now: morning, resetAt: reset })]).said, ["", "warning"]);
    const at = h => new Date(2026, 2, 18, h);
    assert.equal(Alerts.isQuiet({ quiet: true, quietFrom: 1, quietTo: 6 }, at(6)), false);
    assert.equal(Alerts.isQuiet({ quiet: true, quietFrom: 1, quietTo: 6 }, at(1)), true);
    assert.equal(Alerts.isQuiet({ quiet: true, quietFrom: 7, quietTo: 7 }, at(7)), false);
});

test("limits keep red above amber whatever the settings say", () => {
    assert.deepEqual(Alerts.limits({}), { warn: 70, critical: 90 });
    assert.deepEqual(Alerts.limits({ alerts: { warn: 80, critical: 60 } }), { warn: 80, critical: 81 });
    assert.deepEqual(Alerts.limits({ alerts: { warn: "x", critical: 400 } }), { warn: 70, critical: 100 });
    assert.equal(PanelColor.level(75, 80, 95), PanelColor.level(10));
    assert.equal(PanelColor.level(85, 80, 95), PanelColor.level(75));
});

test("what is remembered about a long gone window is dropped", () => {
    const sent = { "old/session": { level: 2, full: false, forecast: false, resetAt: NOON / 1000 - 90 * 86400 } };
    assert.deepEqual(run(ON, [reading(10)], NOON, sent).sent, {});
});

// ── Pace, used or left ──────────────────────────────────────────────────

test("the pace marker stands at the share of the window gone by", () => {
    const window = (pct, extra) => ({ pct, periodMs: 5 * HOUR, resetAt: (NOON + 3 * HOUR) / 1000, ...extra });
    assert.equal(Math.round(Pace.elapsedPct(window(10), NOON)), 40);
    assert.equal(Pace.compare(window(60), NOON).state, "ahead");
    assert.equal(Pace.compare(window(60), NOON).points, 20);
    assert.equal(Pace.compare(window(41), NOON).state, "even");
    assert.equal(Pace.compare(window(10), NOON).state, "spare");
});

test("there is no pace without a window length, a reset, or a start", () => {
    const base = { pct: 50, periodMs: 5 * HOUR, resetAt: (NOON + 3 * HOUR) / 1000 };
    for (const change of [{ periodMs: 0 }, { resetAt: 0 }, { showMeter: false }, { resetAt: NOON / 1000 - 5 }, { resetAt: (NOON + 9 * HOUR) / 1000 }])
        assert.equal(Pace.elapsedPct({ ...base, ...change }, NOON), -1);
    assert.equal(Pace.compare({ ...base, resetAt: (NOON + 4.9 * HOUR) / 1000 }, NOON), null);
});

test("left is what remains, and only of a percentage", () => {
    assert.equal(Pace.shownPct(23, false), 23);
    assert.equal(Pace.shownPct(23, undefined), 23);
    assert.equal(Pace.shownPct(23, true), 77);
    assert.equal(Pace.shownPct(120, true), 0);
    assert.equal(Pace.shownText("62.5%", true), "38%");
    for (const text of ["$4.20", "∞", "150k", "", null])
        assert.equal(Pace.shownText(text, true), null);
});

// ── Projects, budget, recap ─────────────────────────────────────────────

const day = (date, source, values) => ({ date, source, usd: 0, planUSD: 0, tokens: 0, sessions: 1, ...values });
const spend = projects => ({ byProject: { projects } });

test("projects are totalled over the chosen days, dearest first, unknown last", () => {
    const local = spend([
        { name: "", costStatus: "exact", daily: [day("2026-03-18", "codex", { planUSD: 99 })] },
        { name: "small", costStatus: "partial", daily: [day("2026-03-18", "codex", { usd: 1, tokens: 10 })] },
        {
            name: "big", costStatus: "exact", daily: [
                day("2026-03-01", "codex", { planUSD: 50, sessions: 9 }),
                day("2026-03-17", "claude", { planUSD: 4, usd: 2, sessions: 2 })
            ]
        }
    ]);
    const week = Usage.projectRows(local, 7, NOON);
    assert.deepEqual(week.map(r => [r.name, r.cost, r.source, r.partial]), [["big", 6, "claude", false], ["small", 1, "codex", true], ["", 99, "codex", false]]);
    assert.equal(Usage.projectRows(local, 0, NOON)[0].cost, 56);
    assert.deepEqual(Usage.projectRows(null, 7, NOON), []);
});

test("the budget counts metered cost of this calendar month only", () => {
    const local = {
        actual: { providers: { cursor: { dailyUSD: [{ date: "2026-02-28", usd: 100 }, { date: "2026-03-01", usd: 6 }] } } },
        estimated: { providers: { "xai::grok": { dailyUSD: [{ date: "2026-03-10", usd: 3 }] }, openrouter: { dailyUSD: [{ date: "2026-03-10", usd: 1 }] } } },
        subscription: { providers: { claude: { dailyUSD: [{ date: "2026-03-10", usd: 500 }] } } }
    };
    const state = Usage.budgetState(local, [], 20, NOON);
    assert.equal(state.spentUSD, 10);
    assert.equal(state.estimatedUSD, 4);
    assert.equal(state.pct, 50);
    assert.equal(state.days, 31);
    assert.ok(state.projectedUSD > 15 && state.projectedUSD < 20);
    // OpenRouter's own figure for the month stands in for its sessions.
    const reported = Usage.budgetState(local, [{ id: "openrouter", ok: true, details: { usageMonthlyUSD: 5 } }], 20, NOON);
    assert.equal(reported.spentUSD, 14);
});

test("no budget, no card; and no projection in the first days", () => {
    for (const budget of [undefined, 0, -3, "x"])
        assert.equal(Usage.budgetState({}, [], budget, NOON), null);
    assert.equal(Usage.budgetState({}, [], 5, new Date(2026, 2, 2, 12).getTime()).projectedUSD, null);
});

test("the recap is the last full week in the locale's own weeks", () => {
    const local = spend([
        { name: "tidesi", daily: [day("2026-03-09", "claude", { tokens: 70 }), day("2026-03-15", "claude", { tokens: 30 })] },
        { name: "", daily: [day("2026-03-10", "codex", { tokens: 1 }), day("2026-03-16", "codex", { tokens: 1000 }), day("2026-03-05", "codex", { tokens: 50 })] }
    ]);
    const monday = Usage.weekRecap(local, 1, NOON);
    assert.equal(monday.id, "2026-03-09");
    assert.equal(monday.tokens, 101);
    assert.equal(monday.previousTokens, 50);
    assert.equal(monday.source, "claude");
    assert.equal(monday.project, "tidesi");
    assert.deepEqual(monday.days.map(d => d.tokens), [70, 1, 0, 0, 0, 0, 30]);
    assert.equal(Usage.weekRecap(local, 0, NOON).id, "2026-03-08");
    assert.equal(Usage.weekRecap(spend([]), 1, NOON), null);
});

test("tokens per day are shared without the names of the projects", () => {
    const local = spend([
        { name: "secret", daily: [day("2026-03-18", "claude", { tokens: 5 }), day("2026-01-01", "claude", { tokens: 9 })] },
        { name: "other", daily: [day("2026-03-18", "codex", { tokens: 7 })] }
    ]);
    assert.deepEqual(Usage.dailyTokens(local, 30, NOON), [{ date: "2026-03-18", tokens: 12 }]);
});

test("time at a limit ends with the next reading, or when nobody was looking", () => {
    const at = minutes => NOON + minutes * 60000;
    const points = [{ t: at(0), s: 100 }, { t: at(30), s: 100 }, { t: at(40), s: 2 }, { t: at(60), w: 100 }, { t: at(6000), w: 3 }];
    assert.equal(UsageHistory.timeAtLimit(points, ["s"], at(0), at(10000)), 40 * 60000);
    assert.equal(UsageHistory.timeAtLimit(points, ["s"], at(10), at(10000)), 30 * 60000);
    assert.ok(UsageHistory.timeAtLimit(points, ["w"], at(0), at(10000)) <= 2 * HOUR);
    assert.equal(UsageHistory.timeAtLimit([], ["s"], 0, DAY), 0);
});
