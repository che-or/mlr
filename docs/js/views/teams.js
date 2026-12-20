import { state } from '../state.js';
import { loadStats, loadTeamStats, loadPlayoffBrackets, displayName, loadSchedule, loadBoxScoreIndex } from '../data.js';
import { formatStat, parseSortValue, getSeasonSort, getFranchiseKey, getMlrTeamEntry, getMlrLogo, getMlrTeamName,
         getMilrTeamName, getMilrLogoPair, getFcbTeamName, getFcbLogo, getHistoricalTeamName, getHistoricalLogoPair,
         getDivisionsForSeason, getMlrLogoPair, getFcbLogoPair, makeLogoImg, getTeamName, getLogoPair,
         getSessionAlias, getGameLogoPair } from '../utils.js';
import { STAT_DEFINITIONS, STAT_DESCRIPTIONS } from '../constants.js';
import { buildTiebreakerContext, rankDivision, rankWildCard, ruleSetFor, recordsFromContext } from '../tiebreakers.js';

// ── Team list / Standings ─────────────────────────────────────────────────────

// Leagues available in the team stats league selector, in display order
const TEAM_LEAGUES = [
    { key: 'mlr',   label: 'MLR'   },
    { key: 'milr',  label: 'MiLR'  },
    { key: 'fcb',   label: 'FCB'   },
    { key: 'gib',   label: 'GIB'   },
    { key: 'eco',   label: 'ECO'   },
    { key: 'npr',   label: 'NPR'   },
    { key: 'llr',   label: 'LLR'   },
    { key: 'wbc',   label: 'WBC'   },
];

export async function displayTeamList(season, league = 'mlr', view = null) {
    const container = document.getElementById('team-stats-view');
    container.innerHTML = '<p>Loading...</p>';

    try {
        await loadTeamStats(league);

        const divs = state.divisions[league] || {};
        const allSeasons = Object.keys(divs).sort((a, b) => getSeasonSort(a) - getSeasonSort(b));

        const currentSeason = (season && allSeasons.includes(season))
            ? season
            : allSeasons[allSeasons.length - 1] || 'S1';
        const idx = allSeasons.indexOf(currentSeason);
        const prevSeason = idx > 0 ? allSeasons[idx - 1] : null;
        const nextSeason = idx < allSeasons.length - 1 ? allSeasons[idx + 1] : null;

        const teamPitching = (state.stats[`${league}_team_pitching`] || [])
            .filter(r => r['Display Season'] === currentSeason);
        const divisionMap = getDivisionsForSeason(league, currentSeason);
        const tbContext = await loadTiebreakerContext(league, currentSeason);
        // records come from the same finished games as the team schedule; only a season with no schedule falls back to the stats
        const records = tbContext.games.length ? recordsFromContext(tbContext) : buildTeamRecords(teamPitching, league, currentSeason);

        const lgParam = league !== 'mlr' ? `&league=${league}` : '';

        // divisions or the wild card race, never both: the wild card view only exists for seasons with a wild card
        const wildCardSeason = hasWildCard(league, currentSeason) && !!divisionMap;
        const showWildCard = wildCardSeason && view === 'wildcard';
        const viewParam = showWildCard ? '&view=wildcard' : '';

        const leagueOptions = TEAM_LEAGUES.map(l =>
            `<option value="${l.key}" ${l.key === league ? 'selected' : ''}>${l.label}</option>`
        ).join('');
        const seasonOptions = [...allSeasons].reverse().map(s =>
            `<option value="${s}" ${s === currentSeason ? 'selected' : ''}>Season ${s.slice(1)}</option>`
        ).join('');

        let html = `<div class="team-stats-header">
            <h2 class="section-title">
                Standings —
                <select id="team-league-select" class="title-season-select">${leagueOptions}</select>
                <select id="team-season-select" class="title-season-select">${seasonOptions}</select>
                ${wildCardSeason ? `<select id="team-view-select" class="title-season-select">
                    <option value="" ${showWildCard ? '' : 'selected'}>Divisions</option>
                    <option value="wildcard" ${showWildCard ? 'selected' : ''}>Wild Card</option>
                </select>` : ''}
            </h2>
            <div class="season-nav-buttons">
                ${prevSeason ? `<a href="#/team-stats?season=${prevSeason}${lgParam}${viewParam}" class="season-nav-button">&lt; Prev Season</a>` : ''}
                ${nextSeason ? `<a href="#/team-stats?season=${nextSeason}${lgParam}${viewParam}" class="season-nav-button">Next Season &gt;</a>` : ''}
            </div>
        </div>`;

        html += '<div class="standings-columns">';
        if (showWildCard) {
            html += await renderWildCards(divisionMap, records, league, currentSeason, lgParam, tbContext);
        } else if (divisionMap) {
            html += renderDivisionMap(divisionMap, records, league, currentSeason, lgParam, tbContext);
        } else {
            // No division data — show a single league-wide standings table
            const teams = [...new Set(teamPitching.map(r => r.Team).filter(t => t && !/^\d+TM$/.test(t)))];
            html += renderDivisionCard('League Standings', teams, records, league, currentSeason, lgParam, tbContext);
        }
        html += '</div>';

        if (BRACKET_LEAGUES.includes(league)) {
            try {
                const brackets = await loadPlayoffBrackets(league);
                const seasonBracket = brackets?.[currentSeason];
                if (seasonBracket) {
                    const bracketHtml = renderPlayoffBracket(seasonBracket, league, currentSeason);
                    if (bracketHtml) html += bracketHtml;
                }
            } catch (e) {
                // bracket data unavailable — silently skip
            }
        }

        container.innerHTML = html;

        container.querySelector('#team-league-select').addEventListener('change', e => {
            const newLeague = e.target.value;
            const newLgParam = newLeague !== 'mlr' ? `&league=${newLeague}` : '';
            window.location.hash = `#/team-stats?season=${currentSeason}${newLgParam}`;
        });
        container.querySelector('#team-season-select').addEventListener('change', e => {
            window.location.hash = `#/team-stats?season=${e.target.value}${lgParam}${viewParam}`;
        });
        container.querySelector('#team-view-select')?.addEventListener('change', e => {
            window.location.hash = `#/team-stats?season=${currentSeason}${lgParam}${e.target.value ? `&view=${e.target.value}` : ''}`;
        });
        container.querySelectorAll('.team-link, .team-list-item').forEach(el => {
            el.addEventListener('click', () => {
                const abbr = el.dataset.team;
                window.location.hash = `#/team-stats?season=${currentSeason}&team=${encodeURIComponent(abbr)}${lgParam}`;
            });
        });
    } catch (err) {
        console.error(err);
        container.innerHTML = '<p>Failed to load standings data.</p>';
    }
}

