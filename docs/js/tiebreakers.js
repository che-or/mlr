// ── Standings tiebreakers ─────────────────────────────────────────────────────
//
// Teams level on W-L are ordered by MLR's tiebreakers, within their division. The lists changed over the years, so each
// is a named rule set valid for certain seasons (see RULE_SETS and ruleSetFor). The current one:
//   2-way: head-to-head, division record, common opponents (4 game minimum), strength of victory,
//          strength of schedule, run differential, autos (lower is better), alphabetical.
//   3+-way: head-to-head (among the tied teams), division record, strength of victory, strength of schedule,
//          run differential, autos, alphabetical.
// A criterion that separates some of the tied teams but not all of them splits the group: each part is then
// ranked again from the start of the list that fits its size (a 3-way tie that leaves two teams becomes a 2-way tie).

const COMMON_OPP_MIN_GAMES = 4;

// The rule sets and the seasons they are valid for. 'current' is everything not listed.
//   S1     MLR S1
//   S2-3   MLR S2 and S3, MiLR S3
//   S4     MLR S4, MiLR S4
//   current  every later season
export const RULE_SETS = ['S1', 'S2-3', 'S4', 'current'];

export function ruleSetFor(league, season) {
    const n = Number(String(season).match(/^S(\d+)/)?.[1]);
    if (league === 'mlr') return n === 1 ? 'S1' : n <= 3 ? 'S2-3' : n === 4 ? 'S4' : 'current';
    if (league === 'milr') return n === 3 ? 'S2-3' : n === 4 ? 'S4' : 'current';
    return 'current';
}

// Turn a season's schedule into games with a decided winner (g.w overrides the score, as on the schedule).
// A tied score with no override has no winner and counts for nobody's record, but still counts in run differential.
function normalizeGames(games) {
    return games.map(g => {
        const winner = g.w ? (g.w === 'a' ? g.a : g.h)
            : g.ar > g.hr ? g.a : g.hr > g.ar ? g.h : null;
        return { a: g.a, h: g.h, ar: g.ar, hr: g.hr, winner };
    });
}

// Everything the tiebreakers need, from the season's finished games and each team's automatic outs.
// autos: { team: Auto K by its batters + Auto BB by its pitchers }
// ruleSet: one of RULE_SETS, normally ruleSetFor(league, season)
export function buildTiebreakerContext(scheduleGames, autos, ruleSet = 'current') {
    const games = normalizeGames(scheduleGames);
    const wins = {};
    for (const g of games) if (g.winner) wins[g.winner] = (wins[g.winner] || 0) + 1;
    // drawn games (the W-L in the stats leaves them out): each counts as half a win in the standings
    const ties = {};
    for (const g of games) {
        if (g.winner) continue;
        ties[g.a] = (ties[g.a] || 0) + 1;
        ties[g.h] = (ties[g.h] || 0) + 1;
    }
    return { games, wins, ties, autos: autos || {}, ruleSet };
}

// Every team's W, L and PCT from the season's finished games: the one record the standings, the team page and the
// tiebreakers all use. A drawn game with no decided winner counts for nobody.
export function recordsFromContext(ctx) {
    const records = {};
    for (const g of ctx.games) {
        for (const t of [g.a, g.h]) records[t] ||= { W: 0, L: 0, PCT: 0 };
        if (!g.winner) continue;
        records[g.winner].W++;
        records[g.winner === g.a ? g.h : g.a].L++;
    }
    for (const r of Object.values(records)) r.PCT = r.W + r.L ? r.W / (r.W + r.L) : 0;
    return records;
}

// W-L of `team` against opponents accepted by `oppOk`: { w, l }
function recordVs(ctx, team, oppOk) {
    let w = 0, l = 0;
    for (const g of ctx.games) {
        const opp = g.a === team ? g.h : g.h === team ? g.a : null;
        if (opp === null || !oppOk(opp) || !g.winner) continue;
        if (g.winner === team) w++; else l++;
    }
    return { w, l };
}

