import { state } from './state.js';
import { renderHome } from './views/home.js';
import { renderGlossary } from './views/glossary.js';
import { renderAwards, renderHof } from './views/awards.js';
import { renderDraftHistory } from './views/draft.js';
import { renderCompare } from './views/compare.js';
import { renderMatchups } from './views/matchups.js';
import { displayTeamList, displayTeamStatsPage } from './views/teams.js';
import { populateLeaderboardStatSelect } from './views/leaderboards.js';
import { displayPlayerPage } from './views/player.js';
import { renderSingleGameRecords } from './views/single_game_records.js';
import { renderStreaks } from './views/streaks.js';
import { renderBoxScores } from './views/box_scores.js';
import { renderTransactions } from './views/transactions.js';
import { renderFranchises } from './views/franchises.js';

const el = id => document.getElementById(id);

const views = {
    home:        el('home-view'),
    stats:       el('stats-view'),
    leaderboards: el('leaderboards-view'),
    glossary:    el('glossary-view'),
    awards:      el('awards-view'),
    hof:         el('hof-view'),
    franchises:  el('franchises-view'),
    compare:     el('compare-view'),
    matchups:    el('matchups-view'),
    teamStats:   el('team-stats-view'),
    draft:             el('draft-view'),
    singleGameRecords: el('single-game-records-view'),
    streaks:           el('streaks-view'),
    boxScores:         el('box-scores-view'),
    transactions:      el('transactions-view'),
};

const tabs = {
    home:        el('home-tab'),
    stats:       el('stats-tab'),
    teamStats:   el('team-stats-tab'),
    scores:      el('scores-tab'),
    leaderboards: el('leaderboards-tab'),
    glossary:    el('glossary-tab'),
};

function hideAll() {
    Object.values(views).forEach(v => { v.style.display = 'none'; });
    Object.values(tabs).forEach(t => t.classList.remove('active'));
}

function show(viewKey, tabKey) {
    views[viewKey].style.display = viewKey === 'glossary' ? 'flex' : 'block';
    if (tabKey) tabs[tabKey].classList.add('active');
}

export function updateView() {
    window.scrollTo(0, 0);
    hideAll();

    const hash = window.location.hash || '#/home';

    if (hash === '#/home') {
        show('home', 'home');
        renderHome();
        return;
    }

    if (hash.startsWith('#/team-stats')) {
        show('teamStats', 'teamStats');
        const url = new URL('http://x/' + hash.slice(1));
        const season = url.searchParams.get('season');
        const team   = url.searchParams.get('team');
        const league = url.searchParams.get('league') || 'mlr';
        if (team) {
            displayTeamStatsPage(decodeURIComponent(team), season, league, url.searchParams.get('scope'));
        } else {
            displayTeamList(season, league, url.searchParams.get('view'));
        }
        return;
    }

    if (hash.startsWith('#/stats')) {
        show('stats', 'stats');
        const url = new URL('http://x/' + hash.slice(1));
        const idParam = url.searchParams.get('id');
        const requestedId = idParam !== null ? parseInt(idParam) : NaN;
        if (!isNaN(requestedId)) {
            displayPlayerPage(requestedId);
        } else if (state.currentPlayerId) {
            displayPlayerPage(state.currentPlayerId);
        } else {
            el('stats-content-display').innerHTML = '<p>Search for a player to see their stats.</p>';
        }
        return;
    }

    if (hash === '#/leaderboards') {
        show('leaderboards', 'leaderboards');
        if (el('leaderboard-stat-select').options.length <= 1) {
            populateLeaderboardStatSelect();
        }
        return;
    }

    if (hash.startsWith('#/awards')) {
        show('awards');
        renderAwards();
        return;
    }

    if (hash === '#/hof') {
        show('hof');
        renderHof();
        return;
    }

    if (hash.startsWith('#/franchises')) {
        show('franchises');
        const team = new URL('http://x/' + hash.slice(1)).searchParams.get('team');
        renderFranchises(team ? decodeURIComponent(team) : null);
        return;
    }

    if (hash === '#/glossary') {
        show('glossary', 'glossary');
        renderGlossary();
        return;
    }

    if (hash.startsWith('#/compare')) {
        show('compare');
        renderCompare();
        return;
    }

    if (hash.startsWith('#/matchups')) {
        show('matchups');
        renderMatchups();
        return;
    }

    if (hash.startsWith('#/draft')) {
        show('draft');
        renderDraftHistory();
        return;
    }

    if (hash.startsWith('#/single-game-records')) {
        show('singleGameRecords');
        renderSingleGameRecords();
        return;
    }

    if (hash.startsWith('#/streaks')) {
        show('streaks');
        renderStreaks();
        return;
    }

    if (hash.startsWith('#/scores')) {
        show('boxScores', 'scores');
        renderBoxScores();
        return;
    }

    if (hash.startsWith('#/transactions')) {
        show('transactions');
        renderTransactions();
        return;
    }

    // Unknown hash — redirect home
    window.location.hash = '#/home';
}