function renderDivisionMap(divisionMap, records, league, season, lgParam, tbContext) {
    // Handle nested (AL/NL) or flat division structure
    const isNested = Object.values(divisionMap).every(v => typeof v === 'object' && !Array.isArray(v));
    if (!isNested) {
        return Object.entries(divisionMap).map(([divName, teams]) =>
            renderDivisionCard(divName, teams, records, league, season, lgParam, tbContext)
        ).join('');
    }
    return Object.entries(divisionMap).map(([lg, divs]) =>
        Object.entries(divs).map(([divName, teams]) =>
            renderDivisionCard(`${lg} ${divName}`, teams, records, league, season, lgParam, tbContext)
        ).join('')
    ).join('');
}

// ── Wild cards ───────────────────────────────────────────────────────────────

// Seasons with a wild card: MLR from S2 on, MiLR in S5 and S7
function hasWildCard(league, season) {
    if (league === 'mlr') return Number(season.match(/^S(\d+)/)?.[1]) >= 2;
    if (league === 'milr') return season === 'S5' || season === 'S7';
    return false;
}

// Wild card spots per league: the playoff field of the season (or of the latest season before it, while it is still
// being played) minus its division winners
async function wildCardSpots(league, season, leagueKey, divisionCount) {
    try {
        const brackets = await loadPlayoffBrackets(league);
        const seasons = Object.keys(brackets).filter(s => brackets[s].leagues && getSeasonSort(s) <= getSeasonSort(season))
            .sort((a, b) => getSeasonSort(a) - getSeasonSort(b));
        const reference = brackets[season]?.leagues ? season : seasons[seasons.length - 1];
        const seeds = brackets[reference]?.leagues?.[leagueKey]?.seeds?.length || 0;
        return Math.max(0, seeds - divisionCount);
    } catch (e) {
        return 0;
    }
}

// West, Central and East show as W, C and E; any other division shows its last word
function divisionLabel(divName) {
    const word = divName.split(' ').pop();
    return { West: 'W', Central: 'C', East: 'E' }[word] || word;
}

// One card per league listing every team that is not leading its division, in wild card order
async function renderWildCards(divisionMap, records, league, season, lgParam, tbContext) {
    if (!hasWildCard(league, season) || !divisionMap) return '';
    // divisions belong to the league named first in their name ("AL West"); a lone word is not a league (MLR's "Defunct")
    const leagues = {};
    for (const [divName, teams] of Object.entries(divisionMap)) {
        const lgKey = divName.includes(' ') ? divName.split(' ')[0] : null;
        if (Array.isArray(teams) && lgKey) (leagues[lgKey] ||= []).push([divName, teams]);
    }
    let html = '';
    for (const [lgKey, divisions] of Object.entries(leagues)) {
        if (divisions.length < 2) continue;
        const divisionOf = {}, divisionRank = {}, race = [], leaders = [], divLabels = {};
        for (const [divName, teams] of divisions) {
            const ranked = rankDivision(teams.map(abbr => ({ abbr, ...(records[abbr] || { W: 0, L: 0, PCT: 0 }) })), tbContext);
            ranked.forEach((t, i) => {
                divisionOf[t.abbr] = divName;
                divisionRank[t.abbr] = i;
                const team = { abbr: t.abbr, W: t.W, L: t.L, PCT: t.PCT };
                if (i > 0) race.push(team);
                else { leaders.push(team); divLabels[t.abbr] = divisionLabel(divName); }
            });
        }
        const spots = await wildCardSpots(league, season, lgKey, divisions.length);
        const standings = rankWildCard(race, tbContext, divisionOf, divisionRank);
        // the division leaders in seeding order: they are in different divisions, so only the shared tiebreakers apply
        const seeded = rankWildCard(leaders, tbContext, divisionOf, divisionRank);
        html += `<div class="division-standings-container">
            ${renderStandingsTable(`${lgKey} Division Leaders`, seeded, league, season, 0, divLabels)}
            ${renderStandingsTable(`${lgKey} Wild Card`, standings, league, season, spots)}
        </div>`;
    }
    return html;
}

function renderDivisionCard(divName, teams, records, league, season, lgParam, tbContext) {
    const standings = rankDivision(
        teams.map(abbr => ({ abbr, ...(records[abbr] || { W: 0, L: 0, PCT: 0 }) })),
        tbContext
    );
    orderByBowls(standings, tbContext.bowlSeed);

    return `<div class="division-standings-container">${renderStandingsTable(divName, standings, league, season)}</div>`;
}

// Teams level on record are placed in the order of the bowls they played in, home team first
function orderByBowls(standings, bowlSeed) {
    const level = (a, b) => a.W === b.W && a.L === b.L;
    standings.sort((a, b) => level(a, b) ? (bowlSeed[a.abbr] ?? 0) - (bowlSeed[b.abbr] ?? 0) : 0);
    for (const t of standings) {
        if (bowlSeed[t.abbr] != null && standings.some(o => o !== t && level(o, t))) {
            t.tiebreak = 'bowl pairing';
        }
    }
}