const pct = ({ w, l }) => w + l ? w / (w + l) : 0.5;

// Sum of final wins of the opponents of every game `team` played (only won games when onlyWins)
function opponentWins(ctx, team, onlyWins) {
    let sum = 0;
    for (const g of ctx.games) {
        const opp = g.a === team ? g.h : g.h === team ? g.a : null;
        if (opp === null) continue;
        if (onlyWins && g.winner !== team) continue;
        sum += ctx.wins[opp] || 0;
    }
    return sum;
}

function runDiff(ctx, team) {
    let rd = 0;
    for (const g of ctx.games) {
        if (g.a === team) rd += g.ar - g.hr;
        else if (g.h === team) rd += g.hr - g.ar;
    }
    return rd;
}

// Each criterion maps a tied group to { team: score } (higher ranks first), or null when it cannot be applied.
function criteria(ctx, divisionTeams) {
    const divSet = new Set(divisionTeams);
    const headToHead = group => {
        const others = t => o => o !== t && group.includes(o);
        return Object.fromEntries(group.map(t => [t, pct(recordVs(ctx, t, others(t)))]));
    };
    const divisionRecord = group =>
        Object.fromEntries(group.map(t => [t, pct(recordVs(ctx, t, o => o !== t && divSet.has(o)))]));
    const commonOpponents = group => {
        const oppsOf = t => new Set(ctx.games.flatMap(g => g.a === t ? [g.h] : g.h === t ? [g.a] : []));
        const opps = group.map(oppsOf);
        const common = o => !group.includes(o) && opps.every(set => set.has(o));
        const recs = group.map(t => recordVs(ctx, t, common));
        if (recs.some(r => r.w + r.l < COMMON_OPP_MIN_GAMES)) return null;
        return Object.fromEntries(group.map((t, i) => [t, pct(recs[i])]));
    };
    // won every game against the others (+1) or lost every one (-1); needs a game against each of them
    const headToHeadSweep = group => {
        const score = {};
        for (const t of group) {
            const recs = group.filter(o => o !== t).map(o => recordVs(ctx, t, x => x === o));
            const played = recs.every(r => r.w + r.l > 0);
            score[t] = played && recs.every(r => r.l === 0) ? 1 : played && recs.every(r => r.w === 0) ? -1 : 0;
        }
        return score;
    };
    const strengthOfVictory = group => Object.fromEntries(group.map(t => [t, opponentWins(ctx, t, true)]));
    const strengthOfSchedule = group => Object.fromEntries(group.map(t => [t, opponentWins(ctx, t, false)]));
    const runDifferential = group => Object.fromEntries(group.map(t => [t, runDiff(ctx, t)]));
    const fewestAutos = group => Object.fromEntries(group.map(t => [t, -(ctx.autos[t] || 0)]));

    const hth = { label: 'head-to-head record', score: headToHead };
    const div = { label: 'division record', score: divisionRecord };
    const sov = { label: 'strength of victory', score: strengthOfVictory };
    const sos = { label: 'strength of schedule', score: strengthOfSchedule };
    const rd = { label: 'run differential', score: runDifferential };
    const auto = { label: 'fewest autos', score: fewestAutos };
    const common = { label: 'record vs. common opponents', score: commonOpponents };
    // Each set: `two` and `many` rank division ties of 2 and 3+ teams, `wcTwo` and `wcMany` wild card ties.
    // `rps` (optional): where a 3+ team tie goes when head-to-head gives no clear result. `noDivisionStep`: wild card ties
    // do not first cut each division down to its best tied team. The home run derby that ended every list is
    // replaced by alphabetical order.
    // head-to-head only counts as clear when some team beat every other tied team in their series (or lost to all of
    // them). A cycle (A beat B, B beat C, C beat A) has none, whatever the records say.
    const series = (t, o) => { const r = recordVs(ctx, t, x => x === o); return r.w - r.l; };
    const clearHth = { label: hth.label, score: group => {
        const clear = group.some(t => group.every(o => o === t || series(t, o) > 0))
            || group.some(t => group.every(o => o === t || series(t, o) < 0));
        return clear ? headToHead(group) : Object.fromEntries(group.map(t => [t, 0]));
    } };
    const sweep = { label: 'head-to-head sweep', score: headToHeadSweep };
    switch (ctx.ruleSet) {
        case 'S1': { // head-to-head, then run differential
            const list = [hth, rd, auto];
            return { two: list, many: list, wcTwo: list, wcMany: list, noDivisionStep: true };
        }
        case 'S2-3': // no strength of victory or schedule
            return {
                two: [hth, div, rd, auto], many: [clearHth, div, rd, auto],
                wcTwo: [hth, common, rd, auto], wcMany: [clearHth, common, rd, auto],
                rps: [rd, auto], noDivisionStep: true,
            };
        case 'S4': // wild card ties of 3+ teams: head-to-head record among all of them, no division step
            return {
                two: [hth, div, sov, sos, rd, auto], many: [hth, div, sov, sos, rd, auto],
                wcTwo: [hth, common, sov, sos, rd, auto], wcMany: [hth, common, sov, sos, rd, auto],
                noDivisionStep: true,
            };
        default:
            return {
                two: [hth, div, common, sov, sos, rd, auto],
                many: [hth, div, sov, sos, rd, auto],
                // wild card ties have no division record; 3+ teams use a head-to-head sweep and common opponents
                wcTwo: [hth, common, sov, sos, rd, auto],
                wcMany: [sweep, common, sov, sos, rd, auto],
            };
    }
}

