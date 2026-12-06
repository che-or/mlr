// Chronological transaction log.
//   #/transactions?season=12&session=3&type=trade   session=offseason|draft|preseason|1..N (omitted = whole season);
//                                                   type filters the kinds of move (see TYPE_FILTERS)
// Data comes from scripts/generate_transactions.py (data/transaction_log_final.csv). A season holds the moves that lead
// into it: the offseason after S(N-1), the S(N) draft, the S(N) preseason, then its in-season sessions in order.
import { loadTransactions, displayName } from '../data.js';
import { getTeamName, getLogoPair, makeLogoImg, playerLink } from '../utils.js';

let renderCount = 0;

const TYPE_LABEL = {
    draft: 'Drafted', free_agent: 'Signed', trade: 'Trade', claim: 'Claimed', external_gm: 'External GM',
    release: 'Released', retirement: 'Retired', free_agency: 'Free agency', draft_entry: 'Entered draft',
    gm_stepdown: 'GM step-down', memorial_roster: 'Memorial roster',
};
const TYPE_FILTERS = {
    draft: ['Draft picks', ['draft']],
    signing: ['Signings', ['free_agent', 'claim']],
    trade: ['Trades', ['trade']],
    release: ['Releases', ['release']],
    retirement: ['Retirements', ['retirement']],
    free_agency: ['Elected free agency', ['free_agency']],
    draft_entry: ['Entered the draft', ['draft_entry']],
    gm: ['GM changes', ['external_gm', 'gm_stepdown']],
    memorial: ['Memorial roster', ['memorial_roster']],
};
const PERIOD_ORDER = { offseason: 0, draft: 1, preseason: 2, regular: 3 };

const sessionKey = r => r.p === 'regular' ? String(r.s) : r.p;
const sessionLabel = (key, season) => key === 'offseason' ? `Offseason (after S${season - 1})`
    : key === 'draft' ? 'Draft' : key === 'preseason' ? 'Preseason' : `Session ${key}`;
const sectionOrder = key => isNaN(key) ? PERIOD_ORDER[key] : 3 + parseInt(key);

function teamHtml(franchise, abbr, season, withLogo = true) {
    if (!franchise) return '';
    const pair = withLogo ? getLogoPair('mlr', franchise, `S${season}`) : null;
    const logo = pair && pair.dark ? makeLogoImg(pair.dark, pair.light, 'draft-pick-logo box-logo') : '';
    // the team page takes the season's own abbreviation and finds the franchise itself
    return `<a class="tx-team" href="#/team-stats?season=S${season}&team=${encodeURIComponent(abbr)}">${logo}${getTeamName('mlr', abbr, `S${season}`) || abbr}</a>`;
}

const ordinal = n => { const v = n % 100; return n + (['th', 'st', 'nd', 'rd'][(v - 20) % 10] || ['th', 'st', 'nd', 'rd'][v] || 'th'); };

// '[[2088|Moritz Stiefel]]' in a note's text becomes a link to that player.
const linkNames = text => text.replace(/\[\[(\d+)\|([^\]]*)\]\]/g, (m, id) => playerLink(parseInt(id)));

// A trade that only completes an earlier PTBNL / considerations deal: the tail of its note, e.g. 'S2.12 trade (Moritz Stiefel)'.
const fulfilTail = rows => {
    const note = (rows || []).find(x => x.nt && /^(Fulfills|Completes)/.test(x.n));
    const m = note && note.n.match(/ from the (.*)$/);
    return m ? linkNames(m[1]) : null;
};
const itemList = list => {
    const parts = list.map(x => x.asset ? `<span class="tx-asset">${linkNames(x.n)}</span>` : playerLink(x.pid));
    return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0];
};