// The title and standings table of one card (the caller wraps it, so a card can hold two tables); a wild card card marks the last of its `spots` playoff places.
// With divLabels ({ team: label }) it is a table of division leaders: a Div column instead of GB.
function renderStandingsTable(divName, standings, league, season, spots = 0, divLabels = null) {
    // Games back relative to the leader of the card, or to the last wild card place (teams in a place are "+")
    const leader = (spots && standings[spots - 1]) || standings[0];
    standings.forEach(t => {
        const gb = ((leader.W - t.W) + (t.L - leader.L)) / 2;
        const size = Math.abs(gb) % 1 ? Math.abs(gb).toFixed(1) : String(Math.abs(gb)); // half-game: one decimal
        t.GB = gb === 0 ? '-' : gb < 0 ? `+${size}` : size;
    });

    const isMLR = league === 'mlr' || league === 'mlr_playoff';

    let html = `<h3 class="division-title">${divName}</h3>
        <table class="stats-table standings-table">
            <thead><tr>${divLabels ? '<th>Div</th>' : ''}<th>Team</th><th>W</th><th>L</th><th>PCT</th>${divLabels ? '' : '<th>GB</th>'}</tr></thead>
            <tbody>`;
    for (const [i, t] of standings.entries()) {
        let logo = '';
        let name = t.abbr;
        if (isMLR) {
            const fk = getFranchiseKey(t.abbr, season);
            const pair = getMlrLogoPair(fk, season);
            name = getMlrTeamName(fk, season);
            logo = pair ? makeLogoImg(pair.dark, pair.light, 'standings-logo') : '';
        } else if (league === 'milr' || league === 'milr_playoff') {
            name = getMilrTeamName(t.abbr, season);
            const pair = getMilrLogoPair(t.abbr, season);
            logo = pair ? makeLogoImg(pair.dark, pair.light, 'standings-logo') : '';
        } else if (league === 'fcb') {
            name = getFcbTeamName(t.abbr, season);
            const pair = getFcbLogoPair(t.abbr, season);
            logo = pair ? makeLogoImg(pair.dark, pair.light, 'standings-logo') : '';
        } else {
            name = getHistoricalTeamName(league, t.abbr, season);
            const pair = getHistoricalLogoPair(league, t.abbr, season);
            logo = pair ? makeLogoImg(pair.dark, pair.light, 'standings-logo') : '';
        }
        const cls = spots && i === spots - 1 ? ' class="wildcard-cutoff"' : '';
        html += `<tr${cls}${t.tiebreak ? ` title="Tied on record; placed by ${t.tiebreak}"` : ''}>
            ${divLabels ? `<td class="standings-div">${divLabels[t.abbr]}</td>` : ''}
            <td><span class="team-link" data-team="${t.abbr}" style="cursor:pointer">${logo}<span class="standings-team-name">${name}</span></span></td>
            <td>${t.W}</td><td>${t.L}</td>
            <td>${formatStat('W-L%', t.PCT)}</td>
            ${divLabels ? '' : `<td>${t.GB}</td>`}
        </tr>`;
    }
    html += '</tbody></table>';
    return html;
}

// Finished games and autos for the standings tiebreakers. Without a schedule every criterion ties, leaving alphabetical order.
async function loadTiebreakerContext(league, season) {
    const [schedule, hitting, pitching, brackets] = await Promise.all([
        loadSchedule(league, season), // finished games only: past sessions, and games of the ongoing one once they have a lineup
        loadStats(league, 'team_hitting'),
        loadStats(league, 'team_pitching'),
        BRACKET_LEAGUES.includes(league) ? loadPlayoffBrackets(league).catch(() => null) : null,
    ]);
    // FCB, GIB, WBC and LLR keep their playoffs in the same schedule; standings count only the sessions before them
    const lastSession = brackets?.[season]?.regular_sessions;
    const games = lastSession ? schedule.filter(g => g.s <= lastSession) : schedule;

    const autos = {};
    const addAutos = (rows, col) => {
        for (const r of rows) {
            if (r['Display Season'] !== season || !r.Team || r.Team === '2TM') continue;
            autos[r.Team] = (autos[r.Team] || 0) + (r[col] || 0);
        }
    };
    addAutos(hitting, 'Auto K');
    addAutos(pitching, 'Auto BB');
    // FCB bowls pair teams in standings order with the higher place at home, so they show how ties were settled
    const bracket = brackets?.[season];
    const bowlSeed = {};
    if (bracket?.seed_by_bowls) {
        bracket.sections[0].columns.forEach((c, i) => c.matchups.forEach(m => { bowlSeed[m.home] = 2 * i; bowlSeed[m.away] = 2 * i + 1; }));
    }
    return { ...buildTiebreakerContext(games, autos, ruleSetFor(league, season)), bowlSeed };
}

function teamListCard(abbr, league, season, lgParam) {
    return `<div class="team-list-item" data-team="${abbr}">
        <p class="team-list-name">${abbr}</p>
    </div>`;
}

function buildTeamRecords(teamPitching, league, season) {
    const records = {};
    for (const r of teamPitching) {
        const abbr = r.Team;
        if (!abbr || abbr === '2TM') continue;
        const w = r.W || 0, l = r.L || 0;
        records[abbr] = { W: w, L: l, PCT: r['W-L%'] || 0 };
    }
    return records;
}

// ── Playoff bracket rendering ─────────────────────────────────────────────────

// MLR and MiLR keep their postseason as separate data; the others play it in the same gamelog as the regular season
const BRACKET_LEAGUES = ['mlr', 'milr', 'fcb', 'gib', 'wbc', 'llr'];

