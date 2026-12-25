// What the Usage & Spend and Overview pages work out from the envelope's local
// sessions (localSpend): the rows per project, the month against a budget, and
// the week that ended. Days are the user's own calendar days, "YYYY-MM-DD", as
// the backend writes them.

function pad(n) {
    return n < 10 ? "0" + n : String(n);
}

function dayKey(date) {
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
}

// `count` days on from `date`, at midnight. Through the calendar, not by adding
// milliseconds: a day is 23 or 25 hours long twice a year.
function addDays(date, count) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate() + count);
}

function amount(value) {
    return typeof value === "number" && isFinite(value) && value > 0 ? value : 0;
}

function projectList(localSpend) {
    var block = (localSpend || {}).byProject || {};
    return Array.isArray(block.projects) ? block.projects : [];
}

function biggest(totals) {
    var best = "";
    for (var key in totals)
        if (best === "" || totals[key] > totals[best])
            best = key;
    return best;
}

// ── Projects ─────────────────────────────────────────────────────────────
// One row per folder over the last `days` days (0 for all of it), dearest
// first: {name, usd, planUSD, cost, tokens, sessions, source, partial}. `cost`
// is both dollar figures, `source` the tool most of its sessions ran in. The
// row named "" gathers the sessions no folder is known for, and comes last.
function projectRows(localSpend, days, nowMs) {
    var from = days > 0 ? dayKey(addDays(new Date(nowMs), 1 - days)) : "";
    var rows = [];
    var list = projectList(localSpend);
    for (var i = 0; i < list.length; i++) {
        var project = list[i] || {};
        var row = {
            name: String(project.name || ""),
            usd: 0,
            planUSD: 0,
            cost: 0,
            tokens: 0,
            sessions: 0,
            source: "",
            partial: project.costStatus === "partial"
        };
        var tools = {};
        var daily = project.daily || [];
        for (var j = 0; j < daily.length; j++) {
            var day = daily[j] || {};
            if (from !== "" && !(day.date >= from))
                continue;
            row.usd += amount(day.usd);
            row.planUSD += amount(day.planUSD);
            row.tokens += amount(day.tokens);
            row.sessions += amount(day.sessions);
            tools[day.source] = (tools[day.source] || 0) + amount(day.sessions);
        }
        if (row.sessions === 0)
            continue;
        row.cost = row.usd + row.planUSD;
        row.source = biggest(tools);
        rows.push(row);
    }
    rows.sort(function (a, b) {
        if ((a.name === "") !== (b.name === ""))
            return a.name === "" ? 1 : -1;
        return b.cost - a.cost || b.tokens - a.tokens || b.sessions - a.sessions;
    });
    return rows;
}

// Tokens per day over the last `days` days, all projects together: what a
// machine tells the others about itself, without the names of its folders.
function dailyTokens(localSpend, days, nowMs) {
    var from = dayKey(addDays(new Date(nowMs), 1 - days));
    var totals = {};
    var list = projectList(localSpend);
    for (var i = 0; i < list.length; i++) {
        var daily = (list[i] || {}).daily || [];
        for (var j = 0; j < daily.length; j++) {
            var day = daily[j] || {};
            if (day.date >= from && amount(day.tokens) > 0)
                totals[day.date] = (totals[day.date] || 0) + day.tokens;
        }
    }
    return Object.keys(totals).sort().map(function (date) {
        return {
            date: date,
            tokens: totals[date]
        };
    });
}

// ── Monthly budget ───────────────────────────────────────────────────────
// What this calendar month has cost on metered keys. Work a plan covers is
// never part of it. The figures are the sessions' own: recorded charges
// ("actual") and tokens priced from the catalog ("estimated"). OpenRouter
// reports the month itself, for everything that used the key, so its figure
// replaces the sessions that went through it.

function baseId(identity) {
    return String(identity || "").toLowerCase().split("::")[0];
}

