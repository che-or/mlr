'''
Simple box scores (single-game counting stats plus season-to-date stats) for every game that has a saved lineup.

Reads data/game_lineups/{league}_S{season}[A|B].csv and writes
docs/generated/box_scores/{league}_S{season}[A|B].json plus an index.json of what is available.
A season is rebuilt only when one of its inputs changes. Run from the scripts/ directory:

    python generate_box_scores.py [--force] [--league mlr] [--season 12]
'''
import argparse
import hashlib
import json
import re
import traceback
import sys
import warnings
from pathlib import Path

import pandas as pd

from load_gamelogs import _load_gamelogs
from get_single_game_stats import _charged_runs, _hitting_pivot_stats, _pitching_pivot_stats, make_round_label_fn
from determine_pitcher_decisions import get_game_level_decisions, get_active_session
from finished_games import lineup_game_ids
from game_played_adjustments import _parse_season, _game_key
from runs_scored_adjustments import load_adjustments, _normalize
from season_to_date import season_to_date, team_records, _batting_by_game
from simulate_runners import _simulate_runners, _pass_charges

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
_LINEUP_DIR = _DATA / 'game_lineups'
_OUT_DIR = _SCRIPT_DIR.parent / 'docs' / 'generated' / 'box_scores'

sys.path.append(str(_SCRIPT_DIR / 'lineup_entry'))
from lineup_rules import POS_NAMES, norm_code, half_key  # noqa: E402

# Bump when the output format or the stat logic changes, to force every season to rebuild.
FORMAT_VERSION = 15

# Column order of the stat arrays in the output (mirrored in docs/js/views/box_scores.js).
BATTING_COLS = ['AB', 'R', 'H', 'RBI', 'BB', 'K']
PITCHING_COLS = ['H', 'R', 'ER', 'BB', 'K', 'HR']  # IP is stored separately, as outs

_LINEUP_FILE = re.compile(r'(.+)_S(\d+)([AB]?)\.csv')


def _lineup_files(league=None, season=None):
    '''Output: list of (league, display season, path), sorted.'''
    found = []
    for path in _LINEUP_DIR.glob('*.csv'):
        m = _LINEUP_FILE.fullmatch(path.name)
        if not m:
            continue
        lg, base, half = m.groups()
        if league and lg != league.lower():
            continue
        if season and str(season).upper().lstrip('S') not in (base, base + half):
            continue
        found.append((lg, f'S{base}{half}', path))
    return sorted(found, key=lambda t: (t[0], int(re.sub(r'\D', '', t[1])), t[1]))


def _reddit_links(league, display_season):
    '''
    {game ID: [Reddit game thread URLs]} for one season, from the links sheet the lineup entry app downloads. A game
    split across threads has the later ones as links in the Notes column.
    '''
    try:
        sheet = pd.read_csv(_DATA / 'reddit_game_links.csv', dtype=str)
    except FileNotFoundError:
        return {}
    sheet = sheet[(sheet['League'].str.lower() == league) & (sheet['Season'].str.upper() == display_season[1:])
                  & sheet['Reddit Link'].notna()]
    season_value, base, is_b = _parse_season(display_season[1:])
    return {_game_key(base, g, is_b): [link.strip(), *re.findall(r'https?://[^\s,;]+', str(note))]
            for g, link, note in zip(sheet['Game ID'], sheet['Reddit Link'], sheet['Notes'])}


def _session_dates(league, display_season):
    '''{session: 'YYYY-MM-DD'} for one season, from the dates sheet the download step saves.'''
    try:
        sheet = pd.read_csv(_DATA / 'session_dates.csv', dtype=str)
    except FileNotFoundError:
        return {}
    sheet = sheet[(sheet['League'].str.lower() == league) & (sheet['Season'].str.upper() == display_season[1:])]
    dates = pd.to_datetime(sheet['Date'], format='%m/%d/%y', errors='coerce')
    return {int(s): d.strftime('%Y-%m-%d') for s, d in zip(sheet['Session'], dates) if pd.notna(d)}


_NEUTRAL_PARK = {'name': 'Neutral Park', 'factors': [1, 1, 1, 1, 1]}
_PARK_FACTORS = ['HR', '3B', '2B', '1B', 'BB']  # mirrored in docs/js/views/box_scores.js


def _parks(league, display_season):
    '''
    {home team: {'name', 'factors'}} for one season. Only MLR and MiLR have their own parks, which their playoffs
    share; any team not listed played in a neutral park.
    '''
    league, season = league.removesuffix('_playoff'), display_season[1:]
    try:
        sheet = pd.read_csv(_DATA / 'parks.csv', dtype=str)
    except FileNotFoundError:
        return {}
    sheet = sheet[(sheet['League'].str.lower() == league) & (sheet['Season'].str.upper() == season)]
    return {r['Team']: {'name': r['Name'], 'factors': [float(r[c]) for c in _PARK_FACTORS]}
            for r in sheet.to_dict('records')}