function renderPlayoffBracket(bracket, league, season) {
    const sections = bracket.sections || [];
    const hasData = bracket.rounds.some(r => r.matchups.length > 0) || sections.length > 0;
    if (!hasData) return '';

    const hasPostseasonTab = league === 'mlr' || league === 'milr';
    const lgParam = `${league !== 'mlr' ? `&league=${league}` : ''}${hasPostseasonTab ? '&scope=post' : ''}`;
    const leagueEntries = Object.entries(bracket.leagues || {});
    const rounds = bracket.rounds;
    const finalRound = rounds[rounds.length - 1];

    const seedsMap = {};
    // a single bracket (MiLR S3) lists its seeds at the top level instead of per league
    (bracket.seeds || []).forEach((abbr, i) => { seedsMap[abbr] = i + 1; });
    for (const [, lgData] of leagueEntries) {
        (lgData.seeds || []).forEach((abbr, i) => { seedsMap[abbr] = i + 1; });
    }

    let bodyHtml;
    if (!rounds.length) {
        bodyHtml = '';
    } else if (leagueEntries.length >= 2 && rounds.length > 1) {
        bodyHtml = renderTwoLeagueBracketBody(rounds, leagueEntries, league, season, lgParam, seedsMap);
    } else if (rounds.length === 1) {
        // Championship: single centered matchup, no connector lines needed
        const m = finalRound.matchups[0];
        bodyHtml = `<div class="bracket-single">${m ? renderMatchupCard(m, league, season, lgParam, seedsMap) : tbd()}</div>`;
    } else {
        bodyHtml = renderSingleLeagueBracketBody(rounds, league, season, lgParam, seedsMap);
    }

    // Champion banner
    const finalGame = bracket.champion || finalRound?.matchups?.[0];
    let championHtml = '';
    if (finalGame) {
        const winnerAbbr = bracketWinner(finalGame) === 'h' ? finalGame.home : finalGame.away;
        const { name, logo } = teamInfoForBracket(winnerAbbr, league, season, 'bracket-champion-logo');
        const championHref = `#/team-stats?season=${season}&team=${encodeURIComponent(winnerAbbr)}${lgParam}`;
        championHtml = `<div class="bracket-champion">
            <div class="bracket-champion-label">${bracket.champion_label || `${shortenRoundName(finalRound.name)} Champion`}</div>
            <div class="bracket-champion-team">${logo}<a class="bracket-champion-name bracket-team-link" href="${championHref}">${name}</a></div>
        </div>`;
    }

    return `<div class="playoff-bracket">
        <h3 class="playoff-bracket-title">${bracket.title || 'Playoffs'}</h3>
        ${bodyHtml ? `<div class="bracket-body">${bodyHtml}</div>` : ''}
        ${sections.map(s => renderBracketSection(s, league, season, lgParam, seedsMap)).join('')}
        ${championHtml}
    </div>`;
}

// A titled row of rounds without connector lines, for tiebreakers and double elimination
function renderBracketSection(section, league, season, lgParam, seedsMap) {
    const cols = section.columns.map(c => `<div class="bracket-section-col">
        ${c.name === section.label ? '' : `<div class="bracket-round-name">${c.name}</div>`}
        <div class="bracket-section-matchups">${c.matchups.map(m => `<div>
            ${m.label ? `<div class="bracket-game-label">${m.label}</div>` : ''}
            ${renderMatchupCard(m, league, season, lgParam, seedsMap)}
        </div>`).join('')}</div>
    </div>`).join('');
    return `<div class="bracket-section">
        ${section.label ? `<div class="bracket-league-header">${section.label}</div>` : ''}
        <div class="bracket-section-cols">${cols}</div>
    </div>`;
}

function renderTwoLeagueBracketBody(rounds, leagueEntries, league, season, lgParam, seedsMap = {}) {
    const [lg1Key, lg1Data] = leagueEntries[0];
    const [lg2Key, lg2Data] = leagueEntries[1];
    const finalRound = rounds[rounds.length - 1];
    const nonFinalRounds = rounds.slice(0, -1);

    const hideName = nonFinalRounds.length === 1;

    // Left half: lg1, outer→inner (rounds in order)
    const leftCols = nonFinalRounds.map((round, i) => {
        const matchups = round.matchups.filter(m => m.league === lg1Key);
        const nextRound = rounds[i + 1];
        const nextMatchups = nextRound.matchups.filter(m => m.league === lg1Key || !m.league);
        return renderBracketCol(round.name, matchups, nextMatchups, league, season, lgParam, 'left', i === 0, seedsMap, hideName);
    }).join('');

    // Right half: lg2, inner→outer (nonFinalRounds reversed so innermost is leftmost)
    const reversedNonFinal = [...nonFinalRounds].reverse();
    const rightCols = reversedNonFinal.map((round, i) => {
        const matchups = round.matchups.filter(m => m.league === lg2Key);
        const nextRound = i === 0 ? finalRound : reversedNonFinal[i - 1];
        const nextMatchups = nextRound.matchups.filter(m => m.league === lg2Key || !m.league);
        const isOuter = i === reversedNonFinal.length - 1;
        return renderBracketCol(round.name, matchups, nextMatchups, league, season, lgParam, 'right', isOuter, seedsMap, hideName);
    }).join('');

    // Center: final round
    const finalMatchup = finalRound.matchups.length
        ? finalRound.matchups.map(m => renderMatchupCard(m, league, season, lgParam, seedsMap)).join('')
        : tbd();
    const finalHtml = `<div class="bracket-center">
        <div class="bracket-round-name">${shortenRoundName(finalRound.name)}</div>
        <div class="bracket-col-matchups">
            <div class="bracket-pair bracket-pair-single">${finalMatchup}</div>
        </div>
    </div>`;

    return `<div class="bracket-half bracket-half-left">
        <div class="bracket-league-header">${lg1Data.label}</div>
        <div class="bracket-half-cols">${leftCols}</div>
    </div>
    ${finalHtml}
    <div class="bracket-half bracket-half-right">
        <div class="bracket-league-header">${lg2Data.label}</div>
        <div class="bracket-half-cols">${rightCols}</div>
    </div>`;
}

function renderSingleLeagueBracketBody(rounds, league, season, lgParam, seedsMap = {}) {
    const finalRound = rounds[rounds.length - 1];
    const nonFinalRounds = rounds.slice(0, -1);

    if (nonFinalRounds.length === 1 && nonFinalRounds[0].matchups.length === 2) {
        // 4-team: matchup 1 on left, final in center, matchup 2 on right
        const [m1, m2] = nonFinalRounds[0].matchups;
        const fakeNext = finalRound.matchups.slice(0, 1);
        const leftCol  = renderBracketCol(nonFinalRounds[0].name, [m1], fakeNext, league, season, lgParam, 'left', true, seedsMap);
        const rightCol = renderBracketCol(nonFinalRounds[0].name, [m2], fakeNext, league, season, lgParam, 'right', true, seedsMap);
        const finalHtml = `<div class="bracket-center">
            <div class="bracket-round-name">${shortenRoundName(finalRound.name)}</div>
            <div class="bracket-col-matchups">
                <div class="bracket-pair bracket-pair-single">
                    ${finalRound.matchups.map(m => renderMatchupCard(m, league, season, lgParam, seedsMap)).join('') || tbd()}
                </div>
            </div>
        </div>`;
        return `<div class="bracket-half bracket-half-left"><div class="bracket-half-cols">${leftCol}</div></div>
                ${finalHtml}
                <div class="bracket-half bracket-half-right"><div class="bracket-half-cols">${rightCol}</div></div>`;
    }

    // Generic fallback for other single-league formats
    return rounds.map(r =>
        `<div class="bracket-round-col">
            <div class="bracket-round-name">${shortenRoundName(r.name)}</div>
            <div class="bracket-col-matchups">
                ${r.matchups.map(m =>
                    `<div class="bracket-pair bracket-pair-single">${renderMatchupCard(m, league, season, lgParam, seedsMap)}</div>`
                ).join('') || tbd()}
            </div>
        </div>`
    ).join('');
}

