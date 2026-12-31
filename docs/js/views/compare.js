import { state } from '../state.js';
import { loadStats, getPlayerById, searchPlayers, searchKey, displayName } from '../data.js';
import { formatStat, getSeasonSort, recordFranchiseKey, getLogoPair, makeLogoImg, suppressRateStat } from '../utils.js';
import { STAT_DESCRIPTIONS, STAT_DEFINITIONS, LEAGUES_WITH_CAREER, LEAGUE_LABELS, COUNTING_STATS } from '../constants.js';
import { getAlltimeMin } from '../leaders.js';

const LEAGUES = ['mlr', 'mlr_playoff', 'milr', 'milr_playoff', 'fcb', 'gib', 'eco', 'npr', 'llr', 'wbc'];
const TYPES = ['hitting', 'pitching'];
const MIN_SLOTS = 2;
const MAX_SLOTS = 4;

// The stat tables of the player page, without the columns that only describe the row
const META_COLS = new Set(['Display Season', 'Team', 'Batting Type', 'Pitching Type']);
const statGroups = type => Object.entries(STAT_DEFINITIONS[type === 'hitting' ? 'batting' : 'pitching'])
    .map(([section, cols]) => [section, cols.filter(c => !META_COLS.has(c))]);

// Playing time, not performance, so never shaded by rank
const UNRANKED = new Set(['G', 'PA', 'AB', 'BF']);
const MIN_POOL = 5;

// 1: higher is better, -1: lower is better
const DIRECTION = {
    hitting: {
        G: 1, PA: 1, AB: 1,
        R: 1, H: 1, '2B': 1, '3B': 1, HR: 1, RBI: 1, TB: 1, BB: 1, IBB: 1, SF: 1, SH: 1,
        SB: 1, CS: -1, SO: -1, 'Auto K': -1, GIDP: -1,
        BA: 1, OBP: 1, SLG: 1, OPS: 1, 'OPS+': 1, ISO: 1, BABIP: 1,
        'HR%': 1, 'K%': -1, 'BB%': 1, 'SB%': 1,
        // For hitters fewer GB / more FB = more power potential
        'GB%': -1, 'FB%': 1, 'GB/FB': -1,
        WAR: 1, RE24: 1, WPA: 1, 'Avg Diff': -1,
    },
    pitching: {
        G: 1, GS: 1, GF: 1, CG: 1, SHO: 1, IP: 1, BF: 1, OPP: 1,
        W: 1, L: -1, 'W-L%': 1, SV: 1, HLD: 1,
        ERA: -1, 'ERA-': -1, FIP: -1, WHIP: -1,
        H6: -1, HR6: -1, BB6: -1, SO6: 1, 'SO/BB': 1,
        'GB%': 1, 'FB%': -1, 'GB/FB': 1,
        'K%': 1, 'BB%': -1, 'HR%': -1,
        SO: 1, H: -1, HR: -1, BB: -1, IBB: -1, 'Auto BB': -1, ER: -1, DP: 1,
        WAR: 1, RE24: -1, WPA: 1, 'Avg Diff': 1,
        // Opponent batting (lower is better for the pitcher)
        BA: -1, OBP: -1, SLG: -1, OPS: -1, BABIP: -1, SB: -1, CS: 1, 'SB%': -1,
    },
};

// ── State ────────────────────────────────────────────────────────────────────

let league = 'mlr';
let type = 'hitting';
let typeChosen = false;     // until the user picks a type it follows the first player's main role
let slots = [newSlot(0), newSlot(1)];
let seasonLock = true;      // every player shows the same season
let lockedSeason = null;    // the season last asked for while locked
let noSharedSeason = false;
let lastHash = '';
let latestRender = 0;       // a render overtaken by a newer one stops after its awaits
let allStatsLoad = null;
const poolCache = new Map();

function newSlot(color) {
    return { id: null, season: null, color };
}

// Colours stay with a player when others are added or removed
function freeColor() {
    return [0, 1, 2, 3].find(c => !slots.some(s => s.color === c));
}

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ── Data ─────────────────────────────────────────────────────────────────────