def _active_seasons():
    '''{(league, display season)} of the gamelogs still being played, from gamelog_links.csv.'''
    links = pd.read_csv(_DATA / 'gamelog_links.csv', encoding='utf-8-sig')
    live = links[links['Active'].astype(str).str.upper() == 'TRUE']
    return {(str(lg).lower(), f'S{season}') for lg, season in zip(live['League'], live['Season'])}


def _decision_adjustments(league):
    '''Rows of the pitcher decision sheet for a league. Its Game IDs are already canonical (season*1000 + raw).'''
    try:
        pda = pd.read_csv(_DATA / 'pitcher_decision_adjustments.csv')
    except FileNotFoundError:
        return pd.DataFrame()
    return pda[pda['League'].astype(str).str.lower() == league]


def _input_hash(league, display_season, lineup_path):
    '''Fingerprint of everything a season's box scores are built from.'''
    h = hashlib.sha256(f'v{FORMAT_VERSION}'.encode())
    gamelog = _DATA / 'raw_gamelogs' / f'{league}_raw_gamelog_{display_season}.csv'
    for path in (lineup_path, gamelog):
        # line endings differ between a Windows checkout and the Linux runner
        h.update(path.read_bytes().replace(b'\r\n', b'\n') if path.exists() else b'missing')

    runs = load_adjustments()
    runs = runs[runs['League'].astype(str).str.lower() == league]
    h.update(runs.to_csv(index=False, lineterminator='\n').encode())
    h.update(_decision_adjustments(league).to_csv(index=False, lineterminator='\n').encode())

    h.update(json.dumps(sorted(_reddit_links(league, display_season).items())).encode())
    h.update(json.dumps(sorted(_session_dates(league, display_season).items())).encode())
    h.update(json.dumps(sorted(_parks(league, display_season).items())).encode())

    links = pd.read_csv(_DATA / 'gamelog_links.csv')
    active = links[(links['League'].astype(str).str.lower() == league) & links['Active']]
    h.update(','.join(active['Season'].astype(str)).encode())
    return h.hexdigest()[:16]


def _pos_label(code):
    '''Position code string to a label: 'H7' -> 'PH-LF'.'''
    return '-'.join(POS_NAMES.get(c, c) for c in norm_code(code))


def _load_season(league, base_season):
    '''Gamelog for one season (both halves of an A/B season), with the columns the stat pivots expect.'''
    df = _load_gamelogs(base_season, league, all_seasons=False)
    if df.empty:
        return df
    # box scores don't use these, but the shared pivot helpers sum them
    for col in ['RE24', 'Batter WAR', 'Pitcher WAR']:
        df[col] = 0
    return df


def _batting_lines(df):
    '''(Game ID, team, player ID) -> {AB, R, H, RBI, BB, K}'''
    cols = ['Game ID', 'Batter Team', 'Hitter ID']
    s = _hitting_pivot_stats(df, cols)

    # sacrifices don't count as at bats (matches get_hitting_stats.py)
    real = df[df['PA Type'] != 31]
    sac = real[((real['Exact Result'] == 'FO') & (real['Old Result'] == 'SAC'))
               | (real['Exact Result'] == 'BUNT SAC')]
    sac = sac.groupby(cols).size().reindex(s.index, fill_value=0)

    s['AB'] = s['PA'] - s['BB'] - sac
    s['K'] = s['SO']
    s = s[BATTING_COLS].fillna(0).astype(int)
    return {(int(g), t, int(p)): row for (g, t, p), row in zip(s.index, s.to_dict('records'))}


def _player_game_only(df):
    '''{(game ID, team, player ID): {'tb', 'rbi2', 'd0'}}: total bases, two-out RBI, and each 0-Diff as [inning, pitcher ID]'''
    cols = ['Game ID', 'Batter Team', 'Hitter ID']
    total_bases = _hitting_pivot_stats(df, cols)['TB']
    two_out = df[df['Outs'] == 2].groupby(cols)['RBI'].sum().reindex(total_bases.index, fill_value=0)
    players = {(int(g), t, int(p)): {'tb': int(tb), 'rbi2': int(rbi)}
               for (g, t, p), tb, rbi in zip(total_bases.index, total_bases, two_out)}
    zero = df[(df['Diff'] == 0) & df['Hitter ID'].notna() & df['Pitcher ID'].notna()]
    for r in zero.to_dict('records'):
        players[(int(r['Game ID']), r['Batter Team'], int(r['Hitter ID']))].setdefault('d0', []).append(
            [r['Inning'], int(r['Pitcher ID'])])
    return players


