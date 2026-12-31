import { state } from '../state.js';
import { loadStats, searchPlayers, getPlayerById, displayName, loadDraftHistory, loadMlrDebuts, loadBoxScoreIndex, loadPlayoffBrackets } from '../data.js';
import { formatStat, parseSortValue, getSeasonSort, getFranchiseKey, getMlrLogo, getMlrLogoPair, getMilrTeamName, getMilrLogoPair, getFcbTeamName, getHistoricalLogoPair, setStickyColumnOffsets, recordFranchiseKey, makeLogoImg, getLogoPair, getPlayerDefaultLogoOverride, getSessionAlias } from '../utils.js';
import { STAT_DEFINITIONS, STAT_DESCRIPTIONS, VS_TEAM_STAT_DEFINITIONS, LEAGUES_WITH_CAREER, LEAGUES_WITH_SPLITS, LEAGUES_WITH_VS_TEAM, LEAGUES_WITH_TEAM_TOTALS, COUNTING_STATS } from '../constants.js';
import { getPlayerAwards, getPlayerChampionships } from './awards.js';
import { playerTransactionsHtml } from './transactions.js';
import { computeLeagueLeaders, isMultiType } from '../leaders.js';

const LOWER_BETTER_PITCH = new Set(['ERA', 'FIP', 'WHIP', 'H6', 'HR6', 'BB6', 'RE24', 'HR%', 'BB%', 'ERA-', 'FB%']);
// Innings are whole, so pitching by inning also has innings pitched and earned run stats
const INNING_PITCHING_COLUMNS = ['WAR', 'ERA', 'G', 'IP', 'BF', 'H', 'ER', 'HR', 'SB', 'CS', 'BB', 'IBB', 'Auto BB',
    'SO', 'DP', 'BA', 'OBP', 'SLG', 'OPS', 'ERA-'];
const LOWER_BETTER_BAT = new Set(['K%', 'GB%', 'GB/FB', 'Avg Diff']);

const POSITION_NAMES = {
    'C':   'Catcher',
    '1B':  'First Baseman',
    '2B':  'Second Baseman',
    '3B':  'Third Baseman',
    'SS':  'Shortstop',
    'LF':  'Left Fielder',
    'CF':  'Center Fielder',
    'RF':  'Right Fielder',
    'OF':  'Outfielder',
    'P':   'Pitcher',
    'DH':  'Designated Hitter',
    'PH':  'Pinch Hitter',
    'SP':  'Starting Pitcher',
    'RP':  'Relief Pitcher',
};

// Leagues shown as collapsible toggles after MLR, in display order.
// playoffKey: the corresponding playoff league key, if one exists.
const TOGGLE_LEAGUES = [
    { key: 'milr',  label: 'MiLR', storageKey: 'milrStatsVisible', playoffKey: 'milr_playoff' },
    { key: 'fcb',   label: 'FCB',  storageKey: 'fcbStatsVisible'  },
    { key: 'gib',   label: 'GIB',  storageKey: 'gibStatsVisible'  },
    { key: 'eco',   label: 'ECO',  storageKey: 'ecoStatsVisible'  },
    { key: 'npr',   label: 'NPR',  storageKey: 'nprStatsVisible'  },
    { key: 'llr',   label: 'LLR',  storageKey: 'llrStatsVisible'  },
    { key: 'wbc',   label: 'WBC',  storageKey: 'wbcStatsVisible'  },
];

// ── Search ────────────────────────────────────────────────────────────────────

export function initPlayerSearch() {
    const input       = document.getElementById('player-search');
    const suggestions = document.getElementById('player-suggestions');

    input.addEventListener('input', () => {
        const q = input.value.trim();
        if (/^\d+$/.test(q)) {
            const p = getPlayerById(parseInt(q));
            if (p) { showSuggestions([p], suggestions); return; }
        }
        if (q.length < 2) { suggestions.style.display = 'none'; return; }
        showSuggestions(searchPlayers(q).slice(0, 10), suggestions);
    });

    suggestions.addEventListener('click', e => {
        const item = e.target.closest('.suggestion-item');
        if (!item) return;
        input.value = item.dataset.name;
        suggestions.style.display = 'none';
        state.currentPlayerId = parseInt(item.dataset.id);
        displayPlayerPage(state.currentPlayerId);
        // Already on #/stats (the search box only lives on this view), so just sync the
        // permalink in place rather than assigning location.hash - that would push a new
        // history entry and (if it happened to be a no-op, e.g. re-selecting the same
        // player) could fail to re-render.
        history.replaceState(null, '', `#/stats?id=${state.currentPlayerId}`);
    });

    document.addEventListener('click', e => {
        if (!e.target.closest('#stats-controls')) suggestions.style.display = 'none';
    });
}

function showSuggestions(players, container) {
    if (!players.length) { container.style.display = 'none'; return; }
    const nameCounts = {};
    const nameOf = p => displayName(p.ID);
    players.forEach(p => { nameCounts[nameOf(p)] = (nameCounts[nameOf(p)] || 0) + 1; });
    container.innerHTML = players.map(p => {
        const name = nameOf(p);
        const label = nameCounts[name] > 1 ? `${name} (#${p.ID})` : name;
        return `<div class="suggestion-item" data-id="${p.ID}" data-name="${name}">${label}</div>`;
    }).join('');
    container.style.display = 'block';
}

// ── Player page ───────────────────────────────────────────────────────────────

// Counts page loads. A load that a newer one has overtaken stops after its awaits, so two loads in flight
// (even of the same player) can't both write to the page.
let latestLoad = 0;

