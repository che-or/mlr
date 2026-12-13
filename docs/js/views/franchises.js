import { state } from '../state.js';
import { loadStats, loadSchedule, loadBoxScoreIndex, loadPlayoffBrackets } from '../data.js';
import { getMlrLogoPair, getMlrTeamName, getFranchiseKey, getMlrSessionAliases, getSeasonSort, makeLogoImg } from '../utils.js';
import { createTeamRosterTable, makeTablesClickable, wirePlayerLinks } from './teams.js';

// ── Helpers ──────────────────────────────────────────────────────────────────

const latestSeason = () => state.seasonsWithStats.slice(-1)[0] || 'S1';

// Last season a franchise existed (capped at the latest season with stats)
function lastSeasonNum(key) {
    const max = parseInt(latestSeason().slice(1));
    const entries = state.teamHistory.mlr[key] || [];
    return Math.min(max, Math.max(...entries.map(e => e.end === 9999 ? max : e.end)));
}

// Team name for the index cards and tooltips: defunct franchises get the seasons they existed appended
// (this also tells apart the two Minnesota Twins and Seattle Mariners); active franchises keep the plain name
function franchiseLabel(key) {
    const name = getMlrTeamName(key, `S${lastSeasonNum(key)}`);
    if (isActive(key)) return name;
    const entries = state.teamHistory.mlr[key];
    const start = Math.min(...entries.map(e => e.start)), end = Math.max(...entries.map(e => e.end));
    return `${name} (${end === 9999 ? `S${start}-present` : end === start ? `S${start}` : `S${start}-${end}`})`;
}

const isActive = key => (state.teamHistory.mlr[key] || []).some(e => e.end === 9999);

function recordText(row) {
    if (!row) return '';
    const w = row.W || 0, l = row.L || 0;
    return `${w}-${l}`;
}

function winPct(row) {
    const w = row?.W || 0, l = row?.L || 0;
    return w + l ? (w / (w + l)).toFixed(3).replace(/^0/, '') : '-';
}

// { franchise key: [season, ...] } of Paper Cup wins, from the winner of each season's final playoff game
function paperCupTitles() {
    const titles = {};
    for (const [season, bracket] of Object.entries(state.playoffBrackets.mlr || {})) {
        const g = bracket.rounds?.[bracket.rounds.length - 1]?.matchups?.[0];
        if (!g || g.home_score === g.away_score) continue;
        const key = getFranchiseKey(g.home_score > g.away_score ? g.home : g.away, season);
        (titles[key] ||= []).push(season);
    }
    return titles;
}

const cups = n => '<img src="./img/paper_cup.png" class="paper-cup" alt="Paper Cup">'.repeat(n);

// Franchise-page version: one cup per title with the season handwritten on it
const labeledCups = seasons => `<div class="franchise-cups">${seasons.map(season =>
    `<span class="franchise-cup" title="${season}"><img src="./img/paper_cup.png" class="paper-cup" alt="Paper Cup ${season}"><span class="franchise-cup-label">${season.slice(1)}</span></span>`).join('')}</div>`;

const byKey = (rows, key) => (rows || []).find(r => r.Franchise === key);

// ── Entry point ──────────────────────────────────────────────────────────────

export async function renderFranchises(key) {
    const container = document.getElementById('franchises-view');
    container.innerHTML = '<p>Loading...</p>';
    try {
        await Promise.all([
            loadStats('mlr', 'franchise_pitching'),
            loadStats('mlr_playoff', 'franchise_pitching'),
            loadPlayoffBrackets('mlr'),
            ...(key ? [
                loadStats('mlr', 'hitting_by_team'), loadStats('mlr', 'pitching_by_team'),
                loadStats('mlr', 'franchise_hitting'),
                loadStats('mlr', 'team_hitting'), loadStats('mlr', 'team_pitching'),
                loadStats('mlr_playoff', 'hitting_by_team'), loadStats('mlr_playoff', 'pitching_by_team'),
                loadStats('mlr_playoff', 'franchise_hitting'),
                loadStats('mlr_playoff', 'team_hitting'), loadStats('mlr_playoff', 'team_pitching'),
            ] : []),
        ]);
    } catch (err) {
        console.error(err);
        container.innerHTML = '<p>Failed to load franchise data.</p>';
        return;
    }
    if (key && state.teamHistory.mlr[key]) renderFranchisePage(container, key);
    else renderFranchiseList(container);
}