def _game_only_lines(df):
    '''
    The batting notes that cover only the game itself.

    Output:
        players - see _player_game_only
        risp - {(game ID, team): [hits, at bats]} with a runner on second and/or third
    '''
    players = _player_game_only(df)

    # same definition of an at bat with RISP as BARISP in get_hitting_stats.py
    cols = ['Game ID', 'Batter Team']
    in_position = df[df['OBC'].isin([2, 3, 4, 5, 6, 7])]
    s = _hitting_pivot_stats(in_position, cols)
    real = in_position[in_position['PA Type'] != 31]
    sac = real[((real['Exact Result'] == 'FO') & (real['Old Result'] == 'SAC'))
               | (real['Exact Result'] == 'BUNT SAC')]
    at_bats = s['PA'] - s['BB'] - sac.groupby(cols).size().reindex(s.index, fill_value=0)
    risp = {(int(g), t): [int(h), int(ab)] for (g, t), h, ab in zip(s.index, s['H'], at_bats)}
    return players, risp


_PA_TYPES = {1, 2, 3, 8, 9, 10, 31}  # same as the lineup entry app: rows that are a plate appearance
_LINEUP_SIZE = 9


def _row_start(row):
    '''(inning, half) a lineup row's first position began; (0, 0) for the game start.'''
    tokens = row['Innings'].split()
    return half_key(tokens[0]) if tokens and half_key(tokens[0]) else (0, 0)


def _split_assignments(game, lineup):
    '''
    For players on more than one lineup row of a game (one slot twice, two slots, or both teams), which row each
    of their gamelog rows belongs to. Plate appearances go by batting slot (the PA sequence index mod 9) and, when
    a player holds one slot twice, by the half-inning each row began. Rows without a PA (steals) follow the
    player's previous row.

    Output: ({(player ID): [lineup row labels]}, {gamelog row label: lineup row label}), labels from lineup.index
    '''
    counts = lineup['Player ID'].value_counts()
    multi = set(counts[counts > 1].index)
    assigned, warnings = {}, []
    for team, rows in lineup.groupby('Team'):
        team_log = game[game['Batter Team'] == team]
        slot_of, n = {}, 0
        for label, play in team_log.iterrows():
            if play['PA Type'] in _PA_TYPES and pd.notna(play['Hitter ID']):
                slot_of[label] = n % _LINEUP_SIZE + 1
                n += 1
        last = {}
        for label, play in team_log.iterrows():
            if pd.isna(play['Hitter ID']) or int(play['Hitter ID']) not in multi:
                continue
            pid = int(play['Hitter ID'])
            mine = rows[rows['Player ID'] == pid]
            if mine.empty:
                continue
            at = half_key(play['Inning'])
            choice = None
            if len(mine) == 1:
                choice = mine.index[0]
            elif label in slot_of:
                slot_rows = rows[rows['Batting Slot'] == slot_of[label]].sort_values('Slot Order')
                started = [i for i, r in slot_rows.iterrows() if _row_start(r) <= at]
                occupant = started[-1] if started else None
                if occupant in mine.index:
                    choice = occupant
                else:
                    pool = mine[mine['Batting Slot'] == slot_of[label]]
                    pool = pool if len(pool) else mine
                    started = [i for i, r in pool.iterrows() if _row_start(r) <= at]
                    choice = (started or list(pool.index))[-1]
                    warnings.append(f'{team} player {pid} at {play["Inning"]}: lineup does not match the batting order')
            elif (team, pid) in last:
                choice = last[(team, pid)]
            else:
                started = [i for i, r in mine.iterrows() if _row_start(r) <= at]
                choice = (started or list(mine.index))[-1]
            last[(team, pid)] = choice
            assigned[label] = choice
    return multi, assigned, warnings


def _left_on_base(game):
    '''
    {team: runners left on base}. For each half inning: everyone who reached the plate or started on base
    (ghost runners), less those who scored and the outs made.
    '''
    completed = _hitting_pivot_stats(game, ['Inning'])['PA']
    final_half = game['Inning'].iloc[-1]
    left = {}
    for inning, half in game.groupby('Inning', sort=False):
        outs = 3
        if inning == final_half:  # the game can end before the third out
            last = half.iloc[-1]
            runners = ['r' if last['OBC'] in on else None for on in ((1, 4, 5, 7), (2, 4, 6, 7), (3, 5, 6, 7))]
            play = _simulate_runners(runners, last['Outs'], last['Exact Result'], last['Diff'], last['Season'],
                                     last['PA Type'], 'r', last['Lineout Season'])
            outs = min(3, int(last['Outs']) + play['outs'])
        team = half['Batter Team'].iloc[0]
        stranded = int(completed[inning]) + int((half['PA Type'] == 0).sum()) - int(half['Run'].sum()) - outs
        left[team] = left.get(team, 0) + stranded
    return left