// One move as a sentence.
function sentence(r, season, plain = false, group = null) {
    const tm = (f, a) => teamHtml(f, a, season, !plain);
    const from = r.ft ? tm(r.ft, r.fa) : '', to = r.tt ? tm(r.tt, r.ta) : '';
    const who = plain ? displayName(r.pid, r.n) : playerLink(r.pid);
    switch (r.t) {
        case 'draft': return `${who} is drafted ${r.ov ? `${ordinal(r.ov)} overall ` : ''}by ${to}`;
        case 'free_agent':
            return r.rs ? `${who} re-signs with ${to}`
                : r.ar ? `${who} comes out of retirement and signs with ${to}` : `${who} signs with ${to}`;
        case 'claim': return `${who} is claimed off waivers by ${to}`;
        case 'external_gm': return r.ft ? `${who} leaves ${from} to become external GM of ${to}` : `${who} joins ${to} as an external GM`;
        case 'release': return `${from} release ${who}`;
        case 'retirement': return plain ? `${who} retires` : `${who} retires from ${from}`;
        case 'free_agency': return plain ? `${who} elects free agency` : `${who} elects free agency, leaving ${from}`;
        case 'draft_entry': return `${who} elects to join the draft class, leaving ${from}`;
        case 'gm_stepdown': return `${who} leaves ${from} to become a GM elsewhere`;
        case 'memorial_roster': return `${who} is placed on the memorial roster by ${from}`;
        case 'trade': {
            // on a player's page, the rest of the trade: who went with him, and what came back
            const names = list => {
                const parts = list.map(x => x.asset ? `<span class="tx-asset">${linkNames(x.n)}</span>` : playerLink(x.pid));
                return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0];
            };
            const rest = (group || []).filter(x => x !== r && !x.nt);
            const along = rest.filter(x => x.ft === r.ft && x.tt === r.tt), back = rest.filter(x => x.ft === r.tt && x.tt === r.ft);
            const tail = fulfilTail(group);
            if (tail) return `${who} is sent from ${from} to ${to} to complete the ${tail}`;
            return `${who} is traded from ${from} to ${to}${along.length ? ` along with ${names(along)}` : ''}${back.length ? ` for ${names(back)}` : ''}`;
        }
        default: return `${who} (${r.t})`;
    }
}

function row(r, season) {
    return `<li class="tx-line">${sentence(r, season)}</li>`;
}

// One entry per trade: a column for each team, listing what that team receives.
function tradeRow(rows, season) {
    const tail = fulfilTail(rows);
    const parts = rows.filter(x => !x.nt);
    if (tail && parts.length && parts.every(x => x.ft === parts[0].ft && x.tt === parts[0].tt)) {
        return `<li class="tx-line">${teamHtml(parts[0].ft, parts[0].fa, season)} sends ${itemList(parts)} to ${teamHtml(parts[0].tt, parts[0].ta, season)} to complete the ${tail}</li>`;
    }
    const teams = [];
    for (const r of rows) for (const [f, a] of [[r.tt, r.ta], [r.ft, r.fa]]) if (f && !teams.some(t => t[0] === f)) teams.push([f, a]);
    const multi = teams.length > 2;
    const column = ([franchise, abbr]) => {
        const got = rows.filter(r => r.tt === franchise && !r.nt);
        return `<div class="tx-trade-col">
            <div class="tx-trade-teams">${teamHtml(franchise, abbr, season)} <span class="tx-detail">receive${got.length ? '' : 's nothing recorded'}</span></div>
            ${got.map(r => `<div>${r.asset ? `<span class="tx-asset">${linkNames(r.n)}</span>` : playerLink(r.pid)}${multi && r.fa ? ` <span class="tx-detail">from ${r.fa}</span>` : ''}</div>`).join('')}
        </div>`;
    };
    return `<li class="tx-line tx-trade-card">
        <div class="tx-trade-title">${teams.map(t => teamHtml(t[0], t[1], season)).join(' and ')} make a trade</div>
        <div class="tx-trade-grid" style="grid-template-columns: repeat(${teams.length}, minmax(0, 1fr));">${teams.map(column).join('')}</div>${rows.filter(r => r.nt).map(r => `<div class="tx-detail">${linkNames(r.n)}</div>`).join('')}
    </li>`;
}

function section(rows, key, season) {
    const out = [];
    const seen = new Set();
    for (const r of rows) {
        if (r.t === 'trade' && r.tr) {
            if (seen.has(r.tr)) continue;
            seen.add(r.tr);
            out.push(tradeRow(rows.filter(x => x.t === 'trade' && x.tr === r.tr), season));
        } else out.push(row(r, season));
    }
    return `<h3 class="box-session">${sessionLabel(key, season)}</h3>
        <ul class="tx-list">${out.join('')}</ul>`;
}