const hasCareer = lg => LEAGUES_WITH_CAREER.includes(lg);
const statRows = (lg, t) => state.stats[`${lg}_${t}`] || [];

// Combined (not per-team) season rows of one player
function seasonRows(id, lg, t) {
    return statRows(lg, t).filter(r => r.ID === id && !r.is_sub_row && r['Display Season']?.startsWith('S'));
}

function careerRow(id, lg, t) {
    if (!hasCareer(lg)) return null;
    return statRows(lg, `career_${t}`).find(r => r.ID === id) || null;
}

// 'Career' first, then the seasons this player has, newest first
function seasonOptions(id) {
    const seasons = seasonRows(id, league, type)
        .map(r => r['Display Season'])
        .sort((a, b) => getSeasonSort(b) - getSeasonSort(a));
    return careerRow(id, league, type) ? ['Career', ...seasons] : seasons;
}

// Gives each player a season they have. Locked, that is one season they all have, and the
// only ones offered; if there is none, each player falls back to their own.
function syncSeasons() {
    const players = slots.filter(s => s.id);
    for (const slot of players) slot.options = seasonOptions(slot.id);

    // A player with nothing in this league and type doesn't restrict the others
    const withData = players.filter(s => s.options.length);
    const shared = withData.length
        ? withData[0].options.filter(season => withData.every(s => s.options.includes(season)))
        : [];
    noSharedSeason = seasonLock && withData.length > 0 && !shared.length;

    if (seasonLock && shared.length) {
        const season = shared.includes(lockedSeason) ? lockedSeason : shared[0];
        for (const slot of withData) Object.assign(slot, { season, options: shared });
        return;
    }
    // Keep the wanted season while this league or type has nothing for the player
    for (const slot of withData) {
        if (!slot.options.includes(slot.season)) slot.season = slot.options[0];
    }
}

function selectedRow(slot) {
    if (!slot.season) return null;
    if (slot.season === 'Career') return careerRow(slot.id, league, type);
    return seasonRows(slot.id, league, type).find(r => r['Display Season'] === slot.season) || null;
}

async function loadLeague(lg) {
    const loads = TYPES.map(t => loadStats(lg, t));
    loads.push(loadStats(lg, 'team_hitting'));
    if (hasCareer(lg)) loads.push(...TYPES.map(t => loadStats(lg, `career_${t}`)));
    await Promise.all(loads);
}

// Every league's season rows, to know which league and type options lead anywhere
function loadAllStats() {
    allStatsLoad ||= Promise.all(LEAGUES.flatMap(lg => TYPES.map(t => loadStats(lg, t))))
        .catch(err => { allStatsLoad = null; throw err; });
    return allStatsLoad;
}

// False only when we know no selected player has stats there
function hasData(lg, t) {
    const ids = new Set(slots.map(s => s.id).filter(Boolean));
    if (!ids.size || !state.stats[`${lg}_${t}`]) return true;
    return statRows(lg, t).some(r => ids.has(r.ID));
}

// Moves off a league or type that no selected player appears in
function fixSelection() {
    const other = type === 'hitting' ? 'pitching' : 'hitting';
    if (hasData(league, type)) return false;
    if (hasData(league, other)) { type = other; return true; }
    const found = LEAGUES.find(lg => TYPES.some(t => state.stats[`${lg}_${t}`] && hasData(lg, t)));
    if (!found) return false;
    league = found;
    return true;
}

function mainRole(id) {
    const total = (t, col) => seasonRows(id, league, t).reduce((sum, r) => sum + (r[col] || 0), 0);
    const pa = total('hitting', 'PA');
    const bf = total('pitching', 'BF');
    if (!pa && !bf) return null;
    return bf > pa ? 'pitching' : 'hitting';
}

// ── League rank ──────────────────────────────────────────────────────────────