def _inherited_runners(df):
    '''
    (game ID, pitching team, pitcher ID) -> [runners inherited, how many of them scored], for pitchers who came
    in with runners on. Found by replaying each half inning with a distinct marker for every runner. A runner who
    scores after further pitching changes still counts as scored for everyone who inherited them. On a fielder's
    choice the inherited status moves along with the run responsibility, as in _pass_charges.
    '''
    inherited = {}
    # trailing runners of a multisteal (PA type 15) already move on the lead runner's row
    for (game_id, _), half in df[df['PA Type'] != 15].groupby(['Game ID', 'Inning'], sort=False):
        runners, pitcher = [None, None, None], None
        inheritors = {}  # runner marker -> pitchers who inherited that runner
        for number, play in enumerate(half.to_dict('records'), start=1):  # markers must be truthy
            if pd.notna(play['Pitcher ID']):
                key = (int(game_id), play['Pitcher Team'], int(play['Pitcher ID']))
                if pitcher is not None and key != pitcher:
                    for runner in (r for r in runners if r is not None):
                        inheritors[runner] = inheritors[runner] + [key]
                        inherited.setdefault(key, [0, 0])[0] += 1
                pitcher = key
            inheritors[number] = []
            outcome = _simulate_runners(runners, play['Outs'], play['Exact Result'], play['Diff'], play['Season'],
                                        play['PA Type'], number, play['Lineout Season'])
            _pass_charges(runners, outcome, number, inheritors)
            runners = outcome['runners']
            for runner in outcome['runs']:
                for key in inheritors[runner]:
                    inherited[key][1] += 1
    return inherited


def _pitching_lines(df):
    '''(Game ID, team) -> list of pitcher rows, in order of appearance.'''
    cols = ['Game ID', 'Pitcher Team', 'Pitcher ID']
    ghosts = df[df['Charged Pitcher ID'].isna() & (df['Run'] > 0)]  # ghost runners, or who replaced them on a FC
    df = df[df['Pitcher ID'].notna()]  # ghost runner rows have no pitcher
    s = _pitching_pivot_stats(df, cols)

    # groundouts and flyouts as the season stats count them (GO and FO in get_pitching_stats.py)
    real = df[df['PA Type'] != 31]
    ground = real['Exact Result'].isin(['RGO', 'BUNT GO', 'BUNT DP']) | (
        (real['Exact Result'] == 'LGO') & (real['Old Result'] != 'LO'))
    s['GO'] = real[ground].groupby(cols).size().reindex(s.index, fill_value=0)
    s['FO'] = real[real['Exact Result'] == 'FO'].groupby(cols).size().reindex(s.index, fill_value=0)

    # R is every run charged to the pitcher. As in real baseball, a ghost runner who scores is an unearned
    # run (R but not ER) for the pitcher who started that half-inning. LLR's unearned runs already differ
    # through its 'Earned Run' column.
    s['R'] = _charged_runs(df, cols, 'Run')
    starters = df.drop_duplicates(['Game ID', 'Inning']).set_index(['Game ID', 'Inning'])
    for ghost in ghosts.to_dict('records'):
        first = starters.loc[(ghost['Game ID'], ghost['Inning'])]
        s.loc[(ghost['Game ID'], first['Pitcher Team'], first['Pitcher ID']), 'R'] += ghost['Run']
    s['K'] = s['SO']
    s['Outs'] = (s['IP'] * 3).round()
    s = s[PITCHING_COLS + ['Outs', 'GO', 'FO', 'BF']].fillna(0).astype(int)
    stats = dict(zip(s.index, s.to_dict('records')))

    lines = {}
    for key in df[cols].drop_duplicates().itertuples(index=False, name=None):
        g, team, pid = key
        row = stats[key]
        pitcher = {'id': int(pid), 'outs': row['Outs'], 's': [row[c] for c in PITCHING_COLS],
                   'gofo': [row['GO'], row['FO']], 'bf': row['BF']}
        # each 500-Diff as [inning, batter ID]
        hits = df[(df['Game ID'] == g) & (df['Pitcher ID'] == pid) & (df['Diff'] == 500) & df['Hitter ID'].notna()]
        if len(hits):
            pitcher['d500'] = [[i, int(b)] for i, b in zip(hits['Inning'], hits['Hitter ID'])]
        lines.setdefault((int(g), team), []).append(pitcher)
    return lines


