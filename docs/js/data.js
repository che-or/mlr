import { state } from './state.js';
import { LEAGUES_WITH_CAREER, LEAGUES_WITH_BREAKDOWNS } from './constants.js';

// Derive the docs/ root from this module's own URL so paths work regardless
// of which directory the server is rooted at.
// This file is at docs/js/data.js, so one level up is docs/.
const ROOT      = new URL('..', import.meta.url).href.replace(/\/$/, '');
const DATA      = ROOT + '/data';
const GENERATED = ROOT + '/generated';

// ── File path registry ───────────────────────────────────────────────────────

function statPath(league, type) {
    // type: 'hitting' | 'pitching' | 'team_hitting' | 'team_pitching'
    //       'career_hitting' | 'career_pitching'
    //       'hitting_by_team' | 'pitching_by_team'
    //       'hitting_by_type' | 'pitching_by_type'
    //       'hitting_by_team_type' | 'pitching_by_team_type'
    //       'hitting_type_splits' | 'pitching_type_splits'
    //       'hitting_by_position' | 'career_hitting_by_position'
    //       'career_hitting_by_team_position' | 'career_hitting_by_order' |
    //       'career_hitting_by_outs' | 'career_hitting_by_base_state' |
    //       'career_pitching_by_outs' | 'career_pitching_by_base_state' |
    //       'career_hitting_by_inning' | 'career_pitching_by_inning' |
    //       'career_hitting_by_home_away' | 'career_pitching_by_home_away' |
    //       'career_hitting_by_hand' | 'career_pitching_by_hand' |
    //       'career_pitching_by_type_bonus' (MLR / MLR playoffs only)
    const map = {
        hitting:               `${GENERATED}/${league}_hitting_stats.json`,
        pitching:              `${GENERATED}/${league}_pitching_stats.json`,
        team_hitting:          `${GENERATED}/${league}_team_hitting_stats.json`,
        team_pitching:         `${GENERATED}/${league}_team_pitching_stats.json`,
        career_hitting:        `${GENERATED}/${league}_career_hitting_stats.json`,
        career_pitching:       `${GENERATED}/${league}_career_pitching_stats.json`,
        hitting_by_team:       `${GENERATED}/${league}_hitting_stats_by_team.json`,
        pitching_by_team:      `${GENERATED}/${league}_pitching_stats_by_team.json`,
        hitting_by_type:       `${GENERATED}/${league}_hitting_stats_by_type.json`,
        pitching_by_type:      `${GENERATED}/${league}_pitching_stats_by_type.json`,
        hitting_by_team_type:  `${GENERATED}/${league}_hitting_stats_by_team_type.json`,
        pitching_by_team_type: `${GENERATED}/${league}_pitching_stats_by_team_type.json`,
        franchise_hitting:     `${GENERATED}/${league}_franchise_hitting_stats.json`,
        franchise_pitching:    `${GENERATED}/${league}_franchise_pitching_stats.json`,
        hitting_vs_team:       `${GENERATED}/${league}_hitting_stats_vs_team.json`,
        pitching_vs_team:      `${GENERATED}/${league}_pitching_stats_vs_team.json`,
        hitting_type_splits:   `${GENERATED}/${league}_hitting_type_splits.json`,
        pitching_type_splits:  `${GENERATED}/${league}_pitching_type_splits.json`,
        hitting_by_position:   `${GENERATED}/${league}_hitting_stats_by_position.json`,
        career_hitting_by_position:      `${GENERATED}/${league}_career_hitting_by_position.json`,
        career_hitting_by_team_position: `${GENERATED}/${league}_career_hitting_by_team_position.json`,
        career_hitting_by_outs:          `${GENERATED}/${league}_career_hitting_by_outs.json`,
        career_hitting_by_base_state:    `${GENERATED}/${league}_career_hitting_by_base_state.json`,
        career_pitching_by_outs:         `${GENERATED}/${league}_career_pitching_by_outs.json`,
        career_pitching_by_base_state:   `${GENERATED}/${league}_career_pitching_by_base_state.json`,
        career_hitting_by_inning:        `${GENERATED}/${league}_career_hitting_by_inning.json`,
        career_pitching_by_inning:       `${GENERATED}/${league}_career_pitching_by_inning.json`,
        career_hitting_by_home_away:     `${GENERATED}/${league}_career_hitting_by_home_away.json`,
        career_pitching_by_home_away:    `${GENERATED}/${league}_career_pitching_by_home_away.json`,
        career_pitching_by_type_bonus:   `${GENERATED}/${league}_career_pitching_by_type_bonus.json`,
        career_hitting_by_hand:          `${GENERATED}/${league}_career_hitting_by_hand.json`,
        career_pitching_by_hand:         `${GENERATED}/${league}_career_pitching_by_hand.json`,
        career_hitting_by_order:         `${GENERATED}/${league}_career_hitting_by_order.json`,
    };
    return map[type] || null;
}