// Same season qualifier as Leaderboards: 2 PA or 3 outs per team game
function qualifier(season) {
    const isHitting = type === 'hitting';
    if (season === 'Career') {
        const min = getAlltimeMin(isHitting ? 'pa' : 'ip', league);
        return r => (r[isHitting ? 'PA' : 'IP'] || 0) >= min;
    }
    const games = statRows(league, 'team_hitting')
        .filter(r => r['Display Season'] === season)
        .reduce((max, r) => Math.max(max, r.G || 0), 0);
    if (!games) return () => false;
    return isHitting
        ? r => (r.PA || 0) >= 2 * games
        : r => Math.round((r.IP || 0) * 3) >= 3 * games;
}

function rankPool(season) {
    const key = `${league}:${type}:${season}`;
    if (!poolCache.has(key)) {
        const rows = season === 'Career'
            ? statRows(league, `career_${type}`)
            : statRows(league, type).filter(r => r['Display Season'] === season && !r.is_sub_row);
        const qualifies = qualifier(season);
        poolCache.set(key, { rows: rows.filter(qualifies), qualifies, values: new Map() });
    }
    return poolCache.get(key);
}

function statValue(row, stat, section) {
    if (!row || row[stat] == null) return null;
    return suppressRateStat(stat, row[stat], row, type === 'pitching', section === 'Opponent Stats');
}

function toNumber(v) {
    if (v === 'Inf.') return Infinity;
    const n = parseFloat(v);
    return isNaN(n) ? null : n;
}

// 0-100, higher is better; null where a rank would not mean anything
function percentile(entry, stat, section, num) {
    const dir = DIRECTION[type][stat];
    if (num === null || !dir || UNRANKED.has(stat)) return null;
    // Outside the qualifier only totals are ranked, and not the ones that reward playing less
    if (!entry.qualified && (!COUNTING_STATS.includes(stat) || dir < 0)) return null;

    const pool = entry.pool;
    const key = `${section}:${stat}`;
    if (!pool.values.has(key)) {
        pool.values.set(key, pool.rows.map(r => toNumber(statValue(r, stat, section))).filter(v => v !== null));
    }
    const values = pool.values.get(key);
    if (values.length < MIN_POOL) return null;

    let below = 0, equal = 0;
    for (const v of values) {
        if (v === num) equal++;
        else if (dir === 1 ? v < num : v > num) below++;
    }
    return Math.round(100 * (below + equal / 2) / values.length);
}

// ── Rendering ────────────────────────────────────────────────────────────────

export function renderCompare() {
    const container = document.getElementById('compare-view');
    if (!container.dataset.rendered) {
        container.dataset.rendered = '1';
        buildShell(container);
    }
    readUrl();
    render();
}

function buildShell(container) {
    container.innerHTML = `
        <h2 class="section-title">Player Comparison</h2>
        <div class="compare-toolbar">
            <span class="control-item">
                <label for="compare-league">League</label>
                <select id="compare-league">
                    ${LEAGUES.map(lg => `<option value="${lg}">${LEAGUE_LABELS[lg]}</option>`).join('')}
                </select>
            </span>
            <span class="lt-season-toggle">
                <button type="button" class="lt-season-btn" data-type="hitting">Hitting</button>
                <button type="button" class="lt-season-btn" data-type="pitching">Pitching</button>
            </span>
            <label class="control-item" title="Keep every player on the same season">
                <input type="checkbox" id="compare-lock"> Sync seasons
            </label>
            <span id="compare-lock-note" class="compare-note"></span>
        </div>
        <div id="compare-cards" class="compare-cards"></div>
        <div id="compare-result"></div>`;

    container.querySelector('#compare-league').addEventListener('change', e => {
        league = e.target.value;
        render();
    });
    container.querySelector('#compare-lock').addEventListener('change', e => {
        seasonLock = e.target.checked;
        // Locking lines everyone up with the first player's season
        if (seasonLock) lockedSeason = slots.find(s => s.id && s.season)?.season || null;
        render();
    });
    container.querySelectorAll('[data-type]').forEach(btn => btn.addEventListener('click', () => {
        type = btn.dataset.type;
        typeChosen = true;
        render();
    }));
}