function renderBracketCol(roundName, matchups, nextMatchups, league, season, lgParam, side, isOuter = false, seedsMap = {}, hideName = false) {
    const ratio = matchups.length / (nextMatchups.length || 1);
    let pairsHtml = '';
    if (ratio >= 2 && matchups.length >= 2) {
        for (let i = 0; i < matchups.length; i += 2) {
            pairsHtml += `<div class="bracket-pair bracket-pair-${side} bracket-pair-double">`;
            pairsHtml += matchups.slice(i, i + 2).map(m => renderMatchupCard(m, league, season, lgParam, seedsMap)).join('');
            pairsHtml += `</div>`;
        }
    } else if (matchups.length > 1) {
        pairsHtml = `<div class="bracket-pair bracket-pair-${side} bracket-pair-straight">`;
        pairsHtml += matchups.map(m => renderMatchupCard(m, league, season, lgParam, seedsMap)).join('');
        pairsHtml += `</div>`;
    } else if (matchups.length === 1) {
        pairsHtml = `<div class="bracket-pair bracket-pair-${side} bracket-pair-single">${renderMatchupCard(matchups[0], league, season, lgParam, seedsMap)}</div>`;
    } else {
        pairsHtml = `<div class="bracket-pair bracket-pair-${side} bracket-pair-single">${tbd()}</div>`;
    }

    const colClass = isOuter ? 'bracket-col-outer' : 'bracket-col-inner';
    const nameHtml = hideName ? '' : `<div class="bracket-round-name">${shortenRoundName(roundName)}</div>`;
    return `<div class="bracket-round-col bracket-col-${side} ${colClass}">
        ${nameHtml}
        <div class="bracket-col-matchups">${pairsHtml}</div>
    </div>`;
}

// 'a', 'h' or null. 'w' is set on games whose score doesn't show the winner
function bracketWinner(m) {
    return m.w || (m.away_score > m.home_score ? 'a' : m.home_score > m.away_score ? 'h' : null);
}

function renderMatchupCard(m, league, season, lgParam, seedsMap = {}) {
    const awayWon = bracketWinner(m) === 'a';
    const homeWon = bracketWinner(m) === 'h';
    // a level score was settled by a home run derby
    const derby = m.w && m.away_score === m.home_score ? '<div class="bracket-game-label">Won in HRD</div>' : '';
    const away = teamInfoForBracket(m.away, league, season, 'bracket-logo');
    const home = teamInfoForBracket(m.home, league, season, 'bracket-logo');
    const awayHref = `#/team-stats?season=${season}&team=${encodeURIComponent(m.away)}${lgParam}`;
    const homeHref = `#/team-stats?season=${season}&team=${encodeURIComponent(m.home)}${lgParam}`;
    const awayInner = away.logo || `<span class="bracket-abbr">${m.away}</span>`;
    const homeInner = home.logo || `<span class="bracket-abbr">${m.home}</span>`;
    const awayTitle = m.away_score != null ? `${away.name}: ${m.away_score}` : away.name;
    const homeTitle = m.home_score != null ? `${home.name}: ${m.home_score}` : home.name;
    const awaySeed = seedsMap[m.away] != null ? `<span class="bracket-seed">${seedsMap[m.away]}</span>` : '';
    const homeSeed = seedsMap[m.home] != null ? `<span class="bracket-seed">${seedsMap[m.home]}</span>` : '';
    const awayScore = m.away_score != null ? `<span class="bracket-score">${m.away_score}</span>` : `<span class="bracket-score"></span>`;
    const homeScore = m.home_score != null ? `<span class="bracket-score">${m.home_score}</span>` : `<span class="bracket-score"></span>`;
    return `<div class="bracket-matchup">
        <a class="bracket-team-slot${awayWon ? ' bracket-winner' : (homeWon ? ' bracket-loser' : '')}" href="${awayHref}" title="${awayTitle}"><span class="bracket-slot-logo">${awaySeed}${awayInner}</span>${awayScore}</a>
        <a class="bracket-team-slot${homeWon ? ' bracket-winner' : (awayWon ? ' bracket-loser' : '')}" href="${homeHref}" title="${homeTitle}"><span class="bracket-slot-logo">${homeSeed}${homeInner}</span>${homeScore}</a>
        ${derby}
    </div>`;
}

function teamInfoForBracket(abbr, league, season, logoClass) {
    let name = abbr, logo = '';
    if (league === 'mlr') {
        const fk = getFranchiseKey(abbr, season);
        name = getMlrTeamName(fk, season);
        const pair = getMlrLogoPair(fk, season);
        logo = pair ? makeLogoImg(pair.dark, pair.light, logoClass) : '';
    } else if (league === 'milr') {
        name = getMilrTeamName(abbr, season);
        const pair = getMilrLogoPair(abbr, season);
        logo = pair ? makeLogoImg(pair.dark, pair.light, logoClass) : '';
    } else if (league === 'fcb') {
        name = getFcbTeamName(abbr, season);
        const pair = getFcbLogoPair(abbr, season);
        logo = pair ? makeLogoImg(pair.dark, pair.light, logoClass) : '';
    } else {
        name = getHistoricalTeamName(league, abbr, season);
        const pair = getHistoricalLogoPair(league, abbr, season);
        logo = pair ? makeLogoImg(pair.dark, pair.light, logoClass) : '';
    }
    return { name, logo };
}