// ── Core data (loaded once on startup) ───────────────────────────────────────

export async function loadCoreData() {
    const [
        allPlayers,
        glossary,
        typeDefinitions,
        awards,
        milrAwards,
        logoOverrides,
        bannedPlayers,
        mlrTeamHistory,
        milrTeamHistory,
        fcbTeamHistory,
        ecoTeamHistory,
        nprTeamHistory,
        llrTeamHistory,
        wbcTeamHistory,
        gibTeamHistory,
        mlrDivisions,
        milrDivisions,
        fcbDivisions,
        ecoDivisions,
        nprDivisions,
        llrDivisions,
        wbcDivisions,
        gibDivisions,
        fcbChampions,
    ] = await Promise.all([
        fetch(`${GENERATED}/all_players.json`).then(r => r.json()),
        fetch(`${ROOT}/glossary.json`).then(r => r.json()),
        fetch(`${DATA}/type_definitions.json`).then(r => r.json()),
        fetch(`${DATA}/mlr_awards.json`).then(r => r.json()),
        fetch(`${DATA}/milr_awards.json`).then(r => r.json()),
        fetch(`${DATA}/logo_overrides.json`).then(r => r.json()),
        fetch(`${DATA}/banned_players.json`).then(r => r.json()),
        fetch(`${DATA}/mlr_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/milr_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/fcb_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/eco_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/npr_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/llr_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/wbc_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/gib_team_history.json`).then(r => r.json()),
        fetch(`${DATA}/mlr_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/milr_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/fcb_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/eco_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/npr_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/llr_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/wbc_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/gib_divisions.json`).then(r => r.json()),
        fetch(`${DATA}/fcb_champions.json`).then(r => r.json()),
    ]);

    state.allPlayers = allPlayers;
    state.glossary = glossary;
    state.typeDefinitions = typeDefinitions;
    state.awards = awards;
    state.milrAwards = milrAwards;
    state.logoOverrides = logoOverrides;
    state.bannedIds = new Set(bannedPlayers);
    state.teamHistory.mlr = mlrTeamHistory;
    state.teamHistory.milr = milrTeamHistory;
    state.teamHistory.fcb = fcbTeamHistory;
    state.teamHistory.eco = ecoTeamHistory;
    state.teamHistory.npr = nprTeamHistory;
    state.teamHistory.llr = llrTeamHistory;
    state.teamHistory.wbc = wbcTeamHistory;
    state.teamHistory.gib = gibTeamHistory;
    state.divisions.mlr = mlrDivisions;
    state.divisions.milr = milrDivisions;
    state.divisions.fcb = fcbDivisions;
    state.divisions.eco = ecoDivisions;
    state.divisions.npr = nprDivisions;
    state.divisions.llr = llrDivisions;
    state.divisions.wbc = wbcDivisions;
    state.divisions.gib = gibDivisions;
    state.fcbChampions = fcbChampions;

    buildPlayerMap();
    buildSeasonsWithStats();
}

// ── Lazy stat loader ─────────────────────────────────────────────────────────

// Returns cached data if already loaded; otherwise fetches and caches.
// key is e.g. "mlr_hitting", "milr_career_pitching", "mlr_hitting_by_team"
const pendingStats = new Map(); // downloads still in progress, by key

export async function loadStats(league, type) {
    const key = `${league}_${type}`;
    if (pendingStats.has(key)) return pendingStats.get(key);
    if (state.loaded.has(key)) return state.stats[key];

    const path = statPath(league, type);
    if (!path) throw new Error(`No path known for ${key}`);

    state.loaded.add(key);
    const request = fetch(path)
        .then(r => r.json())
        .then(data => {
            state.stats[key] = data;
            return data;
        })
        .catch(err => {
            state.loaded.delete(key); // allow retry on failure
            throw err;
        })
        .finally(() => pendingStats.delete(key));
    pendingStats.set(key, request);
    return request;
}

// Convenience: load both hitting and pitching for a league at once
export async function loadLeaguePair(league) {
    return Promise.all([loadStats(league, 'hitting'), loadStats(league, 'pitching')]);
}

