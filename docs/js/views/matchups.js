// Batter vs pitcher
//   #/matchups?batter=ID&pitcher=ID&league=all    every plate appearance and steal attempt between the two
//   #/matchups?batter=ID  (or ?pitcher=ID)        everyone that player has faced
import { getPlayerById, displayName, loadMatchupIndex, loadMatchups, loadBoxScoreIndex } from '../data.js';
import { formatStat, suppressRateStat, baseStateIcon, getSeasonSort, getSessionAlias, getGameLogoPair, makeLogoImg } from '../utils.js';
import { teamLink } from './box_scores.js';
import { playerSearch, cardLogo, teamAbbrMark } from '../player_search.js';
import { LEAGUE_LABELS, STAT_DESCRIPTIONS } from '../constants.js';

const LEAGUES = ['mlr', 'mlr_playoff', 'milr', 'milr_playoff', 'fcb', 'gib', 'eco', 'npr', 'llr', 'wbc'];
const ROLES = ['batter', 'pitcher'];
const ROLE_LABELS = { batter: 'Batter', pitcher: 'Pitcher' };
const OTHER = { batter: 'pitcher', pitcher: 'batter' };
const COLORS = { batter: 0, pitcher: 1 };  // the comparison's first two player colors: orange and gold

// Fields of a play (scripts/generate_matchups.py)
const [GAME, SESSION, INNING, OUTS, OBC, BATTER, PITCHER, DIFF, RESULT, RBI, BAT_TEAM, PIT_TEAM] = [...Array(12).keys()];
const PLAYER_FIELD = { batter: BATTER, pitcher: PITCHER };

const HITS = { '1B': 1, 'BUNT 1B': 1, '2B': 2, '3B': 3, HR: 4 };
const WALKS = new Set(['BB', 'IBB', 'AUTO BB']);
const STRIKEOUTS = new Set(['K', 'AUTO K', 'BUNT K']);

const LINE_STATS = ['PA', 'AB', 'H', '2B', '3B', 'HR', 'RBI', 'BB', 'SO', 'SB', 'CS', 'BA', 'OBP', 'SLG', 'OPS', 'Avg Diff'];
const RATES = new Set(['BA', 'OBP', 'SLG', 'OPS']);

// Words in a result are written as in the site's stat names ('Auto K'); the abbreviations stay in capitals
const RESULT_WORDS = { AUTO: 'Auto', BUNT: 'Bunt', SAC: 'Sac' };
// Steal attempts are named as on the leaderboards, where a multisteal counts toward its base
const STEAL_TEXT = {
    'STEAL 2B': 'SB 2B', 'STEAL 3B': 'SB 3B', 'STEAL HOME': 'SB Home', 'MSTEAL 3B': 'SB 3B', 'MSTEAL HOME': 'SB Home',
    'CS 2B': 'CS 2B', 'CS 3B': 'CS 3B', 'CS HOME': 'CS Home', 'CMS 3B': 'CS 3B', 'CMS HOME': 'CS Home',
};
const resultText = code => STEAL_TEXT[code] || code.split(' ').map(word => RESULT_WORDS[word] || word).join(' ');

// ── State ────────────────────────────────────────────────────────────────────

const selected = { batter: null, pitcher: null };
let league = 'all';
let sort = { stat: 'PA', ascending: false };
let lastHash = '';
let latestRender = 0;  // a render overtaken by a newer one stops after its awaits

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ── Stats ────────────────────────────────────────────────────────────────────

// Counting and rate stats of a list of plays, by the same rules as scripts/get_hitting_stats.py
function statLine(plays) {
    const s = { PA: 0, AB: 0, H: 0, '2B': 0, '3B': 0, HR: 0, RBI: 0, BB: 0, SO: 0, SB: 0, CS: 0 };
    let tb = 0, sf = 0, diffs = 0, diffCount = 0;
    for (const { play } of plays) {
        const result = play[RESULT];
        s.RBI += play[RBI];
        // Avg Diff takes in steal attempts, as the season stats do
        if (play[DIFF] !== null) { diffs += play[DIFF]; diffCount++; }
        // Steal attempts are not plate appearances; the batter on them is the runner
        const steal = STEAL_TEXT[result];
        if (steal) { s[steal.slice(0, 2)]++; continue; }
        const bases = HITS[result] || 0;
        s.PA++;
        if (bases) s.H++;
        if (bases > 1) s[result]++;
        tb += bases;
        if (WALKS.has(result)) s.BB++;
        else if (result === 'SF') sf++;
        else if (result !== 'BUNT SAC') s.AB++;
        if (STRIKEOUTS.has(result)) s.SO++;
    }
    s.BA = s.AB ? s.H / s.AB : null;
    s.OBP = s.AB + s.BB + sf ? (s.H + s.BB) / (s.AB + s.BB + sf) : null;
    s.SLG = s.AB ? tb / s.AB : null;
    s.OPS = s.OBP === null ? null : s.OBP + (s.SLG || 0);
    s['Avg Diff'] = diffCount ? diffs / diffCount : null;
    return s;
}

