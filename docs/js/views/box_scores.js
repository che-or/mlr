// Simple box scores: single-game counting stats plus season-to-date (through this game) stats.
//   #/scores?league=mlr&season=S12&session=3        list of one session's games (latest session if omitted, or
//                                                  session=first for the earliest)
//   #/scores?league=mlr&season=S12&game=12001      one game
// Data comes from scripts/generate_box_scores.py; the order of the stat arrays matches
// BATTING_COLS / PITCHING_COLS there (pitching IP is stored as outs).
import { loadBoxScoreIndex, loadBoxScores } from '../data.js';
import { getTeamName, getFranchiseKey, getSessionAlias, getGameLogoPair, makeLogoImg, playerLink, formatStat } from '../utils.js';

const LEAGUES = {
    mlr: 'MLR', mlr_playoff: 'MLR Playoffs', milr: 'MiLR', milr_playoff: 'MiLR Playoffs',
    fcb: 'FCB', gib: 'GIB', eco: 'ECO', npr: 'NPR', llr: 'LLR', wbc: 'WBC',
};
const BATTING_COLS = ['AB', 'R', 'H', 'RBI', 'BB', 'K'];
const PITCHING_COLS = ['H', 'R', 'ER', 'BB', 'K', 'HR'];
const PARK_FACTORS = ['HR', '3B', '2B', '1B', 'BB'];
const ROUND_NAMES = { WC: 'Wild Card', DS: 'Division Series', CS: 'Championship Series', PC: 'Paper Cup' };
const MILR_ROUND_NAMES = { ...ROUND_NAMES, PC: 'Styrofoam Cup' };  // the MiLR championship

const ENDINGS = { derby: 'Decided by HR Derby', forfeit: 'Forfeit' };

let renderCount = 0; // drops the result of a slow load if the user has navigated on

const seasonOrder = s => parseInt(s.slice(1)) + (s.endsWith('B') ? 0.2 : s.endsWith('A') ? 0.1 : 0);
const ipString = outs => `${Math.floor(outs / 3)}.${outs % 3}`;
const sum = (rows, i) => rows.reduce((total, r) => total + (r.s ? r.s[i] : 0), 0);

function boxHash(league, season, game, session) {
    return `#/scores?league=${league}&season=${season}` + (game ? `&game=${game}` : '') + (session ? `&session=${session}` : '');
}

// The abbreviation and full name to show for a team in this game (some teams played early sessions under another name).
const shownAbbr = (league, season, game, abbr) => getSessionAlias(league, season, game.session, abbr)?.abbr ?? abbr;
const shownName = (league, season, game, abbr) =>
    getSessionAlias(league, season, game.session, abbr)?.name ?? getTeamName(league, abbr, season);

function logo(league, abbr, season, game, cssClass = 'draft-pick-logo box-logo') {
    const pair = getGameLogoPair(league, abbr, season, game.session);
    return pair && pair.dark ? makeLogoImg(pair.dark, pair.light, cssClass) : '';
}

function sessionLabel(league, game) {
    if (game.round) return (league.startsWith('milr') ? MILR_ROUND_NAMES : ROUND_NAMES)[game.round] || `Session ${game.round}`;
    return `Session ${game.session}`;
}

// 'away', 'home' or null. Derby and forfeit games carry their winner: the logged score doesn't show it.
function winnerOf(game) {
    if (game.winner) return game.winner;
    if (game.away.r === game.home.r) return null;
    return game.away.r > game.home.r ? 'away' : 'home';
}

// ── Game list ───────────────────────────────────────────────────────────────

function gameCard(league, season, game) {
    const winner = winnerOf(game);
    const line = (side, key) => {
        const won = key === winner;
        return `<span class="box-card-team${won ? ' box-winner' : ''}">
            <span>${logo(league, side.team, season, game)}${shownName(league, season, game, side.team)}</span>
            <span>${side.r}</span>
        </span>`;
    };
    const ending = game.ending ? `<span class="box-ending">${ENDINGS[game.ending]}</span>` : '';
    return `<a class="box-card" href="${boxHash(league, season, game.id)}">
        ${line(game.away, 'away')}${line(game.home, 'home')}${ending}
    </a>`;
}