// ── Index ────────────────────────────────────────────────────────────────────

function renderFranchiseList(container) {
    const titles = paperCupTitles();
    const keys = Object.keys(state.teamHistory.mlr);
    const label = k => getMlrTeamName(k, `S${lastSeasonNum(k)}`);
    keys.sort((a, b) => (isActive(b) - isActive(a)) || label(a).localeCompare(label(b)));

    const card = k => {
        const ds = `S${lastSeasonNum(k)}`;
        const logo = getMlrLogoPair(k, ds);
        return `<a class="hof-player-card franchise-card" href="#/franchises?team=${encodeURIComponent(k)}">
            ${(titles[k] || []).length ? `<div class="franchise-titles" title="Paper Cup championships: ${titles[k].join(', ')}">${cups(titles[k].length)}</div>` : ''}
            <div class="hof-player-logo-container">
                ${logo ? makeLogoImg(logo.dark, logo.light, '') : '<div class="hof-placeholder-logo"></div>'}
            </div>
            <p>${franchiseLabel(k)}</p>
        </a>`;
    };

    const active = keys.filter(isActive), defunct = keys.filter(k => !isActive(k));
    container.innerHTML = `
        <h2 class="section-title">Franchises</h2>
        <div class="hof-grid">${active.map(card).join('')}</div>
        ${defunct.length ? `<h3 class="section-title">Defunct Franchises</h3><div class="hof-grid">${defunct.map(card).join('')}</div>` : ''}`;
}

// ── Franchise page ───────────────────────────────────────────────────────────