export async function displayPlayerPage(playerId) {
    const load = ++latestLoad;
    const display = document.getElementById('stats-content-display');
    state.currentPlayerId = playerId;
    display.innerHTML = '<p>Loading...</p>';
    delete display.dataset.activeLeague;
    const searchInput = document.getElementById('player-search');
    if (searchInput) searchInput.value = '';

    try {
        // Build full fetch list: MLR core + franchise breakdowns + all toggle leagues
        const fetches = [
            loadStats('mlr',         'hitting'),          loadStats('mlr',         'pitching'),
            loadStats('mlr',         'career_hitting'),   loadStats('mlr',         'career_pitching'),
            loadStats('mlr',         'hitting_by_team'),  loadStats('mlr',         'pitching_by_team'),
            loadStats('mlr',         'team_hitting'),
            loadStats('mlr_playoff', 'hitting'),          loadStats('mlr_playoff', 'pitching'),
            loadStats('mlr_playoff', 'career_hitting'),   loadStats('mlr_playoff', 'career_pitching'),
            loadStats('mlr_playoff', 'hitting_by_team'),  loadStats('mlr_playoff', 'pitching_by_team'),
            loadStats('mlr_playoff', 'team_hitting'),
        ];
        for (const { key, playoffKey } of TOGGLE_LEAGUES) {
            fetches.push(loadStats(key, 'hitting'), loadStats(key, 'pitching'), loadStats(key, 'team_hitting'));
            if (LEAGUES_WITH_CAREER.includes(key)) {
                fetches.push(loadStats(key, 'career_hitting'), loadStats(key, 'career_pitching'));
            }
            if (LEAGUES_WITH_TEAM_TOTALS.includes(key)) {
                fetches.push(loadStats(key, 'hitting_by_team'), loadStats(key, 'pitching_by_team'));
            }
            if (playoffKey) {
                fetches.push(loadStats(playoffKey, 'hitting'), loadStats(playoffKey, 'pitching'), loadStats(playoffKey, 'team_hitting'));
                if (LEAGUES_WITH_CAREER.includes(playoffKey)) {
                    fetches.push(loadStats(playoffKey, 'career_hitting'), loadStats(playoffKey, 'career_pitching'));
                }
            }
        }
        // the draft and debut lines are extras: the page still loads without them
        fetches.push(loadDraftHistory().catch(() => null), loadMlrDebuts().catch(() => null), loadPlayoffBrackets('mlr').catch(() => null), loadPlayoffBrackets('milr').catch(() => null));
        const boxIndexLoad = loadBoxScoreIndex().catch(() => null);
        await Promise.all(fetches);
        const boxIndex = await boxIndexLoad;
        if (load !== latestLoad) return;

        const player = getPlayerById(playerId);
        if (!player) { display.innerHTML = '<p>Player not found.</p>'; return; }

        // MLR season stats
        const mlrH = filterPlayer(state.stats['mlr_hitting']  || [], playerId);
        const mlrP = filterPlayer(state.stats['mlr_pitching'] || [], playerId);
        attachCareerRow(mlrH, 'mlr_career_hitting',  playerId);
        attachCareerRow(mlrP, 'mlr_career_pitching', playerId);
        attachFranchiseRows(mlrH, 'mlr_hitting_by_team',  playerId);
        attachFranchiseRows(mlrP, 'mlr_pitching_by_team', playerId);

        const mlrPoH = filterPlayer(state.stats['mlr_playoff_hitting']  || [], playerId);
        const mlrPoP = filterPlayer(state.stats['mlr_playoff_pitching'] || [], playerId);
        attachCareerRow(mlrPoH, 'mlr_playoff_career_hitting',  playerId);
        attachCareerRow(mlrPoP, 'mlr_playoff_career_pitching', playerId);
        attachFranchiseRows(mlrPoH, 'mlr_playoff_hitting_by_team',  playerId);
        attachFranchiseRows(mlrPoP, 'mlr_playoff_pitching_by_team', playerId);

        const hasMLR = mlrH.length || mlrP.length;
        const primaryRole = determinePrimaryRole(mlrH, mlrP);

        // Build header
        display.innerHTML = buildHeader(player, playerId, mlrH, mlrP,
            [...filterPlayer(state.stats['fcb_hitting']  || [], playerId),
             ...filterPlayer(state.stats['fcb_pitching'] || [], playerId)],
            [...filterPlayer(state.stats['npr_hitting']  || [], playerId),
             ...filterPlayer(state.stats['npr_pitching'] || [], playerId)],
            [...filterPlayer(state.stats['wbc_hitting']  || [], playerId),
             ...filterPlayer(state.stats['wbc_pitching'] || [], playerId)],
            [...filterPlayer(state.stats['milr_hitting']  || [], playerId),
             ...filterPlayer(state.stats['milr_pitching'] || [], playerId)],
            boxIndex);

        // League tabs: MLR first, then other leagues in order
        const leagues = [];
        if (hasMLR || mlrPoH.length || mlrPoP.length) {
            leagues.push({ key: 'mlr', label: 'MLR', regH: mlrH, regP: mlrP, poH: mlrPoH, poP: mlrPoP, regLeague: 'mlr', poLeague: 'mlr_playoff' });
        }

        for (const { key, label, playoffKey } of TOGGLE_LEAGUES) {
            const lgH = filterPlayer(state.stats[`${key}_hitting`]  || [], playerId);
            const lgP = filterPlayer(state.stats[`${key}_pitching`] || [], playerId);
            if (!lgH.length && !lgP.length) continue;

            if (LEAGUES_WITH_CAREER.includes(key)) {
                attachCareerRow(lgH, `${key}_career_hitting`,  playerId);
                attachCareerRow(lgP, `${key}_career_pitching`, playerId);
            }
            if (LEAGUES_WITH_TEAM_TOTALS.includes(key)) {
                attachFranchiseRows(lgH, `${key}_hitting_by_team`,  playerId);
                attachFranchiseRows(lgP, `${key}_pitching_by_team`, playerId);
            }

            let poH = [], poP = [];
            if (playoffKey) {
                poH = filterPlayer(state.stats[`${playoffKey}_hitting`]  || [], playerId);
                poP = filterPlayer(state.stats[`${playoffKey}_pitching`] || [], playerId);
                if (LEAGUES_WITH_CAREER.includes(playoffKey)) {
                    attachCareerRow(poH, `${playoffKey}_career_hitting`,  playerId);
                    attachCareerRow(poP, `${playoffKey}_career_pitching`, playerId);
                }
            }

            leagues.push({ key, label, regH: lgH, regP: lgP, poH, poP, regLeague: key, poLeague: playoffKey || null });
        }

        if (leagues.length > 0) {
            buildLeagueTabGrid(display, leagues, primaryRole);
        }

        // the player's transactions: an extra, so the page still loads without them
        try {
            const tx = await playerTransactionsHtml(playerId);
            if (load !== latestLoad) return;
            if (tx) display.insertAdjacentHTML('beforeend', `<div class="player-transactions">${tx}</div>`);
        } catch (_) { /* no transactions file */ }

        wireTeamLinks(display);
        display.querySelectorAll('.stats-table').forEach(makeTableSortable);
        setStickyColumnOffsets();
    } catch (err) {
        console.error(err);
        if (load !== latestLoad) return;
        display.innerHTML = '<p>Failed to load player stats.</p>';
    }
}

// ── Header ────────────────────────────────────────────────────────────────────

function buildHeader(player, playerId, mlrH, mlrP, fcbH, nprH, wbcH, milrH, boxIndex) {
    const logo = resolvePlayerLogo(playerId, mlrH, mlrP, fcbH, nprH, wbcH, milrH);

    let html = `<h2 class="section-title">`;
    if (logo) html += makeLogoImg(logo.dark, logo.light, 'player-team-logo') + ' ';
    html += `${player.Name}</h2>`;
    html += `<p class="player-id-display">Player ID: ${playerId}</p>`;

    const formerNames = player['Former Names'];
    const formerArr = Array.isArray(formerNames) ? formerNames : (formerNames ? [formerNames] : []);
    if (formerArr.length) {
        html += `<p class="former-names">Formerly known as: ${formerArr.join(', ')}</p>`;
    }

    // Awards
    const awards = [...getPlayerAwards(playerId), ...getPlayerChampionships(playerId)];
    if (awards.length) {
        html += '<div class="awards-container">';
        awards.forEach(award => {
            const seasonTitle = award.seasons?.length ? ` title="${award.seasons.join(', ')}"` : '';
            if (award.href) {
                html += `<a href="${award.href}"><div class="award-box ${award.cls}"${seasonTitle}>${award.text}</div></a>`;
            } else if (award.cls === 'award-hof') {
                html += `<a href="#/hof"><div class="award-box ${award.cls}"${seasonTitle}>${award.text}</div></a>`;
            } else if (award.seasons?.length) {
                const last = award.seasons[award.seasons.length - 1];
                const params = [];
                if (award.siteLeague && award.siteLeague !== 'mlr') params.push(`league=${award.siteLeague}`);
                if (award.conf) params.push(`conf=${award.conf}`);
                const lgParam = params.length ? '&' + params.join('&') : '';
                html += `<a href="#/awards?season=${last}${lgParam}"><div class="award-box ${award.cls}"${seasonTitle}>${award.text}</div></a>`;
            } else {
                html += `<div class="award-box ${award.cls}"${seasonTitle}>${award.text}</div>`;
            }
        });
        html += '</div>';
    }

    // Player info — spell out position fully
    const td = state.typeDefinitions;
    const pos  = player.Position;
    const hand = player.Handedness;
    const batType = player['Batting Type'];
    const pitType = player['Pitching Type'];
    const isPitcher     = pos === 'P';
    const isPinchHitter = pos === 'PH';

    let infoHtml = '';
    if (pos)  infoHtml += `<p><strong>Position:</strong> ${POSITION_NAMES[pos] || pos}</p>`;
    if (hand) infoHtml += `<p><strong>Handedness:</strong> ${hand}</p>`;
    // Show batting type for everyone except pure pitchers
    if (!isPitcher && batType && td.batting?.[batType]) {
        infoHtml += `<p><strong>Batting:</strong> ${td.batting[batType]}</p>`;
    }
    // Show pitching type for pitchers and pinch hitters (who also pitch)
    if ((isPitcher || isPinchHitter) && pitType && pitType !== 'POS' && td.pitching?.[pitType]) {
        infoHtml += `<p><strong>Pitching:</strong> ${td.pitching[pitType]}</p>`;
    }
    const draft = draftLine(playerId);
    const debut = debutLine(playerId, boxIndex);
    if (draft || debut) {
        infoHtml += '<div class="player-info-extra">';
        if (draft) infoHtml += `<p><strong>Draft:</strong> ${draft}</p>`;
        if (debut) infoHtml += `<p><strong>MLR Debut:</strong> ${debut}</p>`;
        infoHtml += '</div>';
    }
    if (infoHtml) html += `<div class="player-info">${infoHtml}</div>`;

    return html;
}