// Games grouped by session, in session order: Map of session number -> games.
function bySession(games) {
    const sessions = new Map();
    for (const g of games) {
        if (!sessions.has(g.session)) sessions.set(g.session, []);
        sessions.get(g.session).push(g);
    }
    return new Map([...sessions].sort((a, b) => a[0] - b[0]));
}

function gameList(league, season, list) {
    if (!list?.length) return '<p>No scores for this season.</p>';
    return `<div class="box-card-grid">${list.map(g => gameCard(league, season, g)).join('')}</div>`;
}

// A team's identity across seasons: franchises keep one key while MLR abbreviations change.
const teamKey = (league, abbr, season) => league.startsWith('mlr') ? getFranchiseKey(abbr, season) : abbr;

// The team's page in the team stats section, around `inner`. That page takes the season's own abbreviation and finds
// the franchise itself (passing the franchise key would land on whichever team used that abbreviation that season).
// Playoff leagues link to the base league's page.
export function teamLink(league, abbr, season, inner) {
    const base = league.replace('_playoff', '');
    const lg = base === 'mlr' ? '' : `&league=${base}`;
    return `<a class="box-team-link" href="#/team-stats?season=${season}&team=${encodeURIComponent(abbr)}${lg}">${inner}</a>`;
}

const ownGames = (league, season, games, abbr) => {
    const key = teamKey(league, abbr, season);
    return games.filter(g => [g.away.team, g.home.team].some(t => teamKey(league, t, season) === key));
};

// The team's game before (dir -1) or after (dir +1) this one when it is in an adjacent season: walks along
// `chain` (seasons in the order played) to the first season the team played in. Gives {league, season, game}.
async function adjacentGame(chain, at, league, season, abbr, dir) {
    const key = teamKey(league, abbr, season);
    for (let i = at + dir, tries = 0; chain[i] && tries < 3; i += dir, tries++) {
        const e = chain[i];
        const own = (await loadBoxScores(e.league, e.season, e.hash))
            .filter(g => [g.away.team, g.home.team].some(t => teamKey(e.league, t, e.season) === key));
        if (own.length) return { league: e.league, season: e.season, game: own[dir < 0 ? own.length - 1 : 0] };
    }
    return null;
}

// Previous / next buttons through one team's games (games are already in session order). At the ends of the
// season they carry on into the adjacent season, if `links` found a game there.
function teamNav(league, season, games, game, abbr, links) {
    const own = ownGames(league, season, games, abbr);
    const at = own.indexOf(game);
    const target = (g, link) => g ? { league, season, game: g } : link;
    const button = (t, text, which) => t
        ? `<a class="box-button" href="${boxHash(t.league, t.season, t.game.id)}" title="${sessionLabel(t.league, t.game)}"
            aria-label="${which} ${shownAbbr(league, season, game, abbr)} game">${text}</a>`
        : `<span class="box-button box-disabled">${text}</span>`;
    return `<div class="box-team-nav">
        ${button(target(own[at - 1], links?.prev), '&larr; Previous', 'Previous')}
        ${button(target(own[at + 1], links?.next), 'Next &rarr;', 'Next')}
    </div>`;
}

// ── One game ────────────────────────────────────────────────────────────────

function lineScore(league, season, game) {
    const innings = game.away.line.length;
    const heads = Array.from({ length: innings }, (_, i) => `<th>${i + 1}</th>`).join('');
    const hasErrors = game.away.e !== undefined && game.home.e !== undefined;  // only leagues that log errors
    const row = side => `<tr>
        <td class="box-name">${teamLink(league, side.team, season, `${logo(league, side.team, season, game)}${shownAbbr(league, season, game, side.team)}`)}</td>
        ${side.line.map(r => `<td>${r === null ? 'X' : r}</td>`).join('')}
        <td class="box-total box-total-start">${side.r}</td><td class="box-total">${side.h}</td>${hasErrors ? `<td class="box-total">${side.e}</td>` : ''}
    </tr>`;
    return `<div class="stats-table-container">
        <table class="stats-table box-line">
            <thead><tr><th class="box-name"></th>${heads}<th class="box-total box-total-start">R</th><th class="box-total">H</th>${hasErrors ? '<th class="box-total">E</th>' : ''}</tr></thead>
            <tbody>${row(game.away)}${row(game.home)}</tbody>
        </table>
    </div>`;
}