// Split a group into runs of equal score, best first
function splitByScore(group, score) {
    const sorted = [...group].sort((a, b) => score[b] - score[a]);
    const parts = [];
    for (const t of sorted) {
        const last = parts[parts.length - 1];
        if (last && score[last[0]] === score[t]) last.push(t); else parts.push([t]);
    }
    return parts;
}

// Order a group of teams level on W-L. Returns the teams in standings order and fills `reasons`
// ({ team: label of the criterion that settled its place }).
function breakTie(group, rules, reasons) {
    if (group.length < 2) return group;
    let list = group.length === 2 ? rules.two : rules.many;
    for (let i = 0; i < list.length; i++) {
        const rule = list[i];
        const score = rule.score(group);
        if (!score) continue;
        const parts = splitByScore(group, score);
        if (parts.length === 1) { if (i === 0 && group.length > 2 && rules.rps) { list = rules.rps; i = -1; } continue; }
        // a separated team keeps the reason of the deepest split that still involved it
        for (const t of group) reasons[t] = rule.label;
        return parts.flatMap(part => breakTie(part, rules, reasons));
    }
    for (const t of group) reasons[t] = 'alphabetical';
    return [...group].sort((a, b) => a.localeCompare(b));
}

// Teams best record first, grouped into runs level on W-L-T (a tie counts as half a win)
function groupByRecord(teams, ctx) {
    const T = t => ctx.ties?.[t.abbr] || 0;
    const pctOf = t => T(t) ? (t.W + T(t) / 2) / (t.W + t.L + T(t)) : t.PCT;
    const groups = [];
    for (const t of [...teams].sort((a, b) => pctOf(b) - pctOf(a))) {
        const last = groups[groups.length - 1];
        if (last && last[0].W === t.W && last[0].L === t.L && T(last[0]) === T(t)) last.push(t); else groups.push([t]);
    }
    return groups;
}