def _line_score(game):
    '''Teams, and runs by inning and hits for each side. A half-inning that was never played is None.'''
    top = game[game['Inning'].str.startswith('T')]
    bottom = game[game['Inning'].str.startswith('B')]
    away = top['Batter Team'].iloc[0]
    home = bottom['Batter Team'].iloc[0] if len(bottom) else top['Pitcher Team'].iloc[0]

    innings = int(game['Inning'].str[1:].astype(int).max())
    sides = []
    for letter in 'TB':
        runs = []
        for n in range(1, innings + 1):
            half = game[game['Inning'] == f'{letter}{n}']
            runs.append(int(half['Run'].sum()) if len(half) else None)
        sides.append(runs)
    return away, home, sides[0], sides[1]


def _score_columns_disagree(game, away_runs, home_runs):
    '''
    The gamelog's Away/Home Score columns hold the score before each play, so the final score may exceed their
    maximum only by what the last play drove in (and only for the team batting at the end).
    '''
    real = game[game['PA Type'] != 0]
    last_half = real['Inning'].iloc[-1][0]
    for letter, col, total in (('T', 'Away Score', away_runs), ('B', 'Home Score', home_runs)):
        logged = pd.to_numeric(game[col], errors='coerce').max()
        extra = total - logged
        if pd.notna(logged) and not (extra == 0 or (letter == last_half and 0 < extra <= 4)):
            return True
    return False


def _clean_id(value):
    return None if value is None or pd.isna(value) else int(value)


def _game_decisions(wls, adjustments, pitcher_ids, game_id, warn):
    '''{'W': id, 'L': id, 'SV': id} for one game, with the decision sheet applied on top of the computed ones.'''
    dec = {k: None for k in ('W', 'L', 'SV')}
    if game_id in wls.index:
        dec = {k: _clean_id(wls.at[game_id, k]) for k in dec}

    for row in adjustments.to_dict('records'):
        for key, name in (('W', 'Win'), ('L', 'Loss')):
            removed, added = _clean_id(row[f'{name}-']), _clean_id(row[f'{name}+'])
            if removed is not None:
                if dec[key] == removed:
                    dec[key] = None
                elif game_id in wls.index:
                    warn(f'game {game_id}: decision sheet removes a {key} from {removed}, who did not have it')
            if added is not None:
                if added not in pitcher_ids:
                    warn(f'game {game_id}: decision sheet gives a {key} to {added}, who did not pitch in it')
                dec[key] = added
    return dec


def _special_ending(adjustments):
    '''
    'derby' or 'forfeit' if the decision sheet's Notes say the game was settled that way, else None. In either
    case the logged score does not show who won.
    '''
    if not len(adjustments):
        return None
    for note in adjustments['Notes'].dropna().astype(str):
        if note.strip().upper() == 'HRD':
            return 'derby'
        if 'forfeit' in note.lower():
            return 'forfeit'
    return None