export async function renderTransactions() {
    const container = document.getElementById('transactions-view');
    const thisRender = ++renderCount;
    container.innerHTML = '<p>Loading...</p>';
    let data;
    try {
        data = await loadTransactions();
    } catch (_) {
        container.innerHTML = '<p>Failed to load transactions.</p>';
        return;
    }
    if (thisRender !== renderCount) return;

    const params = new URL('http://x/' + window.location.hash.slice(1)).searchParams;
    const seasons = Object.keys(data).map(Number).sort((a, b) => b - a);
    const season = seasons.includes(parseInt(params.get('season'))) ? parseInt(params.get('season')) : seasons[0];
    const type = TYPE_FILTERS[params.get('type')] ? params.get('type') : '';
    const allowed = type ? new Set(TYPE_FILTERS[type][1]) : null;
    const keep = r => !allowed || allowed.has(r.t);
    const rows = data[String(season)].filter(keep);

    // Every (season, session) that has a matching move, oldest first: the Prev / Next buttons walk this list.
    const sequence = [];
    for (const s of [...seasons].reverse()) {
        const seen = new Set();
        for (const r of data[String(s)]) if (keep(r)) seen.add(sessionKey(r));
        [...seen].sort((a, b) => sectionOrder(a) - sectionOrder(b)).forEach(k => sequence.push([s, k]));
    }

    const present = new Map();
    for (const r of rows) present.set(sessionKey(r), (present.get(sessionKey(r)) || 0) + 1);
    const keys = [...present.keys()].sort((a, b) => sectionOrder(a) - sectionOrder(b));
    const session = keys.includes(params.get('session')) ? params.get('session') : '';
    const shown = session ? keys.filter(k => k === session) : keys;
    const option = (value, label, selected) => `<option value="${value}"${selected ? ' selected' : ''}>${label}</option>`;
    const href = (s, ses, t = type) => `#/transactions?season=${s}${ses ? `&session=${ses}` : ''}${t ? `&type=${t}` : ''}`;

    // with a session chosen the buttons step through sessions; on "All" they step through seasons
    const at = session ? sequence.findIndex(([s, k]) => s === season && k === session) : -1;
    const withMoves = [...new Set(sequence.map(([s]) => s))];       // seasons that have a matching move, oldest first
    const before = withMoves.filter(x => x < season), after = withMoves.filter(x => x > season);
    const prev = session ? sequence[at - 1] : (before.length ? [before[before.length - 1], ''] : undefined);
    const next = session ? sequence[at + 1] : (after.length ? [after[0], ''] : undefined);
    const nav = (target, text) => target
        ? `<a class="box-button" href="${href(target[0], target[1])}">${text}</a>`
        : `<span class="box-button box-disabled">${text}</span>`;

    container.innerHTML = `
        <h2 class="section-title">Transactions</h2>
        <div class="controls">
            <span class="control-item">
                <label for="tx-season-select">Season:</label>
                <select id="tx-season-select">${seasons.map(s => option(s, `Season ${s}`, s === season)).join('')}</select>
            </span>
            <span class="control-item">
                <label for="tx-session-select">Session:</label>
                <select id="tx-session-select">${option('', 'All', !session)}${keys.map(k => option(k, sessionLabel(k, season), k === session)).join('')}</select>
            </span>
            <span class="control-item">
                <label for="tx-type-select">Type:</label>
                <select id="tx-type-select">${option('', 'All', !type)}${Object.entries(TYPE_FILTERS).map(([k, v]) => option(k, v[0], k === type)).join('')}</select>
            </span>
            <span class="control-item">${nav(prev, '&lt; Prev')}${nav(next, 'Next &gt;')}</span>
        </div>
        ${shown.length ? shown.map(k => section(rows.filter(r => sessionKey(r) === k), k, season)).join('') : '<p>No matching moves this season.</p>'}`;

    const go = (s, ses, t) => { window.location.hash = href(s, ses, t); };
    container.querySelector('#tx-season-select').addEventListener('change', e => go(e.target.value, '', type));
    container.querySelector('#tx-session-select').addEventListener('change', e => go(season, e.target.value, type));
    container.querySelector('#tx-type-select').addEventListener('change', e => go(season, session, e.target.value));
}

// A player's own moves, oldest first, for the bottom of his stats page ('' if he has none).
export async function playerTransactionsHtml(playerId) {
    const data = await loadTransactions();
    const lines = [];
    const trades = new Map();           // trade id -> every row of the trade, players and picks
    for (const rows of Object.values(data)) for (const x of rows) if (x.t === 'trade' && x.tr) (trades.get(x.tr) || trades.set(x.tr, []).get(x.tr)).push(x);
    for (const season of Object.keys(data).map(Number).sort((a, b) => a - b)) {
        for (const r of data[String(season)]) {
            if (r.pid !== playerId || r.asset) continue;
            lines.push(`<li class="tx-line">${r.lab.replace(/(^|\s)([a-z])/g, (m, sp, c) => sp + c.toUpperCase())}: ${sentence(r, season, true, r.t === 'trade' ? trades.get(r.tr) : null)}</li>`);
        }
    }
    return lines.length ? `<h2 class="section-title">Transactions</h2><ul class="tx-list">${lines.join('')}</ul>` : '';
}