// Every time the player was drafted (some were drafted more than once), oldest first: "S3 Round 2, Pick 5 (PHI)".
function draftLine(playerId) {
    const history = state.draftHistory;
    if (!history) return '';
    const picks = [];
    for (const season of Object.keys(history).map(Number).sort((a, b) => a - b)) {
        for (const round of Object.keys(history[season]).map(Number).sort((a, b) => a - b)) {
            history[season][round].forEach((pick, i) => {
                if (pick.id === playerId) {
                    picks.push(`<a href="#/draft?season=${season}">S${season} Round ${round}, Pick ${i + 1} (${getSessionAlias('mlr', `S${season}`, 0, pick.team)?.abbr ?? pick.team})</a>`);
                }
            });
        }
    }
    return picks.join('; ');
}

const PLAYOFF_ROUND_NAMES = { WC: 'Wild Card', DS: 'Division Series', CS: 'Championship Series', PC: 'Paper Cup' };

// The player's first MLR game, linked to its box score where there is one: "S5.3 vs LAA".
function debutLine(playerId, boxIndex) {
    const debut = state.mlrDebuts?.[playerId];
    if (!debut) return '';
    const [league, season, session, , opponent, side, game] = debut;
    const when = league === 'mlr_playoff' ? `${season} ${PLAYOFF_ROUND_NAMES[session] || 'Playoffs'}` : `${season}.${session}`;
    const label = `${when} ${side === 'H' ? 'vs' : '@'} ${opponent}`;
    const hasBox = boxIndex?.seasons?.some(e => e.league === league && e.season === season && e.ids?.includes(game));
    return hasBox ? `<a href="#/scores?league=${league}&season=${season}&game=${game}">${label}</a>` : label;
}


function resolvePlayerLogo(playerId, mlrH, mlrP, fcbH, nprH, wbcH, milrH) {
    const override = getPlayerDefaultLogoOverride(playerId);
    if (override) {
        // Either a direct image path (for a logo with no real team behind it),
        // or a { league, franchise, season } triple resolved like any other logo.
        if (override.image) return { dark: override.image, light: override.light || override.image };
        const pair = getLogoPair(override.league, override.franchise, override.season);
        if (pair) return pair;
    }

    const lastSeason = rows => (rows || [])
        .filter(r => !r.is_sub_row && r['Display Season']?.startsWith('S'))
        .sort((a, b) => getSeasonSort(b['Display Season']) - getSeasonSort(a['Display Season']))[0];

    // MLR
    const lastMLR = [
        ...mlrH.filter(r => !r.is_sub_row && r['Display Season']?.startsWith('S')),
        ...mlrP.filter(r => !r.is_sub_row && r['Display Season']?.startsWith('S')),
    ].sort((a, b) =>
        getSeasonSort(b['Display Season']) - getSeasonSort(a['Display Season']) ||
        (b['Last Session'] || 0) - (a['Last Session'] || 0)
    )[0];
    if (lastMLR) {
        const fk = recordFranchiseKey(lastMLR);
        return getMlrLogoPair(fk, lastMLR['Display Season']);
    }

    // FCB
    const lastFCB = lastSeason(fcbH);
    if (lastFCB) {
        const season = state.teamHistory.fcb[lastFCB['Display Season']] || {};
        const entry  = season[lastFCB.Team];
        if (entry?.logo_dark) return { dark: entry.logo_dark, light: entry.logo_light };
    }

    // NPR
    const lastNPR = lastSeason(nprH);
    if (lastNPR) {
        const pair = getHistoricalLogoPair('npr', lastNPR.Team, lastNPR['Display Season']);
        if (pair) return pair;
    }

    // WBC
    const lastWBC = lastSeason(wbcH);
    if (lastWBC) {
        const pair = getHistoricalLogoPair('wbc', lastWBC.Team, lastWBC['Display Season']);
        if (pair) return pair;
    }

    // MiLR
    const lastMiLR = lastSeason(milrH);
    if (lastMiLR) {
        // a multi-team season row has Team = "2TM"; this resolves it to the last team played for
        const pair = getMilrLogoPair(recordFranchiseKey(lastMiLR), lastMiLR['Display Season']);
        if (pair) return pair;
    }

    return null;
}

// ── Row attachment ────────────────────────────────────────────────────────────

function attachCareerRow(rows, cacheKey, playerId) {
    const career = (state.stats[cacheKey] || []).find(r => r.ID === playerId);
    if (career) {
        rows.push({ ...career, 'Display Season': 'Career', Team: '', Franchise: '', is_sub_row: false });
    }
}

// Franchise rows: one per franchise the player appeared for (multi-team entries excluded)
function attachFranchiseRows(rows, cacheKey, playerId) {
    const byTeam = (state.stats[cacheKey] || []).filter(r =>
        r.ID === playerId && r.Franchise && !/^\d+TM$/.test(r.Franchise)
    );
    for (const r of byTeam) {
        rows.push({ ...r, 'Display Season': 'Franchise', Team: r.Franchise, is_sub_row: false });
    }
}

// ── Primary role ──────────────────────────────────────────────────────────────

function determinePrimaryRole(mlrH, mlrP) {
    const seasonH = mlrH.filter(r => r['Display Season']?.startsWith('S') && !r.is_sub_row);
    const seasonP = mlrP.filter(r => r['Display Season']?.startsWith('S') && !r.is_sub_row);

    const lastHS = seasonH.length ? Math.max(...seasonH.map(r => getSeasonSort(r['Display Season']))) : -1;
    const lastPS = seasonP.length ? Math.max(...seasonP.map(r => getSeasonSort(r['Display Season']))) : -1;

    if (lastPS > lastHS) return 'pitcher';
    if (lastHS > lastPS) return 'hitter';
    if (lastHS > 0) {
        const ds   = seasonH.find(r => getSeasonSort(r['Display Season']) === lastHS)?.['Display Season'];
        const recH = seasonH.find(r => r['Display Season'] === ds);
        const recP = seasonP.find(r => r['Display Season'] === ds);
        if (recP && recH) {
            if (recP.G > recH.G) return 'pitcher';
            if (recP.G === recH.G && (recP.BF || 0) > (recH.PA || 0)) return 'pitcher';
        } else if (recP) return 'pitcher';
    }
    return 'hitter';
}

// ── Sorting ───────────────────────────────────────────────────────────────────

// Sort order: regular season rows → career row → franchise rows
function rowScore(r) {
    if (r['Display Season'] === 'Franchise') return 3;
    if (r['Display Season'] === 'Career')    return 2;
    return 0;
}

function sortStats(rows) {
    rows.sort((a, b) => {
        const sa = rowScore(a), sb = rowScore(b);
        if (sa !== sb) return sa - sb;
        if (sa === 3) {
            // Both Franchise: sort by PA/IP desc, then by franchise key
            const pa = (b.PA || b.IP || 0) - (a.PA || a.IP || 0);
            return pa !== 0 ? pa : (a.Team || '').localeCompare(b.Team || '');
        }
        if (sa !== 0) return 0; // Career: only one
        // Regular season rows
        const diff = getSeasonSort(a['Display Season']) - getSeasonSort(b['Display Season']);
        if (diff !== 0) return diff;
        return (a.is_sub_row ? 1 : 0) - (b.is_sub_row ? 1 : 0);
    });
}

// ── League leaders ────────────────────────────────────────────────────────────

const NON_STAT_COLS = new Set(['Display Season', 'Team', 'Batting Type', 'Pitching Type']);
const HITTING_STAT_LIST  = [...new Set(Object.values(STAT_DEFINITIONS.batting).flat())]
    .filter(c => !NON_STAT_COLS.has(c));
const PITCHING_STAT_LIST = [...new Set(Object.values(STAT_DEFINITIONS.pitching).flat())]
    .filter(c => !NON_STAT_COLS.has(c));

const isCountingStat = stat => COUNTING_STATS.includes(stat);

// Memoized per league+type for the whole session — the underlying league data
// doesn't change while the page is loaded, so this is computed once regardless
// of how many different players are viewed.
const leaderCache = new Map();