async function render() {
    const load = ++latestRender;
    const result = document.getElementById('compare-result');
    if (!result.innerHTML) result.innerHTML = '<p>Loading…</p>';

    try {
        await loadLeague(league);
    } catch (err) {
        console.error(err);
        if (load === latestRender) result.innerHTML = '<p>Failed to load comparison data.</p>';
        return;
    }
    if (load !== latestRender) return;

    if (!typeChosen && slots[0].id) type = mainRole(slots[0].id) || type;

    // A league or type none of the players has is only known once every league is in
    if (slots.some(s => s.id) && !hasData(league, type)) {
        try { await loadAllStats(); } catch (err) { console.error(err); }
        if (load !== latestRender) return;
        const before = league;
        if (fixSelection() && league !== before) return render();
    }

    syncSeasons();

    renderToolbar();
    renderCards();
    renderResult();
    writeUrl();

    if (slots.some(s => s.id)) {
        loadAllStats()
            .then(() => { if (load === latestRender) renderToolbar(); })
            .catch(err => console.error(err));
    }
}

// Disables the leagues and types no selected player appears in
function renderToolbar() {
    const select = document.getElementById('compare-league');
    select.value = league;
    document.getElementById('compare-lock').checked = seasonLock;
    document.getElementById('compare-lock-note').textContent =
        noSharedSeason ? 'These players have no season in common.' : '';
    for (const option of select.options) {
        option.disabled = option.value !== league && !TYPES.some(t => hasData(option.value, t));
    }
    document.querySelectorAll('#compare-view [data-type]').forEach(btn => {
        const active = btn.dataset.type === type;
        btn.classList.toggle('active', active);
        btn.setAttribute('aria-pressed', active);
        btn.disabled = !active && !hasData(league, btn.dataset.type);
    });
}

function renderCards() {
    const wrap = document.getElementById('compare-cards');

    // A search in progress in another card survives the re-render
    const focused = wrap.contains(document.activeElement) ? document.activeElement : null;
    const typing = [...wrap.querySelectorAll('.compare-search input')]
        .map(input => ({ color: input.dataset.color, value: input.value, focus: input === focused }));

    wrap.innerHTML = '';
    slots.forEach(slot => wrap.appendChild(slot.id ? playerCard(slot) : searchCard(slot)));

    if (slots.length < MAX_SLOTS) {
        const add = document.createElement('button');
        add.type = 'button';
        add.className = 'compare-card compare-card-add';
        add.textContent = '+ Add player';
        add.addEventListener('click', () => {
            const slot = newSlot(freeColor());
            slots.push(slot);
            renderCards();
            wrap.querySelector(`input[data-color="${slot.color}"]`).focus();
        });
        wrap.appendChild(add);
    }

    for (const { color, value, focus } of typing) {
        const input = wrap.querySelector(`input[data-color="${color}"]`);
        if (!input) continue;
        input.value = value;
        if (focus) input.focus();
    }
}

function removeSlot(slot) {
    if (slots.length > MIN_SLOTS) slots.splice(slots.indexOf(slot), 1);
    else Object.assign(slot, { id: null, season: null });
    render();
}

function teamLogo(slot) {
    let row = selectedRow(slot);
    if (slot.season === 'Career') {
        row = seasonRows(slot.id, league, type).sort((a, b) =>
            getSeasonSort(b['Display Season']) - getSeasonSort(a['Display Season']))[0];
    }
    if (!row) return '';
    const season = row['Display Season'];
    const usesFranchise = league.startsWith('mlr') || league.startsWith('milr');
    const team = usesFranchise || /^\d+TM$/.test(row.Team) ? recordFranchiseKey(row) : row.Team;
    const logo = getLogoPair(league, team, season);
    return logo ? makeLogoImg(logo.dark, logo.light, 'compare-logo') : '';
}

function playerCard(slot) {
    const options = slot.options;
    const name = displayName(slot.id);

    const card = document.createElement('div');
    card.className = `compare-card compare-color-${slot.color}`;
    card.innerHTML = `
        <button type="button" class="compare-remove" title="Remove" aria-label="Remove ${esc(name)}">×</button>
        <div class="compare-card-head">
            ${teamLogo(slot)}
            <a class="compare-name" href="#/stats?id=${slot.id}">${esc(name)}</a>
        </div>
        ${options.length
            ? `<select class="compare-season" aria-label="Season for ${esc(name)}">
                   ${options.map(s => `<option${s === slot.season ? ' selected' : ''}>${s}</option>`).join('')}
               </select>`
            : `<div class="compare-note">No ${LEAGUE_LABELS[league]} ${type} stats</div>`}`;

    card.querySelector('.compare-remove').addEventListener('click', () => removeSlot(slot));
    card.querySelector('.compare-season')?.addEventListener('change', e => {
        slot.season = e.target.value;
        if (seasonLock) lockedSeason = e.target.value;
        render();
    });
    return card;
}