function tbd() {
    return `<div class="bracket-matchup bracket-tbd">
        <div class="bracket-team-slot"><span class="bracket-slot-logo"></span><span class="bracket-score"></span></div>
        <div class="bracket-team-slot"><span class="bracket-slot-logo"></span><span class="bracket-score"></span></div>
    </div>`;
}

function shortenRoundName(name) {
    return name.replace('League Championship', 'League');
}

// ── Individual team page ──────────────────────────────────────────────────────

export async function displayTeamStatsPage(teamAbbr, season, league = 'mlr', scopeParam = null) {
    const container = document.getElementById('team-stats-view');
    container.innerHTML = '<p>Loading...</p>';

    // One page holds the regular season and the postseason: an old '<league>_playoff' URL just opens on the Postseason tab
    const base = league.replace('_playoff', '');
    const poLeague = `${base}_playoff`;
    const hasPlayoffs = base === 'mlr' || base === 'milr';
    const initialScope = hasPlayoffs && (scopeParam === 'post' || league.endsWith('_playoff')) ? 'post' : 'reg';
    league = base;

    try {
        await Promise.all([
            loadStats(league, 'hitting'),
            loadStats(league, 'pitching'),
            loadTeamStats(league),
            ...(hasPlayoffs ? [
                loadStats(poLeague, 'hitting'), loadStats(poLeague, 'pitching'), loadTeamStats(poLeague),
            ] : []),
        ]);

        const isMLR = league === 'mlr';
        const isMiLR = league === 'milr';

        // Resolve display season — URL may pass e.g. "S12"
        const displaySeason = season || state.seasonsWithStats.slice(-1)[0] || 'S1';
        const seasonNum = parseInt(displaySeason.slice(1));

        // Resolve franchise key and actual abbreviation
        const franchiseKey = isMLR ? getFranchiseKey(teamAbbr, displaySeason) : teamAbbr;
        let actualAbbr = teamAbbr;
        if (isMLR) {
            const mlrHist = state.teamHistory.mlr[franchiseKey];
            const entry = mlrHist?.find(e => seasonNum >= e.start && (e.end === 9999 || seasonNum <= e.end));
            if (entry) actualAbbr = entry.abbr;
        }

        // Filter stats for this team+season
        const hitting  = (state.stats[`${league}_hitting`]  || []).filter(r => r['Display Season'] === displaySeason && r.Team === actualAbbr);
        const pitching = (state.stats[`${league}_pitching`] || []).filter(r => r['Display Season'] === displaySeason && r.Team === actualAbbr);
        const teamHit  = (state.stats[`${league}_team_hitting`]  || []).find(r => r['Display Season'] === displaySeason && r.Team === actualAbbr);
        const teamPit  = (state.stats[`${league}_team_pitching`] || []).find(r => r['Display Season'] === displaySeason && r.Team === actualAbbr);

        const poRows = (key, find = false) => {
            const rows = state.stats[`${poLeague}_${key}`] || [];
            const match = r => r['Display Season'] === displaySeason && r.Team === actualAbbr;
            return find ? rows.find(match) : rows.filter(match);
        };
        const poHitting  = hasPlayoffs ? poRows('hitting')  : [];
        const poPitching = hasPlayoffs ? poRows('pitching') : [];
        const poTeamHit  = hasPlayoffs ? poRows('team_hitting', true)  : undefined;
        const poTeamPit  = hasPlayoffs ? poRows('team_pitching', true) : undefined;
        const hasPostseason = poHitting.length > 0 || poPitching.length > 0;
        const scope = hasPostseason ? initialScope : 'reg';
        const scopeQuery = scope === 'post' ? '&scope=post' : '';

        // Navigation
        const allSeasons = buildTeamSeasons(franchiseKey, league, isMLR, isMiLR);
        const idx = allSeasons.indexOf(displaySeason);
        const prev = idx > 0 ? allSeasons[idx - 1] : null;
        const next = idx < allSeasons.length - 1 ? allSeasons[idx + 1] : null;

        const prevAbbr = isMLR && prev ? (getMlrTeamEntry(franchiseKey, prev)?.abbr ?? teamAbbr) : teamAbbr;
        const nextAbbr = isMLR && next ? (getMlrTeamEntry(franchiseKey, next)?.abbr ?? teamAbbr) : teamAbbr;

        const lgParam = (league !== 'mlr' ? `&league=${league}` : '') + scopeQuery;
        const teamName = isMLR  ? getMlrTeamName(franchiseKey, displaySeason)
                       : isMiLR ? getMilrTeamName(actualAbbr, displaySeason)
                       : league === 'fcb' ? getFcbTeamName(actualAbbr, displaySeason)
                       : getHistoricalTeamName(league, actualAbbr, displaySeason);
        const logoPair = isMLR ? getMlrLogoPair(franchiseKey, displaySeason)
                       : isMiLR ? getMilrLogoPair(actualAbbr, displaySeason)
                       : league === 'fcb' ? getFcbLogoPair(actualAbbr, displaySeason)
                       : getHistoricalLogoPair(league, actualAbbr, displaySeason);

        let html = `<div class="team-stats-header">
            <h2 class="section-title">
                ${logoPair ? makeLogoImg(logoPair.dark, logoPair.light, 'player-team-logo') : ''}
                ${teamName} — Season ${displaySeason.slice(1)}
            </h2>
            <div class="season-nav-buttons">
                ${prev ? `<a href="#/team-stats?season=${prev}&team=${prevAbbr}${lgParam}" class="season-nav-button">&lt; Prev Season</a>` : ''}
                ${next ? `<a href="#/team-stats?season=${next}&team=${nextAbbr}${lgParam}" class="season-nav-button">Next Season &gt;</a>` : ''}
            </div>
        </div>`;

        html += await buildSchedule(league, displaySeason, actualAbbr);

        const tablesFor = (hit, pit, tHit, tPit) =>
            `${hit.length ? createTeamRosterTable('Batting Stats', hit, false, tHit) : ''}
             ${pit.length ? createTeamRosterTable('Pitching Stats', pit, true, tPit) : ''}`;
        if (hasPostseason) {
            html += `<div class="franchise-toggles">
                <div class="lt-season-toggle" data-group="scope">
                    <button class="lt-season-btn ${scope === 'reg' ? 'active' : ''}" data-value="reg">Regular Season</button>
                    <button class="lt-season-btn ${scope === 'post' ? 'active' : ''}" data-value="post">Postseason</button>
                </div>
            </div>`;
        }
        html += `<div data-pane="reg" ${scope === 'reg' ? '' : 'style="display:none"'}>${tablesFor(hitting, pitching, teamHit, teamPit)}</div>`;
        if (hasPostseason) {
            html += `<div data-pane="post" ${scope === 'post' ? '' : 'style="display:none"'}>${tablesFor(poHitting, poPitching, poTeamHit, poTeamPit)}</div>`;
        }

        container.innerHTML = html;
        container.querySelectorAll('.lt-season-toggle .lt-season-btn').forEach(btn => btn.addEventListener('click', () => {
            container.querySelectorAll('.lt-season-toggle .lt-season-btn').forEach(b => b.classList.toggle('active', b === btn));
            container.querySelectorAll('[data-pane]').forEach(p => { p.style.display = p.dataset.pane === btn.dataset.value ? '' : 'none'; });
            // keep prev/next season on the same tab
            const q = btn.dataset.value === 'post' ? '&scope=post' : '';
            container.querySelectorAll('.season-nav-button').forEach(a => {
                a.setAttribute('href', a.getAttribute('href').replace(/&scope=post/, '') + q);
            });
        }));
        makeTablesClickable(container);
        wirePlayerLinks(container, league);

    } catch (err) {
        console.error(err);
        container.innerHTML = '<p>Failed to load team data.</p>';
    }
}