function monthSpend(localSpend, providers, nowMs) {
    var now = new Date(nowMs);
    var first = new Date(now.getFullYear(), now.getMonth(), 1);
    var next = new Date(now.getFullYear(), now.getMonth() + 1, 1);
    var from = dayKey(first);
    var until = dayKey(next);
    var byProvider = {};

    var groups = ["actual", "estimated"];
    for (var g = 0; g < groups.length; g++) {
        var entries = ((localSpend || {})[groups[g]] || {}).providers || {};
        for (var identity in entries) {
            var daily = (entries[identity] || {}).dailyUSD || [];
            var sum = 0;
            for (var i = 0; i < daily.length; i++)
                if (daily[i] && daily[i].date >= from && daily[i].date < until)
                    sum += amount(daily[i].usd);
            if (sum <= 0)
                continue;
            var id = baseId(identity);
            var row = byProvider[id] || (byProvider[id] = {
                id: id,
                usd: 0,
                estimatedUSD: 0
            });
            row.usd += sum;
            if (groups[g] === "estimated")
                row.estimatedUSD += sum;
        }
    }
    for (var p = 0; p < (providers || []).length; p++) {
        var provider = providers[p] || {};
        var reported = amount((provider.details || {}).usageMonthlyUSD);
        if (provider.id === "openrouter" && provider.ok !== false && reported > 0)
            byProvider.openrouter = {
                id: "openrouter",
                usd: reported,
                estimatedUSD: 0
            };
    }

    var rows = Object.keys(byProvider).map(function (key) {
        return byProvider[key];
    });
    rows.sort(function (a, b) {
        return b.usd - a.usd;
    });
    var spent = 0;
    var estimated = 0;
    for (var k = 0; k < rows.length; k++) {
        spent += rows[k].usd;
        estimated += rows[k].estimatedUSD;
    }
    return {
        month: from.slice(0, 7),
        spentUSD: spent,
        estimatedUSD: estimated,
        rows: rows,
        day: now.getDate(),
        days: Math.round((next - first) / 86400000),
        elapsed: (nowMs - first.getTime()) / (next.getTime() - first.getTime()),
        resetAt: Math.floor(next.getTime() / 1000)
    };
}

// The month against `budget` dollars: the above plus {budgetUSD, pct,
// projectedUSD}, the last null in the month's first two days, when one session
// would still swing it. null without a budget.
function budgetState(localSpend, providers, budget, nowMs) {
    var limit = Number(budget);
    if (!isFinite(limit) || limit <= 0)
        return null;
    var state = monthSpend(localSpend, providers, nowMs);
    state.budgetUSD = limit;
    state.pct = 100 * state.spentUSD / limit;
    state.projectedUSD = state.day > 2 && state.elapsed > 0 ? state.spentUSD / state.elapsed : null;
    return state;
}

// ── Weekly recap ─────────────────────────────────────────────────────────
// The last full week, `firstDay` being the locale's (0 Sunday, 1 Monday):
// {id, from, to, days: [{date, tokens, sessions}], tokens, sessions, source,
// project, previousTokens}. `id` names the week, so it can be dismissed. null
// when nothing ran in it.
function weekRecap(localSpend, firstDay, nowMs) {
    var now = new Date(nowMs);
    var back = (now.getDay() - (Number(firstDay) || 0) + 7) % 7;
    var end = addDays(now, -back);
    var start = addDays(end, -7);
    var before = dayKey(addDays(start, -7));
    var index = {};
    var days = [];
    for (var d = 0; d < 7; d++) {
        var key = dayKey(addDays(start, d));
        index[key] = d;
        days.push({
            date: key,
            tokens: 0,
            sessions: 0
        });
    }
    var recap = {
        id: days[0].date,
        from: start.getTime(),
        to: end.getTime(),
        days: days,
        tokens: 0,
        sessions: 0,
        previousTokens: 0,
        source: "",
        project: ""
    };
    var tools = {};
    var folders = {};
    var list = projectList(localSpend);
    for (var i = 0; i < list.length; i++) {
        var daily = (list[i] || {}).daily || [];
        for (var j = 0; j < daily.length; j++) {
            var day = daily[j] || {};
            var tokens = amount(day.tokens);
            if (index[day.date] === undefined) {
                if (day.date >= before && day.date < days[0].date)
                    recap.previousTokens += tokens;
                continue;
            }
            var sessions = amount(day.sessions);
            days[index[day.date]].tokens += tokens;
            days[index[day.date]].sessions += sessions;
            recap.tokens += tokens;
            recap.sessions += sessions;
            tools[day.source] = (tools[day.source] || 0) + sessions;
            if (list[i].name)
                folders[list[i].name] = (folders[list[i].name] || 0) + sessions;
        }
    }
    if (recap.sessions === 0)
        return null;
    recap.source = biggest(tools);
    recap.project = biggest(folders);
    return recap;
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        dayKey: dayKey,
        projectRows: projectRows,
        dailyTokens: dailyTokens,
        monthSpend: monthSpend,
        budgetState: budgetState,
        weekRecap: weekRecap
    };
}