// The game thread link(s), each opening in a new tab; a game split across threads gets one link per part.
function redditLinks(urls) {
    if (!urls?.length) return '';
    const link = (url, i) => `<a href="${url}" target="_blank" rel="noopener">View on Reddit${urls.length > 1 ? ` (Part ${i + 1})` : ''}</a>`;
    return urls.map((url, i) => ` &middot; ${link(url, i)}`).join('');
}

// Winning, losing and saving pitchers with their season records; empty until a game has decisions.
function decisions(game) {
    const pitchers = [...game.away.pitching, ...game.home.pitching];
    const items = [['W', 'W'], ['L', 'L'], ['SV', 'SV']].map(([dec, label]) => {
        const p = pitchers.find(x => x.dec === dec);
        return p ? `<span><strong>${label}:</strong> ${playerLink(p.id)} (${p.rec})</span>` : '';
    }).join('');
    return items ? `<div class="box-decisions">${items}</div>` : '';
}

// Final score, one half per team, with the team's season record after this game.
function scoreboard(league, season, games, game, links) {
    const winner = winnerOf(game);
    const half = key => {
        const side = game[key];
        const lost = winner && key !== winner;
        return `<div class="box-score-side${lost ? ' box-lost' : ''}">
            ${teamLink(league, side.team, season, logo(league, side.team, season, game, 'box-big-logo') || `<span class="box-big-name">${shownAbbr(league, season, game, side.team)}</span>`)}
            <span class="box-score-runs">${side.r}</span>
            ${side.record ? `<span class="box-record">(${side.record})</span>` : ''}
            ${teamNav(league, season, games, game, side.team, links?.[key])}
        </div>`;
    };
    return `<div class="box-scoreboard">${half('away')}${half('home')}</div>`;
}

// A player on several lineup rows (two slots, a slot twice, or both teams) is listed once in the notes,
// with this game's counts added together; the season totals are the same on every row.
function mergeRows(batting) {
    const byId = new Map();
    for (const p of batting) {
        const have = byId.get(p.id);
        if (!have) { byId.set(p.id, structuredClone(p)); continue; }
        for (const k of ['tb', 'rbi2']) if (p[k]) have[k] = (have[k] || 0) + p[k];
        if (p.d0) have.d0 = [...(have.d0 || []), ...p.d0];
        for (const [stat, [today, total]] of Object.entries(p.n || {})) {
            have.n = have.n || {};
            have.n[stat] = [(have.n[stat]?.[0] || 0) + today, total];
        }
    }
    return [...byId.values()];
}

const noteLine = (label, text) => `<div><strong>${label}:</strong> ${text}</div>`;

// Notes listing each play as (inning, opponent): "Smith (T3, Jones)", or with several: "Smith 2 (T3, Jones, B5, Brown)".
function diffs(label, players, plays) {
    const who = players.filter(p => plays(p)).map(p =>
        `${playerLink(p.id)}${plays(p).length > 1 ? ` ${plays(p).length}` : ''} (${plays(p).map(([inn, id]) => `${inn}, ${playerLink(id)}`).join(', ')})`);
    return who.length ? noteLine(label, who.join('; ')) : '';
}

// The lines under a batting table, in display order. Season notes name who did it in this game, how often if
// more than once, and the season total: "HR: Smith 2 (14)". The rest cover this game only. SB and CS come last.
function battingNotes(side) {
    const batters = mergeRows(side.batting);
    const players = (label, count, total) => {
        const who = batters.filter(p => count(p)).map(p => {
            const n = count(p);
            return `${playerLink(p.id)}${n > 1 ? ` ${n}` : ''}${total ? ` (${total(p)})` : ''}`;
        });
        return who.length ? noteLine(label, who.join('; ')) : '';
    };
    const season = stat => players(stat, p => p.n?.[stat]?.[0], p => p.n[stat][1]);
    const entries = (side.subs || []).map(s => `<div>${s.mark}-${s.kind === 'H' ? 'Pinch hit' : 'Pinch ran'} for ${playerLink(s.for)}${s.inn ? ` in ${s.inn}` : ''}</div>`);
    return `<div class="box-notes">
        ${entries.length ? `<div class="box-subnotes">${entries.join('')}</div>` : ''}
        ${season('2B')}
        ${season('3B')}
        ${season('HR')}
        ${season('IBB')}
        ${players('TB', p => p.tb)}
        ${season('GIDP')}
        ${season('GITP')}
        ${season('RBI')}
        ${players('2-out RBI', p => p.rbi2)}
        ${noteLine('Team LOB', side.lob)}
        ${noteLine('With RISP', `${side.risp[0]} for ${side.risp[1]}`)}
        ${season('SB')}
        ${season('CS')}
        ${diffs('0-Diffs', batters, p => p.d0)}
        ${season('Auto K')}
    </div>`;
}