function renderFranchisePage(container, key) {
    const ds = `S${lastSeasonNum(key)}`;
    const name = getMlrTeamName(key, ds);
    const logo = getMlrLogoPair(key, ds);
    const entries = state.teamHistory.mlr[key];
    const reg = byKey(state.stats['mlr_franchise_pitching'], key);
    const post = byKey(state.stats['mlr_playoff_franchise_pitching'], key);

    // Name history: eras are defined by full team name only (abbreviation/logo changes don't start a new era);
    // the current (last) era is the page title, so only earlier names are listed
    const merged = [];
    for (const e of entries) {
        const last = merged[merged.length - 1];
        if (last && last.name === e.name) last.end = e.end;
        else merged.push({ name: e.name, start: e.start, end: e.end });
    }
    const span = e => e.end === e.start ? `S${e.start}` : `S${e.start}-${e.end}`;
    const prev = merged.slice(0, -1).map(e => ({ start: e.start, html: `${e.name}, ${span(e)}` }));
    // names used for only part of a season (e.g. OAK played S1 sessions 1-3 as the Kansas City Royals); listed before that season's regular era
    for (const a of getMlrSessionAliases(key)) {
        if (a.name !== name && !merged.some(e => e.name === a.name)) {
            prev.push({ start: parseInt(a.season.slice(1)) - 0.5, html: `${a.name}, ${a.season} (sessions 1-${a.through})` });
        }
    }
    const eras = prev.sort((x, y) => x.start - y.start).map(e => `<div>${e.html}</div>`);
    const titles = (paperCupTitles()[key] || []);

    // Stat tables for one scope ('mlr' = regular season, 'mlr_playoff' = postseason)
    const bySeason = (rows, scope) => rows.filter(r => r.Franchise === key && r['Display Season']?.startsWith('S'))
        .sort((a, b) => getSeasonSort(a['Display Season']) - getSeasonSort(b['Display Season']));
    const tablesFor = scope => {
        const st = k => state.stats[`${scope}_${k}`] || [];
        const lgParam = scope === 'mlr' ? '' : '&league=mlr_playoff';
        const teamOpts = {
            firstHeader: 'Season', omitType: true, keepOrder: true,
            rowLabel: r => `<a href="#/team-stats?season=${r['Display Season']}&team=${encodeURIComponent(r.Team)}${lgParam}">${r['Display Season']} ${r.Team}</a>`,
        };
        const teamH = bySeason(st('team_hitting')), teamP = bySeason(st('team_pitching'));
        const hit = st('hitting_by_team').filter(r => r.Franchise === key);
        const pit = st('pitching_by_team').filter(r => r.Franchise === key);
        const totH = byKey(st('franchise_hitting'), key), totP = byKey(st('franchise_pitching'), key);
        return {
            empty: !teamH.length && !teamP.length && !hit.length && !pit.length,
            team: `${teamH.length ? createTeamRosterTable('Team Batting',  teamH, false, totH, 'Franchise Total', teamOpts) : ''}
                   ${teamP.length ? createTeamRosterTable('Team Pitching', teamP, true,  totP, 'Franchise Total', teamOpts) : ''}`,
            player: `${hit.length ? createTeamRosterTable('Batting Stats',  hit, false, totH, 'Franchise Total') : ''}
                     ${pit.length ? createTeamRosterTable('Pitching Stats', pit, true,  totP, 'Franchise Total') : ''}`,
        };
    };
    const regT = tablesFor('mlr'), postT = tablesFor('mlr_playoff');

    container.innerHTML = `
        <div class="team-stats-header">
            <h2 class="section-title">
                ${logo ? makeLogoImg(logo.dark, logo.light, 'player-team-logo') : ''}
                ${franchiseLabel(key)}
            </h2>
            <div class="season-nav-buttons"><a href="#/franchises" class="season-nav-button">&lt; All Franchises</a></div>
        </div>
        <div class="franchise-records">
            <div class="franchise-record-box">
                <div class="franchise-record-label">All-Time Record</div>
                <div class="franchise-record-value">${recordText(reg)}</div>
                <div class="franchise-record-pct">${winPct(reg)}</div>
            </div>
            <div class="franchise-record-box">${post && (post.W || post.L) ? `
                <div class="franchise-record-label">Playoff Record</div>
                <div class="franchise-record-value">${recordText(post)}</div>
                <div class="franchise-record-pct">${winPct(post)}</div>` : ''}
            </div>
            <div class="franchise-record-box">${eras.length ? `
                <div class="franchise-record-label">Previous Names</div>
                <div class="franchise-record-list">${eras.join('')}</div>` : ''}
            </div>
            <div class="franchise-record-box">${titles.length ? labeledCups(titles) : ''}
            </div>
        </div>
        <div class="team-schedule franchise-h2h">
            <div class="team-schedule-title">Record vs. other franchises</div>
            <div id="franchise-h2h-body"><p>Loading...</p></div>
        </div>
        <div class="team-schedule franchise-h2h" id="franchise-h2h-playoff" style="display:none">
            <div class="team-schedule-title">Playoff record vs. other franchises</div>
            <div id="franchise-h2h-playoff-body"></div>
        </div>
        <div class="franchise-toggles">
            <div class="lt-season-toggle" data-group="view">
                <button class="lt-season-btn active" data-value="team">Team Stats</button>
                <button class="lt-season-btn" data-value="player">Player Stats</button>
            </div>
            ${postT.empty ? '' : `<div class="lt-season-toggle" data-group="scope">
                <button class="lt-season-btn active" data-value="reg">Regular Season</button>
                <button class="lt-season-btn" data-value="post">Postseason</button>
            </div>`}
        </div>
        <div id="franchise-tables" data-view="team" data-scope="reg">
            <div data-pane="team-reg">${regT.team}</div>
            <div data-pane="player-reg" style="display:none">${regT.player}</div>
            <div data-pane="team-post" style="display:none">${postT.team}</div>
            <div data-pane="player-post" style="display:none">${postT.player}</div>
        </div>`;

    const tables = document.getElementById('franchise-tables');
    const showPane = () => tables.querySelectorAll('[data-pane]').forEach(p => {
        p.style.display = p.dataset.pane === `${tables.dataset.view}-${tables.dataset.scope}` ? '' : 'none';
    });
    container.querySelectorAll('.franchise-toggles .lt-season-toggle').forEach(group => {
        group.querySelectorAll('.lt-season-btn').forEach(btn => btn.addEventListener('click', () => {
            group.querySelectorAll('.lt-season-btn').forEach(b => b.classList.toggle('active', b === btn));
            tables.dataset[group.dataset.group === 'view' ? 'view' : 'scope'] = btn.dataset.value;
            showPane();
        }));
    });

    makeTablesClickable(container);
    wirePlayerLinks(container, 'mlr');

    renderHeadToHead(key);
}