def _build_season(league, display_season, lineup_path, season_df, warn):
    '''Output: list of box score dicts for every game in one lineup file.'''
    season_value, base, is_b = _parse_season(display_season[1:])
    df = season_df[season_df['Display Season'] == display_season] if len(season_df) else season_df

    lineups = pd.read_csv(lineup_path, dtype={'Pos': str, 'Innings': str})
    lineups[['Pos', 'Innings']] = lineups[['Pos', 'Innings']].fillna('')
    lineups['GameKey'] = [_game_key(base, g, is_b) for g in lineups['Game ID']]

    missing = sorted(set(lineups['GameKey']) - set(df['Game ID'] if len(df) else []))
    if missing:
        warn(f'{len(missing)} lineup game(s) are not in the gamelog and were skipped: {missing[:10]}')

    round_label = make_round_label_fn(df) if league.endswith('_playoff') and len(df) else None
    active_season, active_session = get_active_session(df, league) if len(df) else (None, None)

    season_log = df  # season-to-date stats count every game, with or without a lineup
    df = df[df['Game ID'].isin(lineups['GameKey'])] if len(df) else df
    if df.empty:
        return []

    batting = _batting_lines(df)
    pitching = _pitching_lines(df)
    game_only, risp = _game_only_lines(df)
    for (game_id, team, pid), counts in _inherited_runners(df).items():
        next(p for p in pitching[(game_id, team)] if p['id'] == pid)['ir'] = counts
    wls = get_game_level_decisions(season_log, active_season, active_session, lineup_game_ids(league))
    wls = wls.set_index(wls['Game ID'].astype(int))

    runs_adj = _normalize(load_adjustments(), league)
    runs_adj = runs_adj[runs_adj['Season'] == season_value]
    dec_adj = _decision_adjustments(league)
    if len(dec_adj):
        dec_adj = dec_adj[[_parse_season(s)[0] == season_value for s in dec_adj['Season']]]

    # decisions (with the sheet applied) for every game, so that pitchers' records are complete
    decisions = {}
    for game_id, ids in season_log[season_log['Pitcher ID'].notna()].groupby('Game ID')['Pitcher ID']:
        game_id = int(game_id)
        adj = dec_adj[dec_adj['Game ID'] == game_id] if len(dec_adj) else dec_adj
        decisions[game_id] = _game_decisions(wls, adj, {int(p) for p in ids}, game_id, warn)

    pitched = {}
    for (game_id, _), rows in pitching.items():
        pitched.setdefault(game_id, set()).update(p['id'] for p in rows)
    to_date_bat, to_date_pit = season_to_date(
        season_log, decisions,
        batters={int(g): {int(p) for p in rows['Player ID']} for g, rows in lineups.groupby('GameKey')},
        pitchers=pitched)
    records = team_records(season_log, decisions, finished={int(g) for g in wls.index})

    reddit = _reddit_links(league, display_season)
    dates = _session_dates(league, display_season)
    parks = _parks(league, display_season)
    # from S5 on, every MLR and MiLR team is expected to be on the parks sheet
    has_parks = league.removesuffix('_playoff') in ('mlr', 'milr') and base >= 5
    # leagues with fielding errors (LLR) log them as PA types 31 (batter reached), 32 (error on its own) and 33
    # (caught stealing on an error); each is charged to the fielding team, which is the pitcher's team
    error_rows = df[df['PA Type'].isin([31, 32, 33])]
    has_errors = bool(error_rows.size)
    errors = error_rows.groupby(['Game ID', 'Pitcher Team']).size()
    games = []
    lineup_groups = dict(tuple(lineups.groupby('GameKey')))
    for game_id, game in df.groupby('Game ID'):
        game_id = int(game_id)
        away, home, away_runs, home_runs = _line_score(game)
        lineup = lineup_groups[game_id]
        session = int(game['Session'].iloc[0])

        hitters = game[game['Hitter ID'].notna()]
        listed = set(zip(lineup['Team'], lineup['Player ID']))
        unlisted = {(t, int(p)) for t, p in zip(hitters['Batter Team'], hitters['Hitter ID'])} - listed
        if unlisted:
            warn(f'game {game_id}: logged batter(s) missing from the lineup: {sorted(unlisted)}')

        # a player on several lineup rows (two slots, one slot twice, or both teams) has his line split by row
        split_ids, assigned, split_warnings = _split_assignments(game, lineup)
        for msg in split_warnings:
            warn(f'game {game_id}: {msg}')
        row_lines = {}
        for label in sorted(set(assigned.values())):
            part = game[[assigned.get(i) == label for i in game.index]]
            team, pid = lineup.at[label, 'Team'], int(lineup.at[label, 'Player ID'])
            row_lines[label] = {
                'line': _batting_lines(part).get((game_id, team, pid)),
                'only': _player_game_only(part).get((game_id, team, pid), {}),
                'n': _batting_by_game(part).get(game_id, {}).get(pid, {})}

        left = _left_on_base(game)
        teams = []
        for team, runs, half in ((away, away_runs, 'T'), (home, home_runs, 'B')):
            rows = lineup[lineup['Team'] == team].sort_values(['Batting Slot', 'Slot Order'])
            if rows.empty:
                warn(f'game {game_id}: no lineup rows for {team}')

            bat, seen, subs, in_slot = [], {}, [], {}
            for label, r in zip(rows.index, rows.to_dict('records')):
                pid = int(r['Player ID'])
                replaced = in_slot.get(r['Batting Slot'])
                in_slot[r['Batting Slot']] = pid
                entry = {'id': pid, 'slot': int(r['Batting Slot']), 'sub': int(r['Slot Order']) > 1,
                         'pos': _pos_label(r['Pos'])}
                if r['Innings']:
                    entry['inn'] = r['Innings']
                split = pid in split_ids
                if split:
                    # each row gets only its own plate appearances; the rates and season totals are the player's
                    part = row_lines.get(label, {})
                    line = part.get('line')
                    entry['s'] = [line[c] if line else 0 for c in BATTING_COLS]
                    entry.update(to_date_bat.get((game_id, pid), {}))
                    entry['n'] = {k: [part.get('n', {}).get(k, 0), v[1]] for k, v in entry.get('n', {}).items()
                                  if part.get('n', {}).get(k)}
                    entry.update({k: v for k, v in part.get('only', {}).items() if v})
                else:
                    line = batting.get((game_id, team, pid))
                    entry['s'] = [line[c] if line else 0 for c in BATTING_COLS]
                    entry.update(to_date_bat.get((game_id, pid), {}))
                    entry.update({k: v for k, v in game_only.get((game_id, team, pid), {}).items() if v})
                if not entry.get('n'):
                    entry.pop('n', None)
                if pid not in seen:
                    seen[pid] = entry  # runs-scored adjustments land on a player's first row
                if r['Pos'][:1] in ('H', 'R') and replaced is not None:
                    subs.append((entry, r['Pos'][0], replaced, (r['Innings'].split() or [''])[0]))
                bat.append(entry)

            # pinch hitters (a, b, ...) and pinch runners (1, 2, ...) are marked in the order they entered
            marks = {'H': iter('abcdefghijklmnopqrstuvwxyz'), 'R': iter(range(1, 100))}
            def entered(sub):
                inn = sub[3]
                return (0, int(inn[1:]), inn[0] == 'B') if re.fullmatch(r'[TB]\d+', inn) else (1, 0, False)
            notes = []
            for entry, kind, replaced, inn in sorted(subs, key=entered):  # stable: ties keep lineup order
                entry['mark'] = str(next(marks[kind], '?'))
                notes.append({'mark': entry['mark'], 'kind': kind, 'for': replaced, 'inn': inn})

            pit = pitching.get((game_id, team), [])
            hits = int(sum(batting[k]['H'] for k in {(game_id, team, p) for _, p in listed | unlisted}
                           if k in batting))
            teams.append({'team': team, 'line': runs, 'r': sum(x for x in runs if x is not None), 'h': hits,
                          'batting': bat, 'pitching': pit, 'subs': notes,
                          'risp': risp.get((game_id, team), [0, 0]), 'lob': left.get(team, 0), '_seen': seen})
            if has_errors:
                teams[-1]['e'] = int(errors.get((game_id, team), 0))
            if teams[-1]['lob'] < 0:
                warn(f'game {game_id}: {team} has a negative left on base count')

            logged_r = sum(batting[(game_id, team, p)]['R'] for p in seen if (game_id, team, p) in batting)
            if logged_r != teams[-1]['r']:
                warn(f'game {game_id}: {team} batters have {logged_r} R but the line score has {teams[-1]["r"]}')

        # runs the gamelog credits to the wrong player (or to nobody); the team total is not affected
        for r in runs_adj[runs_adj['GameKey'] == game_id].itertuples(index=False):
            side = next((t for t in teams if t['team'] == r.Team), None)
            for pid, delta in ((r.RunPlus, 1), (r.RunMinus, -1)):
                if pd.isna(pid):
                    continue
                entry = side['_seen'].get(int(pid)) if side else None
                if entry is None:
                    warn(f'game {game_id}: runs-scored adjustment for {int(pid)} ({r.Team}) matches no lineup player')
                    continue
                entry['s'][BATTING_COLS.index('R')] += delta
                if entry['s'][BATTING_COLS.index('R')] < 0:
                    warn(f'game {game_id}: player {int(pid)} has negative R after adjustments')

        if _score_columns_disagree(game, teams[0]['r'], teams[1]['r']):
            warn(f'game {game_id} (session {session}): Run column totals {teams[0]["r"]}-{teams[1]["r"]} '
                 f'disagree with the gamelog score columns')

        adj = dec_adj[dec_adj['Game ID'] == game_id] if len(dec_adj) else dec_adj
        dec = decisions[game_id]
        winner = max(teams, key=lambda t: t['r'])
        # a log can show one pitcher on both teams: W / SV then belong to the winning side, L to the other
        both = {p['id'] for p in teams[0]['pitching']} & {p['id'] for p in teams[1]['pitching']}
        if both:
            warn(f'game {game_id}: pitcher(s) {sorted(both)} logged pitching for both teams')
        for t in teams:
            for p in t['pitching']:
                got = [k for k, v in dec.items() if v == p['id']]
                if p['id'] in both:
                    got = [k for k in got if (k != 'L') == (t is winner)]
                so_far = to_date_pit[(game_id, p['id'])]
                p['era'] = so_far['era']
                if so_far['n']:
                    p['n'] = so_far['n']
                if got:
                    p['dec'] = got[0]
                    # season record after this game: saves for the closer, W-L otherwise
                    p['rec'] = str(so_far['SV']) if got[0] == 'SV' else f"{so_far['W']}-{so_far['L']}"
            del t['_seen']
            if (game_id, t['team']) in records:
                t['record'] = records[(game_id, t['team'])]

        for t, opponent in ((teams[0], teams[1]), (teams[1], teams[0])):
            allowed = sum(p['s'][PITCHING_COLS.index('R')] for p in t['pitching'])
            if allowed != opponent['r']:
                warn(f'game {game_id}: {t["team"]} pitchers have {allowed} R but {opponent["r"]} run(s) scored')
            for p in t['pitching']:
                if p['s'][PITCHING_COLS.index('ER')] > p['s'][PITCHING_COLS.index('R')]:
                    warn(f'game {game_id}: pitcher {p["id"]} has more ER than R')

        record = {'id': game_id, 'session': session}
        # details about the game itself, shown at the foot of the box score
        info = {}
        if session in dates:
            info['date'] = dates[session]
        park = parks.get(home)
        if park is None and has_parks:
            warn(f'game {game_id}: no park listed for {home}')
        else:
            info['park'] = park or _NEUTRAL_PARK
        if info:
            record['info'] = info
        if game_id in reddit:
            record['reddit'] = reddit[game_id]
        if round_label:
            record['round'] = round_label(display_season, session)
        ending = _special_ending(adj)
        if ending:
            won = [side for side, t in zip(('away', 'home'), teams)
                   if any(p.get('dec') == 'W' for p in t['pitching'])]
            if len(won) == 1:
                record['ending'], record['winner'] = ending, won[0]
            else:
                warn(f'game {game_id}: marked as a {ending} but no single side has the win')
        record['away'], record['home'] = teams
        games.append(record)

    for gid in sorted(set(runs_adj['GameKey']) - set(df['Game ID'])):
        warn(f'runs-scored adjustment for game {gid} matches no box score')

    return sorted(games, key=lambda g: (g['session'], g['id']))


