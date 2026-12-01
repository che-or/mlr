// Simple box scores: single-game counting stats plus season-to-date (through this game) stats.
//   #/box-scores?league=mlr&season=S12            list of games
//   #/box-scores?league=mlr&season=S12&game=12001  one game
// Data comes from scripts/generate_box_scores.py; the order of the stat arrays matches
// BATTING_COLS / PITCHING_COLS there (pitching IP is stored as outs).
import { loadBoxScoreIndex, loadBoxScores } from '../data.js';
import { getTeamName, getLogoPair, getFranchiseKey, makeLogoImg, playerLink, formatStat } from '../utils.js';

const LEAGUES = {
    mlr: 'MLR', mlr_playoff: 'MLR Playoffs', milr: 'MiLR', milr_playoff: 'MiLR Playoffs',
    fcb: 'FCB', gib: 'GIB', eco: 'ECO', npr: 'NPR', llr: 'LLR', wbc: 'WBC',
};
const BATTING_COLS = ['AB', 'R', 'H', 'RBI', 'BB', 'K'];
const PITCHING_COLS = ['H', 'R', 'ER', 'BB', 'K', 'HR'];
const ROUND_NAMES = { WC: 'Wild Card', DS: 'Division Series', CS: 'Championship Series', PC: 'Paper Cup' };

const ENDINGS = { derby: 'Decided by derby', forfeit: 'Forfeit' };

let renderCount = 0; // drops the result of a slow load if the user has navigated on

const seasonOrder = s => parseInt(s.slice(1)) + (s.endsWith('B') ? 0.2 : s.endsWith('A') ? 0.1 : 0);
const ipString = outs => `${Math.floor(outs / 3)}.${outs % 3}`;
const sum = (rows, i) => rows.reduce((total, r) => total + (r.s ? r.s[i] : 0), 0);

function boxHash(league, season, game) {
    return `#/box-scores?league=${league}&season=${season}` + (game ? `&game=${game}` : '');
}

function logo(league, abbr, season, cssClass = 'draft-pick-logo box-logo') {
    const isMlr = league === 'mlr' || league === 'mlr_playoff';
    const pair = getLogoPair(league, isMlr ? getFranchiseKey(abbr, season) : abbr, season);
    return pair && pair.dark ? makeLogoImg(pair.dark, pair.light, cssClass) : '';
}