// Load all stat types for a league that the player page needs
export async function loadForPlayerPage(league) {
    const types = ['hitting', 'pitching'];
    if (LEAGUES_WITH_CAREER.includes(league)) {
        types.push('career_hitting', 'career_pitching');
    }
    if (LEAGUES_WITH_BREAKDOWNS.includes(league)) {
        types.push('hitting_by_team', 'pitching_by_team', 'hitting_by_type', 'pitching_by_type');
    }
    return Promise.all(types.map(t => loadStats(league, t)));
}

// Load team stats for the teams view
export async function loadTeamStats(league) {
    return Promise.all([loadStats(league, 'team_hitting'), loadStats(league, 'team_pitching')]);
}

export async function loadDraftHistory() {
    if (state.draftHistory) return state.draftHistory;
    const data = await fetch(`${DATA}/draft_history.json`).then(r => r.json());
    state.draftHistory = data;
    return data;
}

export async function loadAchievements(league) {
    const key = `${league}_achievements`;
    if (state.loaded.has(key)) return state.achievements[league];
    state.loaded.add(key);
    try {
        const data = await fetch(`${GENERATED}/${league}_achievements.json`).then(r => r.json());
        state.achievements[league] = data;
        return data;
    } catch (err) {
        state.loaded.delete(key);
        throw err;
    }
}

export async function loadSingleGameRecords(league) {
    const key = `${league}_single_game_records`;
    if (state.loaded.has(key)) return state.singleGameRecords[league];
    state.loaded.add(key);
    try {
        const data = await fetch(`${GENERATED}/${league}_single_game_records.json`).then(r => r.json());
        state.singleGameRecords[league] = data;
        return data;
    } catch (err) {
        state.loaded.delete(key);
        throw err;
    }
}

// { seasons: { '12': [transaction rows in order] } } - the chronological transaction log (scripts/generate_transactions.py)
export function loadTransactions() {
    if (!state.transactions) {
        state.transactions = fetch(`${GENERATED}/transactions.json`, { cache: 'no-cache' }).then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        }).then(d => d.seasons).catch(err => { state.transactions = null; throw err; });
    }
    return state.transactions;
}

// { seasons: [{ league, season, games, hash }] } - which box score files exist
export function loadBoxScoreIndex() {
    if (!state.boxScoreIndex) {
        state.boxScoreIndex = fetch(`${GENERATED}/box_scores/index.json`, { cache: 'no-cache' }).then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        }).catch(err => { state.boxScoreIndex = null; throw err; });
    }
    return state.boxScoreIndex;
}

// { seasons: [{ league, season, plays, hash }] } - which plate appearance files exist
export function loadMatchupIndex() {
    if (!state.matchupIndex) {
        state.matchupIndex = fetch(`${GENERATED}/matchups/index.json`, { cache: 'no-cache' }).then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        }).catch(err => { state.matchupIndex = null; throw err; });
    }
    return state.matchupIndex;
}

// { dates: { session: 'YYYY-MM-DD' }, plays: [[...]] } - one season's plate appearances (scripts/generate_matchups.py)
export function loadMatchups(league, season, hash) {
    const key = `${league}_${season}`;
    if (!state.matchups[key]) {
        state.matchups[key] = fetch(`${GENERATED}/matchups/${key}.json?v=${hash}`).then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        }).catch(err => { delete state.matchups[key]; throw err; });
    }
    return state.matchups[key];
}

// { games: [{ id, s, a, h, ar, hr, w? }] } - one season's schedule with final scores, or no games if none was built
export function loadSchedule(league, season) {
    const key = `${league}_${season}`;
    if (!state.schedules[key]) {
        state.schedules[key] = fetch(`${GENERATED}/schedules/${key}.json`)
            .then(r => r.ok ? r.json() : { games: [] })
            .then(d => d.games)
            .catch(() => { delete state.schedules[key]; return []; });
    }
    return state.schedules[key];
}

// { player ID: [league, season, session, team, opponent, 'H'|'A', game ID] } - each player's first MLR game
export async function loadMlrDebuts() {
    if (!state.mlrDebuts) {
        state.mlrDebuts = await fetch(`${GENERATED}/mlr_debuts.json`).then(r => r.json());
    }
    return state.mlrDebuts;
}

// All games of one league season. The index hash in the URL stops browsers serving a stale file.
export function loadBoxScores(league, season, hash) {
    const key = `${league}_${season}`;
    if (!state.boxScores[key]) {
        state.boxScores[key] = fetch(`${GENERATED}/box_scores/${key}.json?v=${hash}`).then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
        }).then(d => d.games).catch(err => { delete state.boxScores[key]; throw err; });
    }
    return state.boxScores[key];
}