function statText(line, stat) {
    let value = line[stat];
    if (value !== null && RATES.has(stat)) value = suppressRateStat(stat, value, line, false, false);
    return value === null ? '—' : formatStat(stat, value);
}

// ── Data ─────────────────────────────────────────────────────────────────────

// plays: every play of the chosen player or pair in the chosen leagues, newest first
// teams: role -> the latest play of that role's player, against anyone, for the card's team logo. MLR's (playoffs
// included) comes before any other league's, as on the Hall of Fame and featured cards.
async function findPlays() {
    const index = await loadMatchupIndex();
    const entries = index.seasons.filter(e => league === 'all' || e.league === league);
    const files = await Promise.all(entries.map(e => loadMatchups(e.league, e.season, e.hash)));

    const found = [];
    const teams = {};
    const rank = t => [t.league.startsWith('mlr') ? 1 : 0, t.date];
    const later = (a, b) => rank(a)[0] - rank(b)[0] || a.date.localeCompare(b.date);
    files.forEach((file, i) => {
        const { league: lg, season } = entries[i];
        file.plays.forEach((play, order) => {
            const date = file.dates[play[SESSION]] || '';
            for (const role of ROLES) {
                if (!selected[role]) continue;
                for (const [field, team] of [[BATTER, BAT_TEAM], [PITCHER, PIT_TEAM]]) {
                    if (play[field] !== selected[role]) continue;
                    const seen = { league: lg, season, date, session: play[SESSION], abbr: play[team] };
                    if (!teams[role] || later(seen, teams[role]) >= 0) teams[role] = seen;
                }
            }
            if (ROLES.some(role => selected[role] && play[PLAYER_FIELD[role]] !== selected[role])) return;
            found.push({ play, order, league: lg, season, date });
        });
    });
    // By date across leagues; within a session, the later play of the gamelog first
    found.sort((a, b) => b.date.localeCompare(a.date)
        || a.league.localeCompare(b.league)
        || getSeasonSort(b.season) - getSeasonSort(a.season)
        || b.play[SESSION] - a.play[SESSION]
        || b.order - a.order);
    return { plays: found, teams };
}

// "league_season" -> the games that have a box score. Without it the log just has no links.
async function boxScoreGames() {
    try {
        const index = await loadBoxScoreIndex();
        return new Map(index.seasons.map(e => [`${e.league}_${e.season}`, new Set(e.ids)]));
    } catch (err) {
        console.error(err);
        return new Map();
    }
}

// ── Rendering ────────────────────────────────────────────────────────────────

export function renderMatchups() {
    const container = document.getElementById('matchups-view');
    if (!container.dataset.rendered) {
        container.dataset.rendered = '1';
        buildShell(container);
    }
    readUrl();
    render();
}

function buildShell(container) {
    container.innerHTML = `
        <h2 class="section-title">Batter vs. Pitcher</h2>
        <div class="compare-toolbar">
            <span class="control-item">
                <label for="matchup-league">League</label>
                <select id="matchup-league">
                    <option value="all">All leagues</option>
                    ${LEAGUES.map(lg => `<option value="${lg}">${LEAGUE_LABELS[lg]}</option>`).join('')}
                </select>
            </span>
        </div>
        <div id="matchup-cards" class="compare-cards"></div>
        <div id="matchup-result"></div>`;

    container.querySelector('#matchup-league').addEventListener('change', e => {
        league = e.target.value;
        render();
    });
}

function choose(role, id) {
    selected[role] = id;
    sort = { stat: 'PA', ascending: false };
    render();
}