function sessionLabel(game) {
    if (game.round) return ROUND_NAMES[game.round] || `Session ${game.round}`;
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
            <span>${logo(league, side.team, season)}${getTeamName(league, side.team, season)}</span>
            <span>${side.r}</span>
        </span>`;
    };
    const ending = game.ending ? `<span class="box-ending">${ENDINGS[game.ending]}</span>` : '';
    return `<a class="box-card" href="${boxHash(league, season, game.id)}">
        ${line(game.away, 'away')}${line(game.home, 'home')}${ending}
    </a>`;
}

function gameList(league, season, games) {
    if (!games.length) return '<p>No box scores for this season.</p>';
    const sessions = new Map();
    for (const g of games) {
        if (!sessions.has(g.session)) sessions.set(g.session, []);
        sessions.get(g.session).push(g);
    }
    return [...sessions.values()].map(list => `
        <h3 class="box-session">${sessionLabel(list[0])}</h3>
        <div class="box-card-grid">${list.map(g => gameCard(league, season, g)).join('')}</div>
    `).join('');
}

// Previous / next buttons through one team's games this season (games are already in session order).
function teamNav(league, season, games, game, abbr) {
    const own = games.filter(g => g.away.team === abbr || g.home.team === abbr);
    const at = own.indexOf(game);
    const button = (g, text, which) => g
        ? `<a class="box-button" href="${boxHash(league, season, g.id)}" title="${sessionLabel(g)}"
            aria-label="${which} ${abbr} game">${text}</a>`
        : `<span class="box-button box-disabled">${text}</span>`;
    return `<div class="box-team-nav">
        ${button(own[at - 1], '&larr; Previous', 'Previous')}
        ${button(own[at + 1], 'Next &rarr;', 'Next')}
    </div>`;
}

// ── One game ────────────────────────────────────────────────────────────────

function lineScore(league, season, game) {
    const innings = game.away.line.length;
    const heads = Array.from({ length: innings }, (_, i) => `<th>${i + 1}</th>`).join('');
    const row = side => `<tr>
        <td class="box-name">${logo(league, side.team, season)}${side.team}</td>
        ${side.line.map(r => `<td>${r === null ? 'X' : r}</td>`).join('')}
        <td class="box-total">${side.r}</td><td class="box-total">${side.h}</td>
    </tr>`;
    return `<div class="stats-table-container">
        <table class="stats-table box-line">
            <thead><tr><th class="box-name"></th>${heads}<th class="box-total">R</th><th class="box-total">H</th></tr></thead>
            <tbody>${row(game.away)}${row(game.home)}</tbody>
        </table>
    </div>`;
}

// Winning, losing and saving pitchers with their season records; empty until a game has decisions.
function decisions(game) {
    const pitchers = [...game.away.pitching, ...game.home.pitching];
    const items = [['W', 'W'], ['L', 'L'], ['SV', 'S']].map(([dec, label]) => {
        const p = pitchers.find(x => x.dec === dec);
        return p ? `<span><strong>${label}:</strong> ${playerLink(p.id)} (${p.rec})</span>` : '';
    }).join('');
    return items ? `<div class="box-decisions">${items}</div>` : '';
}

// Final score, one half per team, with the team's season record after this game.
function scoreboard(league, season, games, game) {
    const winner = winnerOf(game);
    const half = key => {
        const side = game[key];
        const lost = winner && key !== winner;
        return `<div class="box-score-side${lost ? ' box-lost' : ''}">
            ${logo(league, side.team, season, 'box-big-logo')}
            <span class="box-score-runs">${side.r}</span>
            ${side.record ? `<span class="box-record">(${side.record})</span>` : ''}
            ${teamNav(league, season, games, game, side.team)}
        </div>`;
    };
    return `<div class="box-scoreboard">${half('away')}${half('home')}</div>`;
}

const noteLine = (label, text) => `<div><strong>${label}:</strong> ${text}</div>`;

// The lines under a batting table, in display order. Season notes name who did it in this game, how often if
// more than once, and the season total: "HR: Smith 2 (14)". The rest cover this game only. SB and CS come last.
function battingNotes(side) {
    const players = (label, count, total) => {
        const who = side.batting.filter(p => count(p)).map(p => {
            const n = count(p);
            return `${playerLink(p.id)}${n > 1 ? ` ${n}` : ''}${total ? ` (${total(p)})` : ''}`;
        });
        return who.length ? noteLine(label, who.join('; ')) : '';
    };
    const season = stat => players(stat, p => p.n?.[stat]?.[0], p => p.n[stat][1]);
    return `<div class="box-notes">
        ${season('2B')}
        ${season('3B')}
        ${season('HR')}
        ${season('IBB')}
        ${players('TB', p => p.tb)}
        ${season('GIDP')}
        ${season('RBI')}
        ${players('2-out RBI', p => p.rbi2)}
        ${noteLine('Team LOB', side.lob)}
        ${noteLine('With RISP', `${side.risp[0]} for ${side.risp[1]}`)}
        ${season('SB')}
        ${season('CS')}
    </div>`;
}

function battingTable(side) {
    const rows = side.batting.map(p => {
        const entered = p.inn ? ` title="Changes: ${p.inn}"` : '';
        const cells = BATTING_COLS.map((_, i) => `<td>${p.s ? p.s[i] : ''}</td>`).join('');
        const rates = p.s ? [formatStat('BA', p.ba), formatStat('OPS', p.ops)] : ['', ''];
        return `<tr>
            <td class="box-name${p.sub ? ' box-sub' : ''}">${playerLink(p.id)} <span class="box-pos"${entered}>${p.pos}</span></td>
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
    </div>`;
}

function gameView(league, season, games, gameId) {
    const game = games.find(g => g.id === gameId);
    if (!game) return `<p>Game not found. <a href="${boxHash(league, season)}">See all games</a></p>`;
    const team = key => `<section class="box-panel-${key}">
        <h3 class="box-team-name">${getTeamName(league, game[key].team, season)}</h3>
        ${battingTable(game[key])}
        ${pitchingTable(game[key])}
        ${pitchingNotes(game[key])}
    </section>`;
    // shown only on narrow screens, where one team's tables are visible at a time
    const tab = key => `<button type="button" class="box-tab${key === 'away' ? ' active' : ''}" data-side="${key}"
        aria-pressed="${key === 'away'}">${game[key].team}</button>`;

    let ending = '';
    if (game.ending) {
        const winner = getTeamName(league, game[game.winner].team, season);
        ending = `<p class="box-ending">${game.ending === 'derby'
            ? `Decided by derby: ${winner} won`
            : `Forfeit: ${winner} awarded the win. Score and stats are as logged.`}</p>`;
    }

    return `
        <div class="box-all-games"><a href="${boxHash(league, season)}">All games</a></div>
        <p class="box-meta">${LEAGUES[league]} ${season} &middot; ${sessionLabel(game)}</p>
        ${ending}
        ${scoreboard(league, season, games, game)}
        ${lineScore(league, season, game)}
        ${decisions(game)}
        <div class="box-tabs">${tab('away')}${tab('home')}</div>
        <div class="box-teams box-panels" data-show="away">${team('away')}${team('home')}</div>`;
}

// ── Entry point ─────────────────────────────────────────────────────────────

export async function renderBoxScores() {
    const container = document.getElementById('box-scores-view');
    const thisRender = ++renderCount;
    const params = new URL('http://x/' + window.location.hash.slice(1)).searchParams;
    container.innerHTML = '<p>Loading...</p>';

    let index, league, seasons, entry, games;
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
        const gameId = parseInt(params.get('game'));
        container.innerHTML = `
            <h2 class="section-title">Box Scores</h2>
            <div class="controls">
                <span class="control-item">
                    <label for="box-league-select">League:</label>
                    <select id="box-league-select">${available.map(l => option(l, LEAGUES[l], l === league)).join('')}</select>
                </span>
                <span class="control-item">
                    <label for="box-season-select">Season:</label>
                    <select id="box-season-select">${seasons.map(e => option(e.season, e.season, e === entry)).join('')}</select>
                </span>
            </div>
            <div class="box-content">
                ${isNaN(gameId) ? gameList(league, entry.season, games) : gameView(league, entry.season, games, gameId)}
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

    container.querySelector('#box-league-select').addEventListener('change', e => {
        window.location.hash = `#/box-scores?league=${e.target.value}`;
    });
    container.querySelector('#box-season-select').addEventListener('change', e => {
        window.location.hash = boxHash(league, e.target.value);
    });
}