export async function loadStreakRecords() {
    const key = 'mlr_streak_records';
    if (state.loaded.has(key)) return state.streakRecords;
    state.loaded.add(key);
    try {
        const data = await fetch(`${GENERATED}/mlr_streak_records.json`).then(r => r.json());
        state.streakRecords = data;
        return data;
    } catch (err) {
        state.loaded.delete(key);
        throw err;
    }
}

export async function loadPlayoffBrackets(league) {
    const key = `${league}_playoff_brackets`;
    if (state.loaded.has(key)) return state.playoffBrackets[league];
    state.loaded.add(key);
    try {
        const data = await fetch(`${GENERATED}/${league}_playoff_brackets.json`).then(r => r.json());
        state.playoffBrackets[league] = data;
        return data;
    } catch (err) {
        state.loaded.delete(key);
        throw err;
    }
}

// ── Player index helpers ─────────────────────────────────────────────────────

function buildPlayerMap() {
    state.playerMap.clear();
    for (const player of state.allPlayers) {
        const id = player.ID;
        addToMap(player.Name, id);
        const former = player['Former Names'];
        if (Array.isArray(former)) {
            former.forEach(n => addToMap(n, id));
        } else if (former && typeof former === 'string') {
            addToMap(former, id);
        }
    }
}

function addToMap(name, id) {
    if (!name) return;
    const key = name.toLowerCase();
    if (!state.playerMap.has(key)) state.playerMap.set(key, []);
    const arr = state.playerMap.get(key);
    if (!arr.includes(id)) arr.push(id);
}

export function getPlayerById(id) {
    return state.allPlayers.find(p => p.ID === id) || null;
}

// ── Banned players ───────────────────────────────────────────────────────────

export function isBanned(id) {
    return state.bannedIds.has(id);
}

// True when this player's name should be masked (mode active and player banned)
export function isHidden(id) {
    return state.hideBanned && state.bannedIds.has(id);
}

// Name to show for a player anywhere except their own player page.
// fallbackName is used when the ID isn't in allPlayers (e.g. a raw stats-row Name).
export function displayName(id, fallbackName) {
    if (isHidden(id)) return `#${id}`;
    return getPlayerById(id)?.Name || fallbackName || `#${id}`;
}

export function loadHideBanned() {
    try {
        state.hideBanned = localStorage.getItem('hideBanned') === 'true';
    } catch (_) {
        state.hideBanned = false;
    }
}

export function loadUseMlrLogos() {
    try {
        state.useMlrLogos = localStorage.getItem('useMlrLogos') !== 'false';
    } catch (_) {
        state.useMlrLogos = true;
    }
}

export function setUseMlrLogos(value) {
    state.useMlrLogos = !!value;
    try {
        localStorage.setItem('useMlrLogos', state.useMlrLogos ? 'true' : 'false');
    } catch (_) { /* storage unavailable; mode lasts for this page load only */ }
}

export function setHideBanned(value) {
    state.hideBanned = !!value;
    try {
        localStorage.setItem('hideBanned', state.hideBanned ? 'true' : 'false');
    } catch (_) { /* storage unavailable; mode lasts for this page load only */ }
}

// Lower case with straight quotes, so typing " or ' also finds names written with curly ones
export function searchKey(text) {
    return text.toLowerCase().replace(/[\u201C\u201D]/g, '"').replace(/[\u2018\u2019]/g, "'");
}

// Search player map — returns array of matching player objects.
// In hide-banned mode, banned players are excluded from name matches
// (they can still be found by typing their full ID).
export function searchPlayers(query) {
    if (!query) return [];
    const q = searchKey(query);
    const matchedIds = new Set();
    for (const [name, ids] of state.playerMap) {
        if (searchKey(name).includes(q)) ids.forEach(id => { if (!isHidden(id)) matchedIds.add(id); });
    }
    return [...matchedIds].map(id => getPlayerById(id)).filter(Boolean);
}

// ── Seasons with stats ───────────────────────────────────────────────────────

// Derives the sorted list of MLR seasons that have real data (not sub-rows).
// Called after hitting stats are loaded; stored in state.seasonsWithStats.
export function buildSeasonsWithStats() {
    const mlrSeasons = state.divisions.mlr || {};
    state.seasonsWithStats = Object.keys(mlrSeasons).sort((a, b) => {
        const na = parseInt(a.slice(1)), nb = parseInt(b.slice(1));
        return na - nb;
    });
}