function battingTable(side) {
    const rows = side.batting.map(p => {
        const entered = p.inn ? ` title="Changes: ${p.inn}"` : '';
        const cells = BATTING_COLS.map((_, i) => `<td>${p.s ? p.s[i] : ''}</td>`).join('');
        const rates = p.s ? [formatStat('BA', p.ba), formatStat('OPS', p.ops)] : ['', ''];
        return `<tr>
            <td class="box-name${p.sub ? ' box-sub' : ''}">${p.mark ? `${p.mark}-` : ''}${playerLink(p.id)} <span class="box-pos"${entered}>${p.pos}</span></td>
            ${cells}
            ${rates.map(v => `<td class="box-rate">${v}</td>`).join('')}
        </tr>`;
    }).join('');
    const totals = BATTING_COLS.map((name, i) => {
        // runs come from the line score: a team can have runs no batter is credited with
        return `<td>${name === 'R' ? side.r : sum(side.batting, i)}</td>`;
    }).join('');
    return `<div class="stats-table-container">
        <table class="stats-table box-table">
            <thead><tr>
                <th class="box-name">Batting</th>${BATTING_COLS.map(c => `<th>${c}</th>`).join('')}
                <th class="box-rate">BA</th><th class="box-rate">OPS</th>
            </tr></thead>
            <tbody>${rows}<tr class="box-totals"><td class="box-name">Totals</td>${totals}<td></td><td></td></tr></tbody>
        </table>
    </div>
    ${battingNotes(side)}`;
}

function pitchingTable(side) {
    const rows = side.pitching.map(p => `<tr>
        <td class="box-name">${playerLink(p.id)}${p.dec ? ` <span class="box-dec">(${p.dec}, ${p.rec})</span>` : ''}</td>
        <td>${ipString(p.outs)}</td>
        ${p.s.map(v => `<td>${v}</td>`).join('')}
        <td class="box-rate">${formatStat('ERA', p.era)}</td>
    </tr>`).join('');
    const outs = side.pitching.reduce((total, p) => total + p.outs, 0);
    return `<div class="stats-table-container">
        <table class="stats-table box-table">
            <thead><tr><th class="box-name">Pitching</th><th>IP</th>${PITCHING_COLS.map(c => `<th>${c}</th>`).join('')}<th class="box-rate">ERA</th></tr></thead>
            <tbody>${rows}<tr class="box-totals">
                <td class="box-name">Totals</td><td>${ipString(outs)}</td>
                ${PITCHING_COLS.map((_, i) => `<td>${sum(side.pitching, i)}</td>`).join('')}<td></td>
            </tr></tbody>
        </table>
    </div>`;
}

// The lines under a pitching table, all for this game only.
function pitchingNotes(side) {
    const list = (label, pitchers, value) => pitchers.length
        ? noteLine(label, pitchers.map(p => `${playerLink(p.id)} ${value(p)}`).join('; '))
        : '';
    return `<div class="box-notes">
        ${list('Groundouts-flyouts', side.pitching, p => p.gofo.join('-'))}
        ${list('Batters faced', side.pitching, p => p.bf)}
        ${list('Inherited runners-scored', side.pitching.filter(p => p.ir), p => p.ir.join('-'))}
        ${diffs('500-Diffs', side.pitching, p => p.d500)}
        ${list('Auto BB', side.pitching.filter(p => p.n?.['Auto BB']), p => {
            const [today, total] = p.n['Auto BB'];
            return `${today > 1 ? `${today} ` : ''}(${total})`;
        })}
    </div>`;
}