// Order a division's teams ({ abbr, W, L, PCT }): by PCT (a tie counts as half a win), then the tiebreakers.
// Returns the same objects in order, each tied team gaining `tiebreak` (the criterion that settled it).
export function rankDivision(teams, ctx) {
    const byPct = groupByRecord(teams, ctx);
    const rules = criteria(ctx, teams.map(t => t.abbr));
    const byAbbr = Object.fromEntries(teams.map(t => [t.abbr, t]));
    return byPct.flatMap(level => {
        if (level.length < 2) return level;
        const reasons = {};
        const ordered = breakTie(level.map(t => t.abbr).sort((a, b) => a.localeCompare(b)), rules, reasons);
        return ordered.map(abbr => Object.assign(byAbbr[abbr], { tiebreak: reasons[abbr] }));
    });
}

// ── Wild cards ────────────────────────────────────────────────────────────────
//
// The wild card race ranks every team that did not win its division. Teams level on W-L are ordered by picking
// the best of them, setting it aside, and picking again from the rest:
//   - a tied team is first set against the teams of its own division: only the highest ranked team of each division
//     (by the division tiebreakers, which stay fixed) goes on to the next steps
//   - 2 teams left: head-to-head, common opponents, strength of victory, strength of schedule, run differential, autos
//   - 3+ teams left: head-to-head sweep, common opponents, then the same
// A step that picks out several teams starts again with just those teams.
// Early rule sets (noDivisionStep) skip the first step, except for two teams of one division, who stay in division order,
// and rank 3+ teams by head-to-head record, not a sweep.

// The best team of a group by the wild card steps, noting in `reasons` why
function bestOfGroup(group, rules, reasons) {
    if (group.length === 1) return group[0];
    let list = group.length === 2 ? rules.wcTwo : rules.wcMany;
    for (let i = 0; i < list.length; i++) {
        const rule = list[i];
        const score = rule.score(group);
        if (!score) continue;
        const parts = splitByScore(group, score);
        if (parts.length === 1) { if (i === 0 && group.length > 2 && rules.rps) { list = rules.rps; i = -1; } continue; }
        if (parts[0].length === 1) { reasons[parts[0][0]] = rule.label; return parts[0][0]; }
        return bestOfGroup(parts[0], rules, reasons);
    }
    const first = [...group].sort((a, b) => a.localeCompare(b))[0];
    reasons[first] = 'alphabetical';
    return first;
}

// teams: { abbr, W, L, PCT } of every team in the race. divisionOf: { abbr: division name }.
// divisionRank: { abbr: place within its division, 0 for the winner }.
// Returns the teams in wild card order, each tied team gaining `tiebreak`.
export function rankWildCard(teams, ctx, divisionOf, divisionRank) {
    const rules = criteria(ctx, []);
    const byAbbr = Object.fromEntries(teams.map(t => [t.abbr, t]));
    return groupByRecord(teams, ctx).flatMap(level => {
        if (level.length < 2) return level;
        const reasons = {};
        const remaining = level.map(t => t.abbr).sort((a, b) => a.localeCompare(b));
        const ordered = [];
        while (remaining.length) {
            let best;
            if (remaining.length === 1) {
                best = remaining[0];
                reasons[best] = reasons[ordered[ordered.length - 1]];
            } else {
                // only the highest ranked team of each division stays in the running
                const topOfDivision = {};
                for (const abbr of remaining) {
                    const d = divisionOf[abbr];
                    if (!(d in topOfDivision) || divisionRank[abbr] < divisionRank[topOfDivision[d]]) topOfDivision[d] = abbr;
                }
                // early seasons skip the division step, except for two teams of one division: they stay in division order
                const sameDivision = remaining.length === 2 && divisionOf[remaining[0]] === divisionOf[remaining[1]];
                const contenders = rules.noDivisionStep && !sameDivision ? remaining : Object.values(topOfDivision);
                if (contenders.length === 1) {
                    best = contenders[0];
                    reasons[best] = 'division tiebreakers';
                } else {
                    best = bestOfGroup(contenders, rules, reasons);
                }
            }
            ordered.push(best);
            remaining.splice(remaining.indexOf(best), 1);
        }
        return ordered.map(abbr => Object.assign(byAbbr[abbr], { tiebreak: reasons[abbr] }));
    });
}
