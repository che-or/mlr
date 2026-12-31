// Global application state. Mutated in-place by data.js and view modules.
export const state = {
    // Core data — loaded once at startup
    allPlayers: [],        // from all_players.json: [{ID, Name, Batting Type, Pitching Type, Handedness, Position, Former Names}]
    playerMap: new Map(),  // lowercase name -> [playerIds], built from allPlayers for search
    glossary: {},          // from glossary.json
    typeDefinitions: {},   // from data/type_definitions.json: { batting: {code: name}, pitching: {code: name} }
    awards: {},            // from data/mlr_awards.json
    fcbChampions: {},      // from data/fcb_champions.json: { S5: 'SLC', ... } Red Solo Cup winners
    milrAwards: {},        // from data/milr_awards.json: { S3: {GM: [...], AS: [...]}, ... }
    logoOverrides: {},     // from data/logo_overrides.json: { player_season: {...}, player_default: {...} }
    bannedIds: new Set(),  // from data/banned_players.json: array of player IDs
    hideBanned: false,     // "hide banned players" mode; persisted in localStorage ('hideBanned')
    useMlrLogos: true,     // "use MLR logos" mode (default on); persisted in localStorage ('useMlrLogos')
    teamHistory: {
        mlr: {},           // franchise-based: { FRANCHISE_KEY: [{name, abbr, start, end, logo_dark, logo_light}] }
        milr: {},          // season-based: { S3: { BAY: "Bayside ...", ... } }
        fcb: {},           // season-based with logo info: { S3: { ABB: { name, logo_dark, logo_light } } }
        eco: {},           // season-based: { S1: { CC: "CC", ... } }
        npr: {},
        llr: {},
        wbc: {},
        gib: {},
    },
    divisions: {
        mlr: {},           // { S1: { AL: { East: [...], ... }, NL: {...} } } or string ref to another season
        milr: {},
        fcb: {},
        eco: {},
        npr: {},
        llr: {},
        wbc: {},
        gib: {},
    },

    // Lazy-loaded stats — populated on demand, keyed by "<league>_<type>"
    // e.g. "mlr_hitting", "milr_pitching", "mlr_career_hitting", "mlr_hitting_by_team"
    stats: {},

    // Track which stat files have been fetched (prevents duplicate requests)
    loaded: new Set(),

    // Lazy-loaded draft history — populated on first visit to draft view
    draftHistory: null,

    // Lazy-loaded playoff bracket data — keyed by league ('mlr', 'milr', 'fcb', 'gib', 'wbc', 'llr')
    playoffBrackets: {},

    // Lazy-loaded single-game records — keyed by league ('mlr', 'mlr_playoff')
    singleGameRecords: {},

    // Lazy-loaded single-game achievements — keyed by league ('mlr', 'mlr_playoff')
    achievements: {},

    // Lazy-loaded streak records — MLR only
    streakRecords: null,

    // Lazy-loaded box scores: the index promise, and one promise per "<league>_<season>"
    boxScoreIndex: null,
    matchupIndex: null,    // generated/matchups/index.json (a promise)
    matchups: {},          // 'mlr_S12' -> promise of that season's plate appearances
    transactions: null,
    boxScores: {},
    schedules: {},
    mlrDebuts: null,

    // UI state
    currentPlayerId: null,
    lastTeamStatsUrl: '#/team-stats',
    seasonsWithStats: [],  // sorted array of MLR season strings with data, e.g. ["S1","S2",...]
};