// ── Head to head (from schedules; only games with box scores) ──────────────────
// Regular season and playoffs are shown as separate rows of cards.

async function renderHeadToHead(key) {
    const body = document.getElementById('franchise-h2h-body');
    const playoffWrap = document.getElementById('franchise-h2h-playoff');
    const playoffBody = document.getElementById('franchise-h2h-playoff-body');
    try {
        const seasons = state.seasonsWithStats.slice().sort((a, b) => getSeasonSort(a) - getSeasonSort(b));
        const [index, regular, playoffs] = await Promise.all([
            loadBoxScoreIndex().catch(() => null),
            Promise.all(seasons.map(s => loadSchedule('mlr', s))),
            Promise.all(seasons.map(s => loadSchedule('mlr_playoff', s))),
        ]);
        const boxIds = new Map((index?.seasons || []).map(e => [`${e.league}_${e.season}`, new Set(e.ids || [])]));

        // opponent franchise key -> { W, L, T }
        const tally = (scope, schedules) => {
            const rec = {};
            seasons.forEach((season, i) => {
                const ids = boxIds.get(`${scope}_${season}`);
                for (const g of schedules[i]) {
                    if (index && !ids?.has(g.id)) continue;
                    const fa = getFranchiseKey(g.a, season), fh = getFranchiseKey(g.h, season);
                    if (fa !== key && fh !== key) continue;
                    const away = fa === key;
                    const opp = away ? fh : fa;
                    const own = away ? g.ar : g.hr, other = away ? g.hr : g.ar;
                    const winner = g.w ? (g.w === (away ? 'a' : 'h') ? 'W' : 'L') : own > other ? 'W' : own < other ? 'L' : 'T';
                    (rec[opp] ||= { W: 0, L: 0, T: 0 })[winner]++;
                }
            });
            return rec;
        };

        const cardsFor = rec => Object.entries(rec)
            .sort((x, y) => y[1].W - x[1].W
                || x[1].L - y[1].L
                || getMlrTeamName(x[0], `S${lastSeasonNum(x[0])}`).localeCompare(getMlrTeamName(y[0], `S${lastSeasonNum(y[0])}`)))
            .map(([opp, r]) => {
                const oppSeason = `S${lastSeasonNum(opp)}`;
                const oppName = getMlrTeamName(opp, oppSeason);
                const pair = getMlrLogoPair(opp, oppSeason);
                const logo = pair?.dark ? makeLogoImg(pair.dark, pair.light, 'schedule-logo', franchiseLabel(opp)) : `<span class="schedule-abbr">${opp}</span>`;
                const cls = r.W > r.L ? 'schedule-W' : r.W < r.L ? 'schedule-L' : '';
                const pct = r.W + r.L ? (r.W / (r.W + r.L)).toFixed(3).replace(/^0/, '') : '-';
                return `<a class="schedule-box h2h-box ${cls}" title="vs ${franchiseLabel(opp)}: ${r.W}-${r.L}${r.T ? `-${r.T}` : ''} (${pct})" href="#/franchises?team=${encodeURIComponent(opp)}">
                    <span class="schedule-opp">${logo}</span><span class="schedule-score">${r.W}-${r.L}${r.T ? `-${r.T}` : ''}</span></a>`;
            }).join('');

        const regCards = cardsFor(tally('mlr', regular));
        body.innerHTML = regCards ? `<div class="team-schedule-boxes h2h-grid">${regCards}</div>` : '<p>No games found.</p>';

        const poCards = cardsFor(tally('mlr_playoff', playoffs));
        if (poCards) {
            playoffBody.innerHTML = `<div class="team-schedule-boxes h2h-grid">${poCards}</div>`;
            playoffWrap.style.display = '';
        }
    } catch (err) {
        console.error(err);
        body.innerHTML = '<p>Failed to load head-to-head records.</p>';
    }
}