// ── Schedule ─────────────────────────────────────────────────────────────────

const ROUND_NAMES = { WC: 'Wild Card', DS: 'Division Series', CS: 'Championship Series', PC: 'Paper Cup' };
const MILR_ROUND_NAMES = { ...ROUND_NAMES, PC: 'Styrofoam Cup' };

// One team's finished games in a season, regular season or playoffs depending on the league being viewed: opponent and final score,
// linking to the box score when there is one. The schedule files list finished games only. Returns '' when no games were built for the season.
async function buildSchedule(league, season, abbr) {
    const base = league.replace('_playoff', '');
    const hasPlayoffs = base === 'mlr' || base === 'milr';
    const [regular, playoffs, index] = await Promise.all([
        loadSchedule(base, season),
        hasPlayoffs ? loadSchedule(`${base}_playoff`, season) : [],
        loadBoxScoreIndex().catch(() => null),
    ]);
    const boxIds = new Map((index?.seasons || []).map(e => [`${e.league}_${e.season}`, new Set(e.ids || [])]));
    const roundNames = base === 'milr' ? MILR_ROUND_NAMES : ROUND_NAMES;
    const lgParam = base !== 'mlr' ? `&league=${base}` : '';

    const boxFor = (g, scope, label) => {
        const away = g.a === abbr;
        if (!away && g.h !== abbr) return null;
        // the schedule file only has finished games, so every game here counts; it links to a box score if it has one
        const hasBox = boxIds.get(`${scope}_${season}`)?.has(g.id);
        const own = away ? g.ar : g.hr, other = away ? g.hr : g.ar;
        const opp = away ? g.h : g.a;
        const result = g.w ? (g.w === (away ? 'a' : 'h') ? 'W' : 'L') : own > other ? 'W' : own < other ? 'L' : 'T';

        // an opponent that played this session under another name shows as it was then
        const alias = getSessionAlias(scope, season, g.s, opp);
        const oppAbbr = alias?.abbr ?? opp;
        const pair = getGameLogoPair(scope, opp, season, g.s);
        const logo = pair?.dark ? makeLogoImg(pair.dark, pair.light, 'schedule-logo', oppAbbr) : `<span class="schedule-abbr">${oppAbbr}</span>`;
        const text = `${result} ${own}-${other}${g.w && own === other ? '*' : ''}`;
        const title = `${label}: ${away ? '@' : 'vs'} ${alias?.name ?? getTeamName(scope, opp, season)}`;
        const inner = `<span class="schedule-opp">${away ? '@' : ''}${logo}</span><span class="schedule-score">${text}</span>`;
        const classes = `schedule-box schedule-${result}`;
        const html = hasBox
            ?`<a class="${classes}" title="${title}" href="#/scores?league=${scope}&season=${season}&game=${g.id}">${inner}</a>`
            : `<span class="${classes}" title="${title}">${inner}</span>`;
        return { result, html };
    };

    const regularBoxes = regular.map(g => boxFor(g, base, `Session ${g.s}`)).filter(Boolean);
    const playoffBoxes = playoffs.map(g => boxFor(g, `${base}_playoff`, roundNames[g.s] || g.s)).filter(Boolean);
    if (!regularBoxes.length && !playoffBoxes.length) return '';

    const recordOf = boxes => {
        const rec = { W: 0, L: 0, T: 0 };
        boxes.forEach(r => rec[r.result]++);
        return `${rec.W}-${rec.L}${rec.T ? `-${rec.T}` : ''}`;
    };
    const block = (title, boxes) => boxes.length ? `<div class="team-schedule">
        <div class="team-schedule-title">${title} <span class="team-schedule-record">(${recordOf(boxes)})</span></div>
        <div class="team-schedule-boxes">
            ${boxes.map(r => r.html).join('')}
        </div>
    </div>` : '';
    return block('Schedule', regularBoxes) + block('Playoff Schedule', playoffBoxes);
}

function buildTeamSeasons(franchiseKey, league, isMLR, isMiLR) {
    if (isMLR) {
        const entries = state.teamHistory.mlr[franchiseKey] || [];
        const maxSeason = state.seasonsWithStats.length ? parseInt(state.seasonsWithStats.slice(-1)[0].slice(1)) : 1;
        const seasons = [];
        for (const e of entries) {
            for (let s = e.start; s <= Math.min(e.end === 9999 ? maxSeason : e.end, maxSeason); s++) {
                seasons.push(`S${s}`);
            }
        }
        return seasons;
    }
    // MiLR / FCB: use team history keys
    const hist = isMiLR ? state.teamHistory.milr : state.teamHistory.fcb;
    return Object.keys(hist)
        .filter(s => hist[s][franchiseKey])
        .sort((a, b) => getSeasonSort(a) - getSeasonSort(b));
}