function card(role) {
    const id = selected[role];
    const el = document.createElement('div');
    el.className = `compare-card compare-color-${COLORS[role]}${selected[role] ? '' : ' compare-card-empty'}`;
    el.dataset.role = role;
    el.innerHTML = `<h4>${ROLE_LABELS[role]}</h4>`;
    if (!id) {
        el.appendChild(playerSearch(picked => choose(role, picked), `Search for a ${role}`));
        return el;
    }
    const name = displayName(id);
    el.insertAdjacentHTML('beforeend', `
        <button type="button" class="compare-remove" title="Remove" aria-label="Remove ${esc(name)}">×</button>
        <a class="compare-name" href="#/stats?id=${id}">${cardLogo('')}${esc(name)}</a>`);
    el.querySelector('.compare-remove').addEventListener('click', () => choose(role, null));
    return el;
}

// Fills in a chosen player's logo (or team abbreviation) once their plays are loaded
function showLogo(role, team) {
    const box = document.querySelector(`#matchup-cards [data-role="${role}"] .hof-player-logo-container`);
    const logo = team && getGameLogoPair(team.league, team.abbr, team.season, team.session);
    if (logo) box.innerHTML = makeLogoImg(logo.dark, logo.light, '');
    else if (team) {
        box.innerHTML = teamAbbrMark(getSessionAlias(team.league, team.season, team.session, team.abbr)?.abbr ?? team.abbr);
    } else box.innerHTML = '';
}

async function render() {
    const load = ++latestRender;
    const result = document.getElementById('matchup-result');
    document.getElementById('matchup-league').value = league;
    document.getElementById('matchup-cards').replaceChildren(...ROLES.map(card));
    writeUrl();

    if (!ROLES.some(role => selected[role])) {
        result.innerHTML = '<p class="compare-hint">Pick a batter and a pitcher to see every time they have met, '
            + 'or just one of them to see everyone they have faced.</p>';
        return;
    }
    result.innerHTML = '<p>Loading…</p>';

    let plays, teams, boxGames;
    try {
        [{ plays, teams }, boxGames] = await Promise.all([findPlays(), boxScoreGames()]);
    } catch (err) {
        console.error(err);
        if (load === latestRender) result.innerHTML = '<p>Failed to load matchup data.</p>';
        return;
    }
    if (load !== latestRender) return;

    for (const role of ROLES) {
        if (selected[role]) showLogo(role, teams[role]);
    }
    if (ROLES.every(role => selected[role])) renderPair(result, plays, boxGames);
    else renderOpponents(result, plays);
}

const where = () => league === 'all' ? '' : ` in ${LEAGUE_LABELS[league]}`;

const headCell = stat => `<th title="${esc(STAT_DESCRIPTIONS[stat] || '')}">${stat}</th>`;

const tableWrap = (cls, head, body) => `
    <div class="stats-table-container">
        <table class="stats-table ${cls}">
            <thead><tr>${head}</tr></thead>
            <tbody>${body}</tbody>
        </table>
    </div>`;

function renderPair(result, plays, boxGames) {
    if (!plays.length) {
        result.innerHTML = `<p class="compare-hint">${esc(displayName(selected.batter))} has never faced `
            + `${esc(displayName(selected.pitcher))}${where()}.</p>`;
        return;
    }
    const line = statLine(plays);
    const number = v => v === null ? '—' : v;

    // The abbreviation the team played under that session, linking to its season
    const team = (lg, season, session, abbr) =>
        teamLink(lg, abbr, season, esc(getSessionAlias(lg, season, session, abbr)?.abbr ?? abbr));

    const log = plays.map(({ play, league: lg, season }) => {
        const session = play[SESSION];
        const result = esc(resultText(play[RESULT]));
        const linked = boxGames.get(`${lg}_${season}`)?.has(play[GAME]);
        return `<tr>
            <td>${LEAGUE_LABELS[lg]}</td>
            <td>${session === null ? season : `${season}.${session}`}</td>
            <td>${team(lg, season, session, play[BAT_TEAM])}</td>
            <td>${team(lg, season, session, play[PIT_TEAM])}</td>
            <td>${esc(play[INNING])}</td>
            <td>${number(play[OUTS])}</td>
            <td>${play[OBC] === null ? '—' : baseStateIcon(play[OBC])}</td>
            <td>${number(play[DIFF])}</td>
            <td>${result}</td>
            <td>${play[RBI]}</td>
            <td>${linked ? `<a href="#/scores?league=${lg}&season=${season}&game=${play[GAME]}">Box</a>` : '—'}</td>
        </tr>`;
    }).join('');

    result.innerHTML = `
        ${tableWrap('matchup-line',
            LINE_STATS.map(headCell).join(''),
            `<tr>${LINE_STATS.map(s => `<td>${statText(line, s)}</td>`).join('')}</tr>`)}
        <h3>Play log</h3>
        ${tableWrap('matchup-log',
            ['League', 'Session', 'Batter Team', 'Pitcher Team', 'Inning', 'Outs', 'Bases', 'Diff', 'Result', 'RBI', 'Box Score']
                .map(h => `<th>${h}</th>`).join(''),
            log)}`;
}