function getLeagueLeaders(league, isHitting) {
    const key = `${league}:${isHitting}`;
    if (leaderCache.has(key)) return leaderCache.get(key);

    const seasonData = state.stats[`${league}_${isHitting ? 'hitting' : 'pitching'}`] || [];
    const careerData = LEAGUES_WITH_CAREER.includes(league)
        ? (state.stats[`${league}_career_${isHitting ? 'hitting' : 'pitching'}`] || [])
        : [];
    const teamHittingData = state.stats[`${league}_team_hitting`] || [];
    const statList = isHitting ? HITTING_STAT_LIST : PITCHING_STAT_LIST;

    const result = computeLeagueLeaders(seasonData, careerData, teamHittingData, isHitting, statList, league, isCountingStat);
    leaderCache.set(key, result);
    return result;
}

// ── Stats rendering ───────────────────────────────────────────────────────────

function renderLeagueStats(container, label, lgH, lgP, primaryRole, league) {
    const prefix = label ? `${label} ` : '';
    const hasStats = lgH.length || lgP.length;
    const showVsTeam = LEAGUES_WITH_VS_TEAM.includes(league) && hasStats;

    // Splits offered besides vs Team: batting, plus pitching where there is a pitchingStatType.
    const extraSplits = [];
    if (LEAGUES_WITH_SPLITS.includes(league) && hasStats) {
        // the current seasons of these two have no lineup data in their gamelogs
        const note = league === 'mlr' || league === 'milr' ? 'S13 not included.' : undefined;
        extraSplits.push({ label: 'Position', statType: 'career_hitting_by_position', column: 'Pos', note });
        extraSplits.push({ label: 'Lineup Spot', statType: 'career_hitting_by_order', column: 'Lineup Spot', note });
        extraSplits.push({ label: 'Outs', statType: 'career_hitting_by_outs', column: 'Out Count', pitchingStatType: 'career_pitching_by_outs' });
        extraSplits.push({ label: 'Base State', statType: 'career_hitting_by_base_state', column: 'Base State', pitchingStatType: 'career_pitching_by_base_state' });
        extraSplits.push({ label: 'Inning', statType: 'career_hitting_by_inning', column: 'Inning Split', pitchingStatType: 'career_pitching_by_inning', pitchingColumns: INNING_PITCHING_COLUMNS });
        extraSplits.push({ label: 'Home / Away', statType: 'career_hitting_by_home_away', column: 'Home/Away', pitchingStatType: 'career_pitching_by_home_away', pitchingColumns: VS_TEAM_STAT_DEFINITIONS.pitching.filter(c => c !== 'Franchise') });
        extraSplits.push({ label: 'Handedness', statType: 'career_hitting_by_hand', column: 'Hand', pitchingStatType: 'career_pitching_by_hand' });
        extraSplits.push({ label: 'Type', statType: 'hitting_by_type', column: 'Batting Type', pitchingStatType: 'pitching_by_type', pitchingColumn: 'Pitching Type', pitchingColumns: VS_TEAM_STAT_DEFINITIONS.pitching.filter(c => c !== 'Franchise'), subRowStatType: 'career_pitching_by_type_bonus' });
    }

    if (!showVsTeam && !extraSplits.length) {
        if (primaryRole === 'pitcher') {
            if (lgP.length) container.innerHTML += createStatsSection(`${prefix}Pitching Stats`, lgP, true,  league);
            if (lgH.length) container.innerHTML += createStatsSection(`${prefix}Batting Stats`,  lgH, false, league);
        } else {
            if (lgH.length) container.innerHTML += createStatsSection(`${prefix}Batting Stats`,  lgH, false, league);
            if (lgP.length) container.innerHTML += createStatsSection(`${prefix}Pitching Stats`, lgP, true,  league);
        }
        return;
    }

    // A single tab bar switches between the season-by-season tables and the career breakdowns.
    // Each breakdown is lazy-loaded on first switch, since its JSON files can be large and
    // shouldn't be fetched on every page load. With no extra splits, the tab is just "vs Team".
    const tabs = [{
        key: 'splits',
        label: extraSplits.length ? 'Splits' : 'vs Team',
        build: div => buildSplits(div, select, prefix, lgH, lgP, primaryRole, league, extraSplits, showVsTeam),
    }];

    const tabBar = document.createElement('div');
    tabBar.className = 'lt-season-toggle';
    tabBar.innerHTML = '<button class="lt-season-btn active" data-tab="season">Season-by-Season</button>'
        + tabs.map(t => `<button class="lt-season-btn" data-tab="${t.key}">${t.label}</button>`).join('');

    // The split dropdown sits beside the tab bar and only shows while the Splits tab is open
    const picker = document.createElement('label');
    picker.style.display = 'none';
    picker.innerHTML = 'Split: <select>'
        + [...new Set([...(showVsTeam ? ['vs Team'] : []),
            ...(lgH.length ? extraSplits : []).map(sp => sp.label),
            ...(lgP.length ? extraSplits.filter(sp => sp.pitchingStatType) : []).map(sp => sp.label),
        ])].map(l => `<option>${l}</option>`).join('')
        + '</select>';
    const select = picker.querySelector('select');
    // without vs Team, start a pitcher on a split that has pitching
    const firstPitching = !showVsTeam && primaryRole === 'pitcher' && lgP.length && extraSplits.find(sp => sp.pitchingStatType);
    if (firstPitching) select.value = firstPitching.label;

    const tabRow = document.createElement('div');
    tabRow.className = 'split-tab-row';
    tabRow.append(tabBar, picker);
    container.appendChild(tabRow);

    const seasonDiv = document.createElement('div');
    if (primaryRole === 'pitcher') {
        if (lgP.length) seasonDiv.innerHTML += createStatsSection(`${prefix}Pitching Stats`, lgP, true,  league);
        if (lgH.length) seasonDiv.innerHTML += createStatsSection(`${prefix}Batting Stats`,  lgH, false, league);
    } else {
        if (lgH.length) seasonDiv.innerHTML += createStatsSection(`${prefix}Batting Stats`,  lgH, false, league);
        if (lgP.length) seasonDiv.innerHTML += createStatsSection(`${prefix}Pitching Stats`, lgP, true,  league);
    }
    container.appendChild(seasonDiv);

    for (const tab of tabs) {
        tab.div = document.createElement('div');
        tab.div.style.display = 'none';
        container.appendChild(tab.div);
    }

    tabRow.showTab = async key => {
        tabBar.querySelectorAll('.lt-season-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === key));
        seasonDiv.style.display = key === 'season' ? '' : 'none';
        for (const t of tabs) t.div.style.display = key === t.key ? '' : 'none';
        picker.style.display = key === 'splits' && select.options.length > 1 ? '' : 'none';

        const tab = tabs.find(t => t.key === key);
        if (tab && !tab.loaded) {
            tab.loaded = true;
            tab.div.innerHTML = '<p>Loading...</p>';
            try {
                await tab.build(tab.div);
            } catch (err) {
                console.error(err);
                tab.loaded = false;
                tab.div.innerHTML = `<p>Failed to load ${tab.label} stats.</p>`;
            }
        }
        setStickyColumnOffsets();
    };

    // Regular season and postseason have their own copies of these controls; keep them in step
    tabBar.querySelectorAll('.lt-season-btn').forEach(btn => btn.addEventListener('click', () => {
        document.querySelectorAll('.split-tab-row').forEach(row => row.showTab(btn.dataset.tab));
    }));
    select.addEventListener('change', event => {
        if (!event.isTrusted) return; // set by the other copy, below
        document.querySelectorAll('.split-tab-row select').forEach(other => {
            if (other === select || ![...other.options].some(o => o.value === select.value)) return;
            other.value = select.value;
            other.dispatchEvent(new Event('change'));
        });
    });
}

// Career breakdowns: the dropdown picks one split for every section. A side without that split
// (pitching by position or lineup spot) is hidden. Files are only fetched when first needed.
async function buildSplits(container, select, prefix, lgH, lgP, primaryRole, league, extraSplits, showVsTeam) {
    const playerId = state.currentPlayerId;
    const vsTeam = (statType, isPitching) => ({
        label: 'vs Team',
        statType,
        render: data => {
            const rows = data.filter(r => r.ID === playerId);
            const sortField = isPitching ? 'IP' : 'PA';
            rows.sort((a, b) => (b[sortField] || 0) - (a[sortField] || 0));
            return createVsTeamTable(rows, isPitching);
        },
    });

    const sides = [];
    if (lgH.length) sides.push({ name: 'Batting', splits: [
        ...(showVsTeam ? [vsTeam('hitting_vs_team', false)] : []),
        ...extraSplits.map(sp => ({ ...sp, render: data => createSplitTable(data, playerId, sp.column)
            + (sp.note ? `<p class="split-note">${sp.note}</p>` : '') })),
    ] });
    if (lgP.length) sides.push({ name: 'Pitching', splits: [
        ...(showVsTeam ? [vsTeam('pitching_vs_team', true)] : []),
        ...extraSplits.filter(sp => sp.pitchingStatType).map(sp => ({ label: sp.label, statType: sp.pitchingStatType,
            subRowStatType: sp.subRowStatType,
            render: (data, subRows) => createSplitTable(data, playerId, sp.pitchingColumn || sp.column, true, sp.pitchingColumns, subRows) })),
    ] });
    if (primaryRole === 'pitcher') sides.reverse();

    container.innerHTML = sides.map(side =>
        `<div class="stats-section"><h3 class="section-title">${prefix}${side.name} Stats</h3><div class="split-content"></div></div>`
    ).join('');

    let latest = 0;
    const show = async () => {
        const label = select.value;
        const request = ++latest;
        await Promise.all(sides.map(async (side, i) => {
            const section = container.children[i];
            const content = section.querySelector('.split-content');
            const split = side.splits.find(sp => sp.label === label);
            section.hidden = !split;
            if (!split) return;
            content.innerHTML = '<p>Loading...</p>';
            try {
                const [data, subRows] = await Promise.all([loadStats(league, split.statType),
                    split.subRowStatType ? loadStats(league, split.subRowStatType) : null]);
                if (request !== latest) return; // a newer choice was made while this one was loading
                content.innerHTML = split.render(data, subRows);
                content.querySelectorAll('.stats-table').forEach(t => makeTableSortable(t, { sortableTeam: true }));
                setStickyColumnOffsets();
            } catch (err) {
                console.error(err);
                if (request === latest) content.innerHTML = `<p>Failed to load ${label} stats.</p>`;
            }
        }));
    };
    select.addEventListener('change', show);
    await show();
}

// Career batting by position, lineup spot, outs or base state
const POSITION_ORDER = ['P', 'C', '1B', '2B', '3B', 'SS', 'LF', 'CF', 'RF', 'DH', 'PH', 'PR'];

// Base diamonds as in the Glossary's RE24 matrix; the runners for each OBC code are in the label
const BASE_STATES = ['Bases empty', 'Runner on 1st', 'Runner on 2nd', 'Runner on 3rd',
    'Runners on 1st and 2nd', 'Runners on 1st and 3rd', 'Runners on 2nd and 3rd', 'Bases loaded'];
const OCCUPIED_BASES = [[], [1], [2], [3], [1, 2], [1, 3], [2, 3], [1, 2, 3]];
const BASE_POINTS = { 1: '19,9 24,14 19,19 14,14', 2: '12,2 17,7 12,12 7,7', 3: '5,9 10,14 5,19 0,14' };

function baseStateIcon(obc) {
    const bases = [1, 2, 3].map(base => `<polygon points="${BASE_POINTS[base]}" `
        + `fill="${OCCUPIED_BASES[obc].includes(base) ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.5"/>`);
    return `<svg class="base-state-icon" width="24" height="24" viewBox="0 0 24 24" role="img" aria-label="${BASE_STATES[obc]}">`
        + `<title>${BASE_STATES[obc]}</title>${bases.join('')}</svg>`;
}

function typeCell(category, code) {
    return `<span title="${state.typeDefinitions[category]?.[code] || ''}">${code}</span>`;
}

// First-column heading, table title, sort rank and cell content for each split
const SPLIT_COLUMNS = {
    'Pos':         { heading: 'Position', title: 'Position',    rank: v => POSITION_ORDER.indexOf(v) },
    'Lineup Spot': { heading: 'Spot',     title: 'Lineup Spot', rank: Number },
    'Out Count':   { heading: 'Outs',     title: 'Outs',        rank: Number },
    'Base State':  { heading: 'Bases',    title: 'Base State',  rank: Number, cell: v => baseStateIcon(Number(v)) },
    'Inning Split': { heading: 'Inning',  title: 'Inning',      rank: v => v === 'Extra' ? 7 : Number(v) },
    'Home/Away':    { heading: 'Home/Away', title: 'Home / Away', rank: v => v === 'Home' ? 0 : 1 },
    // both hands are labelled; the second column is the opposing player's
    'Hand':         { heading: 'Hand',    title: 'Handedness',  rank: v => v === 'L' ? 0 : 1, opposing: { batting: 'Pitcher Hand', pitching: 'Batter Hand' } },
    // types are ordered by how much they were used (see createSplitTable)
    'Batting Type':  { heading: 'Type', title: 'Type', rank: () => 0, cell: v => typeCell('batting', v) },
    'Pitching Type': { heading: 'Type', title: 'Type', rank: () => 0, cell: v => typeCell('pitching', v) },
};

// Pitching splits: the pitcher's WAR and the batting line against them
const PITCHING_SPLIT_COLUMNS = ['WAR', 'BF', 'H', 'HR', 'SB', 'CS', 'BB', 'IBB', 'Auto BB', 'SO', 'DP',
    'BA', 'OBP', 'SLG', 'OPS', 'GB%', 'FB%', 'RE24'];

function createSplitTable(data, playerId, column, isPitching = false, pitchingColumns = PITCHING_SPLIT_COLUMNS, subRows = null) {
    const { heading, title, rank, cell = v => v, opposing } = SPLIT_COLUMNS[column];
    const second = opposing?.[isPitching ? 'pitching' : 'batting'];
    const labels = second ? [column, second] : [column];
    const usage = isPitching ? 'IP' : 'PA';
    const isType = column.endsWith(' Type');
    let rows = data.filter(r => r.ID === playerId)
        .sort((a, b) => rank(a[column]) - rank(b[column]) || (isType ? b[usage] - a[usage] : 0)
            || (second ? rank(a[second]) - rank(b[second]) : 0));
    if (subRows) {
        // A type used with one hand bonus is named with it; with several, they go straight under the type
        const mine = subRows.filter(r => r.ID === playerId).sort((a, b) => b[usage] - a[usage]);
        const out = [];
        for (const row of rows) {
            const bonuses = mine.filter(r => r[column].split('-')[0] === row[column]);
            const parent = out.length;
            if (bonuses.length === 1) out.push({ ...row, [column]: bonuses[0][column] });
            else out.push(row, ...bonuses.map(r => ({ ...r, subOf: parent })));
        }
        rows = out;
    }
    // situational splits have no games or runs
    const cols = [...labels, ...(isPitching ? pitchingColumns
        : VS_TEAM_STAT_DEFINITIONS.batting.filter(c => c !== 'Franchise' && (!rows.length || c in rows[0])))];

    let html = `<h4>${isPitching ? 'Pitching' : 'Batting'} by ${title}</h4>`;
    html += `<div class="stats-table-container"><table class="stats-table${isPitching ? ' opponent-split' : ''}"><thead><tr>`;
    cols.forEach((col, i) => {
        const cls  = i < 2 ? ` class="sticky-col col-${i}"` : '';
        html += `<th${cls} title="${STAT_DESCRIPTIONS[col] || ''}">${col === column ? heading : col}</th>`;
    });
    html += '</tr></thead><tbody>';

    if (!rows.length) html += `<tr><td colspan="${cols.length}">No data.</td></tr>`;

    let parent = 0; // row number of the latest row that is not a sub-row
    rows.forEach((r, idx) => {
        const isSub = r.subOf !== undefined;
        if (!isSub) parent = idx;
        html += `<tr data-original-index="${idx}"${isSub ? ` class="sub-row" data-sub-of="${parent}"` : ''}>`;
        cols.forEach((col, i) => {
            const cls = i < 2 ? ` class="sticky-col col-${i}"` : '';
            if (labels.includes(col)) {
                html += `<td${cls}>${cell(r[col])}</td>`;
                return;
            }
            let val = r[col];
            if (val !== null && val !== undefined) val = suppressRateStat(col, val, r, isPitching, isPitching);
            html += `<td${cls}>${formatStat(col, val)}</td>`;
        });
        html += '</tr>';
    });

    html += '</tbody></table></div>';
    return html;
}

function renderLeagueWithPlayoffToggle(container, label, regH, regP, poH, poP, primaryRole, regLeague, poLeague) {
    const hasPlayoffs = poH.length || poP.length;

    if (!hasPlayoffs) {
        renderLeagueStats(container, label, regH, regP, primaryRole, regLeague);
        return;
    }

    const tabBar = document.createElement('div');
    tabBar.className = 'season-type-tabs';
    tabBar.innerHTML = `
        <button class="season-type-tab active" data-tab="regular" data-text="Regular Season">Regular Season</button>
        <button class="season-type-tab" data-tab="playoff" data-text="Postseason">Postseason</button>`;
    container.appendChild(tabBar);

    const regDiv = document.createElement('div');
    regDiv.style.marginTop = '10px';
    renderLeagueStats(regDiv, label, regH, regP, primaryRole, regLeague);
    container.appendChild(regDiv);

    const poLabel = label ? `${label} Postseason` : 'Postseason';
    const poDiv = document.createElement('div');
    poDiv.style.display = 'none';
    poDiv.style.marginTop = '10px';
    renderLeagueStats(poDiv, poLabel, poH, poP, primaryRole, poLeague);
    container.appendChild(poDiv);

    tabBar.querySelectorAll('.season-type-tab').forEach(btn => {
        btn.addEventListener('click', () => {
            tabBar.querySelectorAll('.season-type-tab').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const showPlayoff = btn.dataset.tab === 'playoff';
            regDiv.style.display = showPlayoff ? 'none' : '';
            poDiv.style.display  = showPlayoff ? '' : 'none';
            setStickyColumnOffsets();
        });
    });
}

function createStatsSection(title, rows, isPitching, league) {
    sortStats(rows);
    return `<div class="stats-section"><h3 class="section-title">${title}</h3>${createStatsTables(rows, isPitching, league)}</div>`;
}

// The season-by-season Standard/Advanced tables, without the outer section wrapper/heading —
// factored out so renderStatsBlock() can put a tab bar between the heading and this content.
function createStatsTables(rows, isPitching, league) {
    const groups  = isPitching ? STAT_DEFINITIONS.pitching : STAT_DEFINITIONS.batting;
    const leaders = getLeagueLeaders(league, !isPitching);
    let html = '';

    for (const [groupName, cols] of Object.entries(groups)) {
        html += `<h4>${groupName}</h4>`;
        html += '<div class="stats-table-container"><table class="stats-table"><thead><tr>';
        cols.forEach((col, i) => {
            const cls  = i < 2 ? `sticky-col col-${i}` : '';
            const lbl  = colHeaderLabel(col);
            const desc = STAT_DESCRIPTIONS[col] || '';
            html += `<th${classAttr([cls])} title="${desc}">${lbl}</th>`;
        });
        html += '</tr></thead><tbody>';

        rows.forEach((r, idx) => {
            const isFranchise = r['Display Season'] === 'Franchise';
            const isCareer    = r['Display Season'] === 'Career';
            let rowCls = '';
            if (isCareer)    rowCls = 'career-row';
            else if (isFranchise) rowCls = 'franchise-row sub-row';
            else if (r.is_sub_row) rowCls = 'sub-row';
            html += `<tr class="${rowCls}" data-original-index="${idx}">`;
            cols.forEach((col, i) => {
                const cls = i < 2 ? `sticky-col col-${i}` : '';
                html += buildCell(col, r, isPitching, isCareer, isFranchise, groupName, league, cls, leaders);
            });
            html += '</tr>';
        });

        html += '</tbody></table></div>';
    }
    return html;
}

function colHeaderLabel(col) {
    if (col === 'Display Season') return 'Season';
    if (col === 'Batting Type' || col === 'Pitching Type') return 'Type';
    return col;
}

// Builds a ` class="a b c"` attribute from a list of class names, skipping falsy entries.
function classAttr(classes) {
    const list = classes.filter(Boolean);
    return list.length ? ` class="${list.join(' ')}"` : '';
}

function buildCell(col, r, isPitching, isCareer, isFranchise, groupName, league, stickyCls, leaders) {
    const isOpponent = groupName === 'Opponent Stats';

    if (col === 'Display Season') {
        // Franchise rows show a blank season cell
        return `<td${classAttr([stickyCls])}>${isFranchise ? '' : (r['Display Season'] || '-')}</td>`;
    }

    if (col === 'Team') {
        return buildTeamCell(r, isCareer, isFranchise, league, stickyCls);
    }

    if (col === 'Batting Type' || col === 'Pitching Type') {
        const code     = r[col] || '';
        const category = col === 'Batting Type' ? 'batting' : 'pitching';
        const fullName = isMultiType(code) ? 'Played under more than one type'
            : code && state.typeDefinitions[category]?.[code] ? state.typeDefinitions[category][code] : '';
        return `<td${classAttr([stickyCls])} title="${fullName}">${code || '-'}</td>`;
    }

    // All other stat cells
    let val = r[col];
    if (val !== null && val !== undefined) {
        val = suppressRateStat(col, val, r, isPitching, isOpponent);
    }

    let isSeasonLeader = false, isCareerLeader = false;
    if (val !== null && val !== undefined && leaders) {
        const ds = r['Display Season'];
        if (!isCareer && !isFranchise && ds?.startsWith('S') && !r.is_sub_row) {
            isSeasonLeader = !!leaders.season[ds]?.[col]?.has(r.ID);
        } else if (isCareer) {
            isCareerLeader = !!leaders.career?.[col]?.has(r.ID);
        }
    }

    const cls = classAttr([stickyCls, isSeasonLeader && 'stat-season-leader', isCareerLeader && 'stat-career-leader']);
    return `<td${cls}>${formatStat(col, val)}</td>`;
}

function suppressRateStat(col, val, r, isPitching, isOpponent) {
    // "Inf." (e.g. runs allowed in 0.0 IP) is a meaningful value distinct from the
    // zero-denominator/zero-numerator case below, which really is undefined - don't blank it.
    if (val === 'Inf.') return val;

    const ip  = r.IP  || 0, ab  = r.AB  || 0, pa  = r.PA  || 0;
    const bb  = r.BB  || 0, bf  = r.BF  || 0;
    const w   = r.W   || 0, l   = r.L   || 0, opp = r.OPP || 0;
    const sb  = r.SB  || 0, cs  = r.CS  || 0;

    if (isPitching && !isOpponent) {
        if (['ERA','FIP','WHIP','H6','HR6','BB6','SO6','ERA-'].includes(col) && ip === 0) return null;
        if (col === 'SO/BB' && bb === 0) return null;
        if (col === 'W-L%' && (w + l) === 0) return null;
        if (col === 'SV%'  && opp === 0) return null;
        if (['HR%','K%','BB%','GB%','FB%','GB/FB'].includes(col) && bf === 0) return null;
    } else if (isPitching && isOpponent) {
        if (['BA','OBP','SLG','OPS','BABIP'].includes(col) && bf === 0) return null;
        if (col === 'SB%' && (sb + cs) === 0) return null;
    } else {
        if (['BA','ISO','BABIP','SLG','OPS','OPS+'].includes(col) && ab === 0) return null;
        if (['OBP','HR%','K%','BB%','GB%','FB%','GB/FB'].includes(col) && pa === 0) return null;
        if (col === 'SB%' && (sb + cs) === 0) return null;
    }
    return val;
}

function buildTeamCell(r, isCareer, isFranchise, league, stickyCls) {
    const team = r.Team || '';
    const isMultiTeam = /^\d+TM$/.test(team);
    const ds = r['Display Season'] || '';
    const cls = classAttr([stickyCls]);

    // Franchise rows link to the franchise page, which only MLR has
    if (isFranchise && team && (league === 'mlr' || league === 'mlr_playoff')) {
        return `<td${cls}><a class="team-link" href="#/franchises?team=${encodeURIComponent(team)}">${team}</a></td>`;
    }

    // Career rows, and Franchise rows in other leagues, are not clickable links
    if (isCareer || isFranchise || isMultiTeam || !team || !ds.startsWith('S')) {
        return `<td${cls}>${team || ''}</td>`;
    }

    let franchiseKey = team;
    let lgParam = '';
    if (league === 'mlr' || league === 'mlr_playoff') {
        franchiseKey = getFranchiseKey(team, ds);
    } else if (league === 'milr' || league === 'milr_playoff') {
        lgParam = '&league=milr';
    } else if (league === 'fcb') {
        lgParam = '&league=fcb';
    } else {
        lgParam = `&league=${league}`;
    }

    return `<td${cls}><span class="team-link" data-team="${encodeURIComponent(team)}" data-season="${ds}" data-league="${league}" style="cursor:pointer;text-decoration:underline">${team}</span></td>`;
}

// ── League tab grid ───────────────────────────────────────────────────────────

function buildLeagueTabGrid(container, leagues, primaryRole) {
    let totalCols = 0;
    const colStarts = [];
    for (const lg of leagues) {
        const hasRegular = lg.regH.length || lg.regP.length;
        const hasPlayoffs = lg.poH.length || lg.poP.length;
        const span = (hasRegular && hasPlayoffs) ? 2 : 1;
        colStarts.push({ colStart: totalCols + 1, span });
        totalCols += span;
    }

    const grid = document.createElement('div');
    grid.className = 'league-tab-grid';
    grid.style.gridTemplateColumns = Array(totalCols).fill('auto').join(' ');

    const contentWrap = document.createElement('div');
    contentWrap.className = 'league-tab-content';
    const allCells = [];

    leagues.forEach((lg, gIdx) => {
        const hasRegular = lg.regH.length || lg.regP.length;
        const hasPlayoffs = lg.poH.length || lg.poP.length;
        const { colStart } = colStarts[gIdx];

        if (hasRegular && hasPlayoffs) {
            const header = document.createElement('button');
            header.className = 'lt-header';
            header.textContent = lg.label;
            header.style.gridColumn = `${colStart} / span 2`;
            header.style.gridRow = '1';
            const regCellIdx = allCells.length;
            header.addEventListener('click', () => { activate(regCellIdx); setStickyColumnOffsets(); });
            grid.appendChild(header);

            const regContent = document.createElement('div');
            renderLeagueStats(regContent, null, lg.regH, lg.regP, primaryRole, lg.regLeague);
            contentWrap.appendChild(regContent);
            const regBtn = document.createElement('button');
            regBtn.className = 'lt-cell lt-sub';
            regBtn.textContent = 'Regular Season';
            regBtn.dataset.text = 'Regular Season';
            regBtn.style.gridColumn = `${colStart}`;
            regBtn.style.gridRow = '2';
            grid.appendChild(regBtn);
            allCells.push({ btn: regBtn, contentDiv: regContent, header, league: lg.key });

            const poContent = document.createElement('div');
            renderLeagueStats(poContent, null, lg.poH, lg.poP, primaryRole, lg.poLeague);
            contentWrap.appendChild(poContent);
            const poBtn = document.createElement('button');
            poBtn.className = 'lt-cell lt-sub';
            poBtn.textContent = 'Postseason';
            poBtn.dataset.text = 'Postseason';
            poBtn.style.gridColumn = `${colStart + 1}`;
            poBtn.style.gridRow = '2';
            grid.appendChild(poBtn);
            allCells.push({ btn: poBtn, contentDiv: poContent, header, league: lg.key });
        } else {
            const content = document.createElement('div');
            renderLeagueStats(content, null,
                hasRegular ? lg.regH : lg.poH,
                hasRegular ? lg.regP : lg.poP,
                primaryRole,
                hasRegular ? lg.regLeague : lg.poLeague
            );
            contentWrap.appendChild(content);
            const btn = document.createElement('button');
            btn.className = 'lt-cell';
            btn.textContent = lg.label;
            btn.dataset.text = lg.label;
            btn.style.gridColumn = `${colStart}`;
            btn.style.gridRow = '1 / span 2';
            grid.appendChild(btn);
            allCells.push({ btn, contentDiv: content, header: null, league: lg.key });
        }
    });

    const activate = (idx) => {
        // the transactions section shows only under MLR, unless the player has no MLR tab (then it always shows)
        if (leagues.some(l => l.key === 'mlr')) container.dataset.activeLeague = allCells[idx]?.league || '';
        allCells.forEach((cell, i) => {
            cell.btn.classList.toggle('active', i === idx);
            cell.contentDiv.style.display = i === idx ? '' : 'none';
        });
        const activeHeader = allCells[idx]?.header || null;
        grid.querySelectorAll('.lt-header').forEach(h => {
            h.classList.toggle('active-parent', h === activeHeader);
        });
    };

    allCells.forEach((cell, idx) => {
        cell.contentDiv.style.display = 'none';
        cell.btn.addEventListener('click', () => {
            activate(idx);
            setStickyColumnOffsets();
        });
    });

    // Build mobile dropdown
    const leagueGroups = [];
    {
        let ci = 0;
        for (const lg of leagues) {
            const hasRegular = lg.regH.length || lg.regP.length;
            const hasPlayoffs = lg.poH.length || lg.poP.length;
            if (hasRegular && hasPlayoffs) {
                leagueGroups.push({ label: lg.label, regIdx: ci, poIdx: ci + 1 });
                ci += 2;
            } else {
                leagueGroups.push({ label: lg.label, regIdx: ci, poIdx: null });
                ci += 1;
            }
        }
    }

    const mobileWrap = document.createElement('div');
    mobileWrap.className = 'lt-mobile';

    const mobileRow = document.createElement('div');
    mobileRow.className = 'lt-mobile-row';

    const mobileSelect = document.createElement('select');
    mobileSelect.className = 'lt-league-select';
    leagueGroups.forEach((grp, i) => {
        const opt = document.createElement('option');
        opt.value = String(i);
        opt.textContent = grp.label;
        mobileSelect.appendChild(opt);
    });

    const mobileToggle = document.createElement('div');
    mobileToggle.className = 'lt-season-toggle';

    const mobileRegBtn = document.createElement('button');
    mobileRegBtn.className = 'lt-season-btn active';
    mobileRegBtn.textContent = 'Regular Season';

    const mobilePoBtn = document.createElement('button');
    mobilePoBtn.className = 'lt-season-btn';
    mobilePoBtn.textContent = 'Postseason';

    mobileToggle.appendChild(mobileRegBtn);
    mobileToggle.appendChild(mobilePoBtn);
    mobileRow.appendChild(mobileSelect);
    mobileRow.appendChild(mobileToggle);
    mobileWrap.appendChild(mobileRow);

    let mobileIsPlayoffs = false;

    const updateMobileState = (grpIdx) => {
        const grp = leagueGroups[grpIdx];
        const hasBoth = grp.poIdx !== null;
        mobileToggle.style.display = hasBoth ? '' : 'none';
        mobileRegBtn.classList.toggle('active', !mobileIsPlayoffs);
        mobilePoBtn.classList.toggle('active', mobileIsPlayoffs);
        activate(mobileIsPlayoffs && hasBoth ? grp.poIdx : grp.regIdx);
        setStickyColumnOffsets();
    };

    mobileSelect.addEventListener('change', () => {
        mobileIsPlayoffs = false;
        updateMobileState(parseInt(mobileSelect.value));
    });
    mobileRegBtn.addEventListener('click', () => {
        mobileIsPlayoffs = false;
        updateMobileState(parseInt(mobileSelect.value));
    });
    mobilePoBtn.addEventListener('click', () => {
        mobileIsPlayoffs = true;
        updateMobileState(parseInt(mobileSelect.value));
    });

    if (leagueGroups.length > 0) mobileToggle.style.display = leagueGroups[0].poIdx !== null ? '' : 'none';

    if (allCells.length > 0) activate(0);

    container.appendChild(mobileWrap);
    container.appendChild(grid);
    container.appendChild(contentWrap);
}

// ── Toggle sections (MiLR, FCB, GIB, ECO, NPR, WBC) ─────────────────────────

function addToggle(btnWrap, contentWrap, label, storageKey, league, lgH, lgP, primaryRole, poH = [], poP = [], playoffKey = null) {
    const isVisible = localStorage.getItem(storageKey) === 'true';

    const btn = document.createElement('button');
    btn.textContent = isVisible ? `[Hide ${label}]` : `[Show ${label}]`;
    btn.style.cssText = 'background:none;border:none;color:var(--text-color);text-decoration:underline;font-weight:normal;padding:0;cursor:pointer;margin-right:10px';
    btnWrap.appendChild(btn);

    const inner = document.createElement('div');
    inner.className = 'toggle-league-section';
    inner.style.display = isVisible ? 'block' : 'none';

    const buildContent = () => {
        const d = document.createElement('div');
        renderLeagueWithPlayoffToggle(d, label, lgH, lgP, poH, poP, primaryRole, league, playoffKey);
        return d;
    };

    if (isVisible) {
        const built = buildContent();
        inner.appendChild(built);
        built.querySelectorAll('.stats-table').forEach(makeTableSortable);
    }
    contentWrap.appendChild(inner);

    btn.addEventListener('click', () => {
        const hidden = inner.style.display === 'none';
        if (hidden && !inner.children.length) {
            const built = buildContent();
            inner.appendChild(built);
            wireTeamLinks(inner);
            built.querySelectorAll('.stats-table').forEach(makeTableSortable);
            setStickyColumnOffsets();
        }
        inner.style.display = hidden ? 'block' : 'none';
        btn.textContent = hidden ? `[Hide ${label}]` : `[Show ${label}]`;
        localStorage.setItem(storageKey, hidden);
        if (hidden) setStickyColumnOffsets();
    });
}

// ── vs Team breakdown (MLR / MLR Playoffs only) ─────────────────────────────
// Rendered via the Splits tab built in renderLeagueStats() above; the backing JSON
// file (docs/generated/{league}_{statType}.json) is only fetched on first switch to that
// tab, since it's not part of the eager fetch list in displayPlayerPage() and can be large.

// sectionTitle mirrors the season view's "Batting Stats"/"Pitching Stats" heading, so the
// two tabs read as the same sections viewed two different ways. The inner "vs Team" h4 is
// still needed (not just cosmetic) — makeTableSortable() sniffs it for "Pitching"/"Batting"
// to pick the correct sort direction per stat.
function createVsTeamTable(rows, isPitching) {
    const vsLabel = isPitching ? 'Pitching vs Team' : 'Batting vs Team';
    const cols = isPitching ? VS_TEAM_STAT_DEFINITIONS.pitching : VS_TEAM_STAT_DEFINITIONS.batting;
    let html = `<h4>${vsLabel}</h4>`;
    html += '<div class="stats-table-container"><table class="stats-table vs-team-table"><thead><tr>';
    cols.forEach((col, i) => {
        const cls  = i < 2 ? ` class="sticky-col col-${i}"` : '';
        // Header text stays "Team" (not "Opponent") so makeTableSortable's existing
        // `stat === 'Team'` check skips trying to numeric-sort this column.
        const lbl  = col === 'Franchise' ? 'Team' : col;
        const desc = STAT_DESCRIPTIONS[col] || '';
        html += `<th${cls} title="${desc}">${lbl}</th>`;
    });
    html += '</tr></thead><tbody>';

    if (!rows.length) {
        html += `<tr><td colspan="${cols.length}">No data.</td></tr>`;
    }

    rows.forEach((r, idx) => {
        html += `<tr data-original-index="${idx}">`;
        cols.forEach((col, i) => {
            const cls = i < 2 ? ` class="sticky-col col-${i}"` : '';
            if (col === 'Franchise') {
                html += `<td${cls}>${r.Franchise || ''}</td>`;
                return;
            }
            let val = r[col];
            if (val !== null && val !== undefined) {
                val = suppressRateStat(col, val, r, isPitching, false);
            }
            html += `<td${cls}>${formatStat(col, val)}</td>`;
        });
        html += '</tr>';
    });

    html += '</tbody></table></div>';
    return html;
}

// ── Team link wiring ──────────────────────────────────────────────────────────

export function wireTeamLinks(container) {
    container.querySelectorAll('.team-link[data-team]').forEach(el => {
        el.addEventListener('click', () => {
            const team   = decodeURIComponent(el.dataset.team);
            const season = el.dataset.season;
            const league = el.dataset.league || 'mlr';
            const lgParam = league !== 'mlr' ? `&league=${league}` : '';
            window.location.hash = `#/team-stats?season=${season}&team=${encodeURIComponent(team)}${lgParam}`;
        });
    });
}

// ── Table sorting ─────────────────────────────────────────────────────────────

function makeTableSortable(table, opts = {}) {
    const headers = table.querySelectorAll('thead th');
    const container  = table.closest('.stats-table-container');
    const groupNameEl = container?.previousElementSibling;
    const groupName  = groupNameEl?.textContent || '';
    const isPitching = groupName.includes('Pitching') && !groupName.includes('Batting');
    const isOpponent = groupName === 'Opponent Stats';
    const sortableTeam = !!(opts && opts.sortableTeam);

    headers.forEach((th, colIdx) => {
        const stat = th.textContent.replace(/[↑↓]/, '').trim();
        if (['Season', 'Position', 'Spot', 'Outs', 'Bases', 'Inning', 'Home/Away', 'Type', 'Hand', 'Pitcher Hand', 'Batter Hand'].includes(stat) || (stat === 'Team' && !sortableTeam)) return;
        th.style.cursor = 'pointer';

        th.addEventListener('click', () => {
            const tbody = table.querySelector('tbody');
            if (!tbody) return;
            // rows tied to a parent row sit out the sort and are put back under it afterwards
            const tiedRows     = [...tbody.querySelectorAll('tr[data-sub-of]')]
                .sort((a, b) => a.dataset.originalIndex - b.dataset.originalIndex);
            const allRows      = [...tbody.querySelectorAll('tr:not([data-sub-of])')];
            const pinnedRows   = allRows.filter(r => r.classList.contains('career-row') || r.classList.contains('franchise-row'));
            const dataRows     = allRows.filter(r => !r.classList.contains('career-row') && !r.classList.contains('franchise-row'));

            const isTeamCol = stat === 'Team';
            const cur         = th.dataset.sortDir;
            const lowerBetter = isTeamCol
                ? true
                : table.classList.contains('opponent-split') // a pitcher wants these low, apart from the counts listed
                    ? !['WAR','W','W-L%','G','GS','GF','CG','SHO','SV','OPP','HLD','IP','BF','SO','DP','CS','GB%'].includes(stat)
                : isOpponent
                    ? !['SB','CS','DP'].includes(stat)
                    : (isPitching ? LOWER_BETTER_PITCH.has(stat) : LOWER_BETTER_BAT.has(stat));
            const primary = lowerBetter ? 'asc' : 'desc';
            const next    = !cur ? primary : cur === primary ? (lowerBetter ? 'desc' : 'asc') : 'default';

            headers.forEach(h => { delete h.dataset.sortDir; h.querySelector('.sort-arrow')?.remove(); });

            if (next === 'default') {
                dataRows.sort((a, b) => parseInt(a.dataset.originalIndex || 0) - parseInt(b.dataset.originalIndex || 0));
            } else {
                th.dataset.sortDir = next;
                const arrow = document.createElement('span');
                arrow.className = 'sort-arrow';
                arrow.innerHTML = next === 'asc' ? ' &uarr;' : ' &darr;';
                th.appendChild(arrow);

                const isIP = stat === 'IP';
                dataRows.sort((a, b) => {
                    const at = a.cells[colIdx]?.textContent.replace(/[↑↓]/,'').trim() || '-';
                    const bt = b.cells[colIdx]?.textContent.replace(/[↑↓]/,'').trim() || '-';
                    if (isTeamCol) return next === 'asc' ? at.localeCompare(bt) : bt.localeCompare(at);
                    const av = isIP ? parseIPStr(at) : parseSortValue(at, next);
                    const bv = isIP ? parseIPStr(bt) : parseSortValue(bt, next);
                    return next === 'asc' ? av - bv : bv - av;
                });
            }

            tbody.innerHTML = '';
            dataRows.forEach(r => tbody.append(r, ...tiedRows.filter(t => t.dataset.subOf === r.dataset.originalIndex)));
            // Career row stays before Franchise rows, both pinned at bottom
            pinnedRows
                .sort((a, b) => (a.classList.contains('franchise-row') ? 1 : 0) - (b.classList.contains('franchise-row') ? 1 : 0))
                .forEach(r => tbody.appendChild(r));
        });
    });
}

function parseIPStr(s) {
    if (!s || s === '-') return -Infinity;
    const [inn, outs] = s.split('.').map(Number);
    return (inn || 0) + (outs || 0) / 3;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function filterPlayer(data, id) {
    return data.filter(r => r.ID === id &&
        r['Display Season'] !== 'Type' &&
        r['Display Season'] !== 'Franchise-Type');
}