def generate_box_scores(force=False, league=None, season=None):
    '''Build every season of box scores whose inputs changed (or all of them with force=True).'''
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    index_path = _OUT_DIR / 'index.json'
    try:
        index = {(e['league'], e['season']): e for e in json.loads(index_path.read_text())['seasons']}
    except FileNotFoundError:
        index = {}

    cache_key, season_df = None, None
    built = games_built = 0
    failed = []
    for lg, display_season, path in _lineup_files(league, season):
        digest = _input_hash(lg, display_season, path)
        out = _OUT_DIR / f'{lg}_{display_season}.json'
        if not force and out.exists() and index.get((lg, display_season), {}).get('hash') == digest:
            continue

        print(f'Building box scores for {lg} {display_season}...')
        base = int(re.sub(r'\D', '', display_season))
        # a season that won't build keeps its last file, and the others are still built
        try:
            with warnings.catch_warnings():
                # pandas FutureWarning / SettingWithCopy noise from the shared loaders and decision logic
                warnings.simplefilter('ignore')
                if cache_key != (lg, base):  # 8A and 8B share one load
                    cache_key, season_df = (lg, base), _load_season(lg, base)
                games = _build_season(lg, display_season, path, season_df,
                                      lambda msg: print(f'  WARNING: {lg} {display_season}: {msg}'))
        except Exception:
            traceback.print_exc()
            failed.append(f'{lg} {display_season}')
            continue

        out.write_text(json.dumps({'games': games}, separators=(',', ':')) + '\n', newline='\n')
        index[(lg, display_season)] = {'league': lg, 'season': display_season, 'games': len(games), 'hash': digest,
                                      'ids': [g['id'] for g in games]}
        built += 1
        games_built += len(games)

    # forget seasons whose lineup file no longer exists
    present = {(lg, s) for lg, s, _ in _lineup_files()}
    active = _active_seasons()  # always current, whether or not the season was rebuilt
    entries = [{**index[k], 'active': k in active}
               for k in sorted(index, key=lambda k: (k[0], int(re.sub(r'\D', '', k[1])), k[1]))
               if k in present]
    index_path.write_text(json.dumps({'seasons': entries}, indent=2) + '\n', newline='\n')
    print(f'Box scores: rebuilt {built} season(s), {games_built} game(s); '
          f'{sum(e["games"] for e in entries)} game(s) available.')
    if failed:
        raise RuntimeError(f'Box scores failed for: {", ".join(failed)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate simple box scores for games with saved lineups.')
    parser.add_argument('--force', action='store_true', help='rebuild even if nothing changed')
    parser.add_argument('--league', help='only this league, e.g. mlr')
    parser.add_argument('--season', help="only this season, e.g. 12 or 8B")
    args = parser.parse_args()
    generate_box_scores(args.force, args.league, args.season)