// opts (all optional): firstHeader (default 'Player'); rowLabel(r) -> html for the first cell (default: player link);
// omitType drops the Batting/Pitching Type column; keepOrder skips the default PA/IP sort.
export function createTeamRosterTable(title, stats, isPitching, totals, totalLabel = 'Team Total', opts = {}) {
    const typeCol = isPitching ? 'Pitching Type' : 'Batting Type';
    const cols = isPitching
        ? STAT_DEFINITIONS.pitching['Standard Pitching'].filter(s => s !== 'Display Season' && s !== 'Team')
        : STAT_DEFINITIONS.batting['Standard Batting'].filter(s => s !== 'Display Season' && s !== 'Team');
    if (opts.omitType) cols.splice(0, cols.length, ...cols.filter(s => s !== typeCol));

    const headers = [opts.firstHeader || 'Player', ...cols];
    const typeDefs = isPitching ? state.typeDefinitions.pitching : state.typeDefinitions.batting;

    let html = `<h3>${title}</h3><div class="stats-table-container"><table class="stats-table"><thead><tr>`;
    headers.forEach((stat, i) => {
        const cls   = i < 1 ? ` class="sticky-col col-0"` : '';
        const label = (stat === typeCol) ? 'Type' : stat;
        const desc  = STAT_DESCRIPTIONS[stat] || '';
        html += `<th${cls} title="${desc}">${label}</th>`;
    });
    html += '</tr></thead><tbody>';

    const currentName = id => displayName(id);
    const sortKey = isPitching ? 'IP' : 'PA';
    const ordered = opts.keepOrder ? stats : stats.slice().sort((a, b) => (b[sortKey] || 0) - (a[sortKey] || 0));
    ordered.forEach(r => {
        const first = opts.rowLabel ? opts.rowLabel(r)
            : `<span class="player-link" data-player-id="${r.ID}" style="cursor:pointer;text-decoration:underline">${currentName(r.ID)}</span>`;
        html += `<tr><td class="sticky-col col-0">${first}</td>`;
        cols.forEach(stat => {
            if (stat === typeCol) {
                const code     = r[stat] || '';
                const fullName = typeDefs?.[code] || '';
                html += `<td title="${fullName}">${code || '-'}</td>`;
                return;
            }
            let val = r[stat];
            if (val !== 'Inf.') {
                if (!isPitching && stat === 'BA'  && (r.AB || 0) === 0) val = null;
                if (isPitching  && stat === 'ERA' && (r.IP || 0) === 0) val = null;
                if (isPitching  && stat === 'W-L%' && (r.W || 0) + (r.L || 0) === 0) val = null;
            }
            html += `<td>${formatStat(stat, val)}</td>`;
        });
        html += '</tr>';
    });

    html += '</tbody>';
    if (totals) {
        html += `<tfoot><tr class="career-row"><td class="sticky-col col-0"><strong>${totalLabel}</strong></td>`;
        cols.forEach(stat => {
            if (stat === typeCol) { html += '<td>-</td>'; return; }
            html += `<td><strong>${formatStat(stat, totals[stat])}</strong></td>`;
        });
        html += '</tr></tfoot>';
    }
    html += '</table></div>';
    return html;
}

export function makeTablesClickable(container) {
    container.querySelectorAll('.stats-table').forEach(table => {
        const headers = table.querySelectorAll('thead th');
        const titleEl = table.closest('.stats-table-container')?.previousElementSibling;
        const isPitching = titleEl?.textContent?.includes('Pitching');
        const isOpponent = titleEl?.textContent?.includes('Opponent');
        const LOWER_BETTER_PITCH = new Set(['ERA', 'FIP', 'WHIP', 'H6', 'HR6', 'BB6', 'RE24', 'HR%', 'BB%', 'ERA-', 'Avg Diff']);

        headers.forEach((th, colIdx) => {
            const stat = th.textContent.trim();
            if (stat === 'Player' || stat === 'Team' || stat === 'Season') return;
            th.style.cursor = 'pointer';
            th.addEventListener('click', () => {
                const tbody = table.querySelector('tbody');
                if (!tbody) return;
                const rows = [...tbody.querySelectorAll('tr')];
                const cur = th.dataset.sortDir;
                const lowerBetter = isOpponent ? !['SB','CS'].includes(stat) : (isPitching && LOWER_BETTER_PITCH.has(stat));
                const primary = lowerBetter ? 'asc' : 'desc';
                const next = !cur ? primary : cur === primary ? (lowerBetter ? 'desc' : 'asc') : 'default';

                headers.forEach(h => { delete h.dataset.sortDir; h.querySelector('.sort-arrow')?.remove(); });

                if (next === 'default') {
                    rows.sort((a, b) => (a.dataset.originalIndex || 0) - (b.dataset.originalIndex || 0));
                } else {
                    th.dataset.sortDir = next;
                    const arrow = document.createElement('span');
                    arrow.className = 'sort-arrow';
                    arrow.innerHTML = next === 'asc' ? ' &uarr;' : ' &darr;';
                    th.appendChild(arrow);
                    rows.sort((a, b) => {
                        const av = parseSortValue(a.cells[colIdx]?.textContent, next);
                        const bv = parseSortValue(b.cells[colIdx]?.textContent, next);
                        return next === 'asc' ? av - bv : bv - av;
                    });
                }
                rows.forEach((r, i) => { r.dataset.originalIndex = r.dataset.originalIndex || i; tbody.appendChild(r); });
            });
        });
    });
}

export function wirePlayerLinks(container, league) {
    container.querySelectorAll('.player-link[data-player-id]').forEach(el => {
        el.addEventListener('click', () => {
            const id = parseInt(el.dataset.playerId);
            import('./player.js').then(m => {
                m.displayPlayerPage(id);
                window.location.hash = `#/stats?id=${id}`;
            });
        });
    });
}