function findPlayers(query) {
    if (/^\d+$/.test(query)) {
        const player = getPlayerById(Number(query));
        return player ? [player] : [];
    }
    if (query.length < 2) return [];
    const q = searchKey(query);
    const score = p => {
        const name = searchKey(displayName(p.ID));
        return name === q ? 0 : name.startsWith(q) ? 1 : name.includes(q) ? 2 : 3;  // 3: a former name
    };
    return searchPlayers(query).sort((a, b) => score(a) - score(b)).slice(0, 8);
}

function searchCard(slot) {
    const card = document.createElement('div');
    card.className = `compare-card compare-card-empty compare-color-${slot.color}`;
    card.innerHTML = `
        ${slots.length > MIN_SLOTS ? '<button type="button" class="compare-remove" title="Remove" aria-label="Remove">×</button>' : ''}
        <div class="compare-search">
            <input type="text" data-color="${slot.color}" placeholder="Search name or ID" aria-label="Search for a player" autocomplete="off">
            <div class="compare-suggestions" role="listbox"></div>
        </div>`;

    const input = card.querySelector('input');
    const list = card.querySelector('.compare-suggestions');
    let matches = [];
    let active = 0;

    const show = () => {
        matches = findPlayers(input.value.trim());
        active = 0;
        const names = matches.map(p => displayName(p.ID));
        list.innerHTML = matches.map((p, i) => {
            const label = names.indexOf(names[i]) !== names.lastIndexOf(names[i]) ? `${names[i]} (#${p.ID})` : names[i];
            return `<div class="suggestion-item${i === 0 ? ' active' : ''}" role="option" data-i="${i}">${esc(label)}</div>`;
        }).join('');
        list.style.display = matches.length ? 'block' : 'none';
    };
    const pick = i => {
        if (!matches[i]) return;
        slot.id = matches[i].ID;
        slot.season = null;
        input.value = '';
        render();
    };

    input.addEventListener('input', show);
    input.addEventListener('focus', show);
    input.addEventListener('blur', () => { list.style.display = 'none'; });
    input.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            if (!matches.length) return;
            active = (active + (e.key === 'ArrowDown' ? 1 : matches.length - 1)) % matches.length;
            [...list.children].forEach((item, i) => item.classList.toggle('active', i === active));
            list.children[active].scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter') {
            pick(active);
        } else if (e.key === 'Escape') {
            list.style.display = 'none';
        }
    });
    // mousedown, so the pick happens before the input's blur hides the list
    list.addEventListener('mousedown', e => {
        e.preventDefault();
        const item = e.target.closest('.suggestion-item');
        if (item) pick(Number(item.dataset.i));
    });
    card.querySelector('.compare-remove')?.addEventListener('click', () => removeSlot(slot));
    return card;
}

function renderResult() {
    const result = document.getElementById('compare-result');
    const entries = slots.filter(s => s.id).map(slot => {
        const row = selectedRow(slot);
        const pool = row ? rankPool(slot.season) : null;
        return {
            slot, row, pool,
            qualified: !!pool && pool.qualifies(row),
            name: displayName(slot.id),
            season: row ? slot.season : '—',
        };
    });

    if (!entries.length) {
        result.innerHTML = '<p class="compare-hint">Search for players above to compare them.</p>';
        return;
    }
    if (!entries.some(e => e.row)) {
        result.innerHTML = `<p class="compare-hint">No ${LEAGUE_LABELS[league]} ${type} stats for the selected players.</p>`;
        return;
    }
    result.innerHTML = statTable(entries);
}