function renderOpponents(result, plays) {
    const role = selected.batter ? 'batter' : 'pitcher';
    const other = OTHER[role];
    if (!plays.length) {
        result.innerHTML = `<p class="compare-hint">${esc(displayName(selected[role]))} has no plate appearances or steal attempts `
            + `as a ${role}${where()}.</p>`;
        return;
    }

    const byOpponent = new Map();
    for (const entry of plays) {
        const id = entry.play[PLAYER_FIELD[other]];
        if (!byOpponent.has(id)) byOpponent.set(id, []);
        byOpponent.get(id).push(entry);
    }
    const rows = [...byOpponent].map(([id, list]) => ({ id, name: displayName(id), line: statLine(list) }));

    result.innerHTML = `
        <h3>${ROLE_LABELS[other]}s faced</h3>
        <div id="matchup-opponents"></div>`;

    const table = result.querySelector('#matchup-opponents');
    const draw = () => {
        const shown = [...rows].sort((a, b) => {
            const sign = sort.ascending ? 1 : -1;
            if (sort.stat === 'name') return sign * a.name.localeCompare(b.name);
            const x = a.line[sort.stat], y = b.line[sort.stat];
            // blanks last whichever way it is sorted, then the most PA
            if (x === null || y === null) return (x === null) - (y === null);
            return sign * (x - y) || b.line.PA - a.line.PA || a.name.localeCompare(b.name);
        });
        const sortCell = (stat, label) => {
            const aria = sort.stat === stat ? ` aria-sort="${sort.ascending ? 'ascending' : 'descending'}"` : '';
            return `<th${aria} title="${esc(STAT_DESCRIPTIONS[stat] || '')}">`
                + `<button type="button" class="matchup-sort" data-sort="${stat}">${label}</button></th>`;
        };
        table.innerHTML = tableWrap('matchup-table',
            sortCell('name', ROLE_LABELS[other]) + LINE_STATS.map(s => sortCell(s, s)).join(''),
            shown.map(r => `<tr>
                <td><button type="button" class="matchup-open" data-id="${r.id}"
                    title="Show every play">${esc(r.name)}</button></td>
                ${LINE_STATS.map(s => `<td>${statText(r.line, s)}</td>`).join('')}
            </tr>`).join(''));
    };
    draw();

    table.addEventListener('click', e => {
        const header = e.target.closest('[data-sort]');
        if (header) {
            const stat = header.dataset.sort;
            // names start A to Z, numbers from the highest
            sort = { stat, ascending: sort.stat === stat ? !sort.ascending : stat === 'name' };
            draw();
            return;
        }
        const opponent = e.target.closest('[data-id]');
        if (opponent) choose(other, Number(opponent.dataset.id));
    });
}

// ── URL ──────────────────────────────────────────────────────────────────────

function readUrl() {
    const hash = window.location.hash;
    if (hash === lastHash || !hash.startsWith('#/matchups?')) return;
    lastHash = hash;

    const params = new URLSearchParams(hash.slice(hash.indexOf('?') + 1));
    for (const role of ROLES) {
        const id = Number(params.get(role));
        selected[role] = getPlayerById(id) ? id : null;
    }
    league = LEAGUES.includes(params.get('league')) ? params.get('league') : 'all';
}

// replaceState, so changing a selection adds no history entry and no hashchange
function writeUrl() {
    if (!window.location.hash.startsWith('#/matchups')) return;
    const players = ROLES.filter(role => selected[role]).map(role => `${role}=${selected[role]}`);
    lastHash = players.length || league !== 'all'
        ? `#/matchups?${[...players, `league=${league}`].join('&')}`
        : '#/matchups';
    if (window.location.hash !== lastHash) history.replaceState(null, '', lastHash);
}