// Details about the game itself, at the foot of the box score; only the fields that are known are listed.
function gameInfo(game) {
    const { date, park } = game.info || {};
    // the date has no time of day, so read and format it in one zone to keep it from shifting a day
    const lines = [
        date && noteLine('Date', new Date(`${date}T00:00:00Z`)
            .toLocaleDateString('en-US', { timeZone: 'UTC', year: 'numeric', month: 'long', day: 'numeric' })),
        park && noteLine('Park', `${park.name} (${park.factors.map((f, i) => `${PARK_FACTORS[i]}: ${f.toFixed(3)}`).join(', ')})`),
    ].filter(Boolean).join('');
    return lines ? `<div class="box-notes box-info">${lines}</div>` : '';
}

function gameView(league, season, games, gameId, links) {
    const game = games.find(g => g.id === gameId);
    if (!game) return `<p>Game not found. <a href="${boxHash(league, season)}">See all games</a></p>`;
    const team = key => `<section class="box-panel-${key}">
        <h3 class="box-team-name">${teamLink(league, game[key].team, season, shownName(league, season, game, game[key].team))}</h3>
        ${battingTable(game[key])}
        ${pitchingTable(game[key])}
        ${pitchingNotes(game[key])}
    </section>`;
    // shown only on narrow screens, where one team's tables are visible at a time
    const tab = key => `<button type="button" class="box-tab${key === 'away' ? ' active' : ''}" data-side="${key}"
        aria-pressed="${key === 'away'}">${shownAbbr(league, season, game, game[key].team)}</button>`;

    let ending = '';
    if (game.ending) {
        const winner = shownName(league, season, game, game[game.winner].team);
        ending = `<p class="box-ending">${game.ending === 'derby'
            ? `Decided by HR Derby: ${winner} won`
            : `Forfeit: ${winner} awarded the win. Score and stats are as logged.`}</p>`;
    }

    return `
        <div class="box-all-games"><a href="${boxHash(league, season, null, game.session)}">All games</a></div>
        <p class="box-meta">${LEAGUES[league]} ${season} &middot; ${sessionLabel(league, game)}${redditLinks(game.reddit)}</p>
        ${ending}
        ${scoreboard(league, season, games, game, links)}
        ${lineScore(league, season, game)}
        ${decisions(game)}
        <div class="box-tabs">${tab('away')}${tab('home')}</div>
        <div class="box-teams box-panels" data-show="away">${team('away')}${team('home')}</div>
        ${gameInfo(game)}`;
}

// ── Entry point ─────────────────────────────────────────────────────────────