function statTable(entries) {
    const head = entries.map(e => `
        <th class="compare-color-${e.slot.color}">
            <span class="compare-th-name">${esc(e.name)}</span>
            <span class="compare-th-season">${e.season}</span>
        </th>`).join('');

    const body = statGroups(type).map(([section, stats]) => {
        const rows = stats.map(stat => {
            const values = entries.map(e => statValue(e.row, stat, section));
            const nums = values.map(v => v === null ? null : toNumber(v));

            const dir = DIRECTION[type][stat];
            const valid = nums.filter(v => v !== null);
            let best = null;
            if (dir && valid.length >= 2) {
                const top = dir === 1 ? Math.max(...valid) : Math.min(...valid);
                // All tied leaders are marked, unless everyone is tied
                if (valid.some(v => v !== top)) best = top;
            }

            const cells = entries.map((e, i) => {
                const text = values[i] === null ? '—' : formatStat(stat, values[i]);
                const pct = e.row ? percentile(e, stat, section, nums[i]) : null;
                const classes = [];
                let attrs = '';
                if (best !== null && nums[i] === best) classes.push('compare-best');
                if (pct !== null) {
                    classes.push('compare-heat');
                    attrs = ` style="--heat:${Math.round(pct * 0.6)}%" title="Percentile: ${pct}"`;
                }
                return `<td class="${classes.join(' ')}"${attrs}>${text}</td>`;
            }).join('');
            return `<tr><th title="${esc(STAT_DESCRIPTIONS[stat] || '')}">${stat}</th>${cells}</tr>`;
        }).join('');
        return `<tr class="compare-section"><th colspan="${entries.length + 1}"><span>${section}</span></th></tr>${rows}`;
    }).join('');

    return `
        <div class="compare-table-wrap">
            <table class="compare-table">
                <thead><tr><th></th>${head}</tr></thead>
                <tbody>${body}</tbody>
            </table>
        </div>`;
}

// ── URL ──────────────────────────────────────────────────────────────────────

// #/compare?players=12:S5,40:career&league=mlr&type=hitting
// Older links have one season for everyone: players=12,40&season=S5
function readUrl() {
    const hash = window.location.hash;
    if (hash === lastHash || !hash.startsWith('#/compare?')) return;
    lastHash = hash;

    const params = new URLSearchParams(hash.slice(hash.indexOf('?') + 1));
    const shared = params.get('season');
    const players = (params.get('players') || '').split(',')
        .map(part => {
            const [id, season] = part.split(':');
            const wanted = season || shared;
            return { id: Number(id), season: wanted?.toLowerCase() === 'career' ? 'Career' : wanted || null };
        })
        .filter(p => getPlayerById(p.id))
        .slice(0, MAX_SLOTS);

    if (LEAGUES.includes(params.get('league'))) league = params.get('league');
    typeChosen = TYPES.includes(params.get('type'));
    if (typeChosen) type = params.get('type');

    // Without lock=on or off, a link naming different seasons is unlocked so it shows them
    const seasons = [...new Set(players.map(p => p.season).filter(Boolean))];
    const lock = params.get('lock');
    seasonLock = lock ? lock !== 'off' : seasons.length < 2;
    lockedSeason = seasonLock ? seasons[0] || null : null;

    slots = players.map((p, color) => ({ ...p, color }));
    while (slots.length < MIN_SLOTS) slots.push(newSlot(slots.length));
}

// replaceState, so changing a selection adds no history entry and no hashchange
function writeUrl() {
    if (!window.location.hash.startsWith('#/compare')) return;
    const players = slots.filter(s => s.id)
        .map(s => s.season ? `${s.id}:${s.season === 'Career' ? 'career' : encodeURIComponent(s.season)}` : s.id);
    const differ = new Set(slots.filter(s => s.id && s.season).map(s => s.season)).size > 1;
    const lock = !seasonLock ? '&lock=off' : differ ? '&lock=on' : '';
    lastHash = players.length
        ? `#/compare?players=${players.join(',')}&league=${league}&type=${type}${lock}`
        : '#/compare';
    if (window.location.hash !== lastHash) history.replaceState(null, '', lastHash);
}