export async function renderBoxScores() {
    const container = document.getElementById('box-scores-view');
    const thisRender = ++renderCount;
    const params = new URL('http://x/' + window.location.hash.slice(1)).searchParams;
    container.innerHTML = '<p>Loading...</p>';

    let index, league, seasons, entry, games, session, gameId;
    try {
        index = await loadBoxScoreIndex();
        const available = Object.keys(LEAGUES).filter(l => index.seasons.some(e => e.league === l && e.games));
        league = available.includes(params.get('league')) ? params.get('league') : available[0];
        seasons = index.seasons.filter(e => e.league === league && e.games)
            .sort((a, b) => seasonOrder(b.season) - seasonOrder(a.season));
        entry = seasons.find(e => e.season === params.get('season')) || seasons[0];
        games = await loadBoxScores(league, entry.season, entry.hash);

        if (thisRender !== renderCount) return;

        const option = (value, label, selected) => `<option value="${value}"${selected ? ' selected' : ''}>${label}</option>`;
        gameId = parseInt(params.get('game'));
        const sessions = bySession(games);
        const keys = [...sessions.keys()];
        const requested = parseInt(params.get('session'));
        // Past either end of a season the buttons carry on into the adjacent one: its last session going back (the
        // default), its first going forward. For MLR and MiLR the regular season and its playoffs are one chain,
        // in the order played, so the buttons hop between them.
        const base = league.replace('_playoff', '');
        const chain = index.seasons
            .filter(e => e.games && (e.league === base || (['mlr', 'milr'].includes(base) && e.league === `${base}_playoff`)))
            .sort((a, b) => seasonOrder(a.season) - seasonOrder(b.season) || (a.league === base ? 0 : 1) - (b.league === base ? 0 : 1));
        const chainAt = chain.indexOf(entry);
        const sessionButton = (target, other, otherSession, text, which) => {
            const href = target !== undefined ? boxHash(league, entry.season, null, target)
                : other ? boxHash(other.league, other.season, null, otherSession) : null;
            return href
                ? `<a class="box-button" href="${href}" aria-label="${which} session">${text}</a>`
                : `<span class="box-button box-disabled">${text}</span>`;
        };
        session = keys.includes(requested) ? requested
            : params.get('session') === 'first' ? keys[0] : keys[keys.length - 1]; // the latest by default
        const at = keys.indexOf(session);

        // team buttons at the ends of the season need the adjacent seasons' games
        let links;
        const shown = games.find(g => g.id === gameId);
        if (shown) {
            links = {};
            for (const key of ['away', 'home']) {
                const abbr = shown[key].team;
                const own = ownGames(league, entry.season, games, abbr);
                const here = own.indexOf(shown);
                links[key] = {
                    prev: here > 0 ? null : await adjacentGame(chain, chainAt, league, entry.season, abbr, -1),
                    next: here < own.length - 1 ? null : await adjacentGame(chain, chainAt, league, entry.season, abbr, 1),
                };
            }
        }
        if (thisRender !== renderCount) return;
        container.innerHTML = `
            <h2 class="section-title">Scores</h2>
            <div class="controls">
                <span class="control-item">
                    <label for="box-league-select">League:</label>
                    <select id="box-league-select">${available.map(l => option(l, LEAGUES[l], l === league)).join('')}</select>
                </span>
                <span class="control-item">
                    <label for="box-season-select">Season:</label>
                    <select id="box-season-select">${seasons.map(e => option(e.season, e.season, e === entry)).join('')}</select>
                </span>
                ${isNaN(gameId) && keys.length ? `<span class="control-item box-session-control">
                    <label for="box-session-select">Session:</label>
                    ${sessionButton(keys[at - 1], chain[chainAt - 1], null, '&larr; Previous', 'Previous')}
                    <select id="box-session-select">${keys.map(k => option(k, sessionLabel(league, sessions.get(k)[0]), k === session)).join('')}</select>
                    ${sessionButton(keys[at + 1], chain[chainAt + 1], 'first', 'Next &rarr;', 'Next')}
                </span>` : ''}
            </div>
            <div class="box-content">
                ${isNaN(gameId) ? gameList(league, entry.season, sessions.get(session)) : gameView(league, entry.season, games, gameId, links)}
            </div>`;
    } catch (err) {
        console.error('Failed to load box scores:', err);
        if (thisRender === renderCount) container.innerHTML = '<p>Failed to load box scores.</p>';
        return;
    }

    const tabs = container.querySelectorAll('.box-tab');
    tabs.forEach(tab => tab.addEventListener('click', () => {
        container.querySelector('.box-panels').dataset.show = tab.dataset.side;
        tabs.forEach(t => {
            t.classList.toggle('active', t === tab);
            t.setAttribute('aria-pressed', t === tab);
        });
    }));

    // Another league keeps the season being viewed, and the session too when that league has it. (Playoff sessions
    // are not the same thing as regular season ones, so they are not carried across.) Otherwise it opens at its
    // newest season, as before.
    container.querySelector('#box-league-select').addEventListener('change', async e => {
        const target = e.target.value;
        const same = index.seasons.find(s => s.league === target && s.games && s.season === entry.season);
        if (!same) {
            window.location.hash = `#/scores?league=${target}`;
            return;
        }
        let keep = null;
        if (isNaN(gameId) && target.endsWith('_playoff') === league.endsWith('_playoff')) {
            try {
                if ((await loadBoxScores(target, same.season, same.hash)).some(g => g.session === session)) keep = session;
            } catch (err) { /* not loadable: fall back to the season's default session */ }
        }
        window.location.hash = boxHash(target, same.season, null, keep ?? (same.active ? null : 'first'));
    });
    // A finished season opens at its first session; the one being played opens at the latest (the default)
    container.querySelector('#box-season-select').addEventListener('change', e => {
        const chosen = seasons.find(s => s.season === e.target.value);
        window.location.hash = boxHash(league, e.target.value, null, chosen?.active ? null : 'first');
    });
    container.querySelector('#box-session-select')?.addEventListener('change', e => {
        window.location.hash = boxHash(league, entry.season, null, e.target.value);
    });
}
