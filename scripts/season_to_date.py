'''
Season-to-date stats for box scores: where each player stood after each game.

Games are accumulated in (Session, Game ID) order, including the current one, from the whole season's gamelog
(so games without a box score still count). Totals are per player, across teams. Formulas match
get_hitting_stats.py / get_pitching_stats.py.
'''
import collections

import pandas as pd

from get_single_game_stats import _hitting_pivot_stats, _pitching_pivot_stats

# counting stats listed under the batting tables, in display order
NOTE_STATS = ['2B', '3B', 'HR', 'RBI', 'IBB', 'GIDP', 'GITP', 'SB', 'CS', 'Auto K']
_BATTING_TOTALS = NOTE_STATS + ['H', 'BB', 'AB', 'SF', 'TB']
PITCHING_NOTE_STATS = ['Auto BB']

INNINGS_PER_ERA = 6


def _per_game(stats):
    '''Pivot output indexed by (Game ID, player ID) -> {game: {player: {stat: count}}}'''
    games = collections.defaultdict(dict)
    for (game_id, pid), row in zip(stats.index, stats.to_dict('records')):
        games[int(game_id)][int(pid)] = {k: int(v) for k, v in row.items()}
    return games


def _batting_by_game(df):
    cols = ['Game ID', 'Hitter ID']
    s = _hitting_pivot_stats(df, cols)

    # sacrifices are not at bats; sacrifice flies still count against OBP (as in get_hitting_stats.py)
    real = df[df['PA Type'] != 31]
    sf = real[(real['Exact Result'] == 'FO') & (real['Old Result'] == 'SAC')]
    sh = real[real['Exact Result'] == 'BUNT SAC']
    tp = real[(real['Exact Result'] == 'LGO') & (real['Old Result'] == 'TP')]
    s['GITP'] = tp.groupby(cols).size().reindex(s.index, fill_value=0)
    s['SF'] = sf.groupby(cols).size().reindex(s.index, fill_value=0)
    s['AB'] = s['PA'] - s['BB'] - s['SF'] - sh.groupby(cols).size().reindex(s.index, fill_value=0)

    return _per_game(s[_BATTING_TOTALS].fillna(0))


def _pitching_by_game(df):
    s = _pitching_pivot_stats(df[df['Pitcher ID'].notna()], ['Game ID', 'Pitcher ID'])
    s['Outs'] = (s['IP'] * 3).round()
    return _per_game(s[['ER', 'Outs'] + PITCHING_NOTE_STATS].fillna(0))


def _rates(t):
    '''BA and OPS from running totals; None where the season pages show no value.'''
    ab, obp_chances = t['AB'], t['AB'] + t['BB'] + t['SF']
    ba = t['H'] / ab if ab else None
    ops = (t['H'] + t['BB']) / obp_chances + t['TB'] / ab if ab else None
    # 6 places, not 3: the page rounds, so it rounds exactly like the season pages
    return {'ba': None if ba is None else round(ba, 6), 'ops': None if ops is None else round(ops, 6)}


def _era(t):
    if t['Outs']:
        return round(t['ER'] / (t['Outs'] / 3) * INNINGS_PER_ERA, 6)
    return 'Inf.' if t['ER'] else None


def team_records(df, decisions, finished):
    '''
    Each team's record after each of its games. The winner and loser are the teams of the W and L pitchers, so the
    decision adjustment sheet (derbies, forfeits) applies. A finished game with neither is a tie.

        finished - game IDs that are over (games of the in-progress session get no record)

    Output: {(game ID, team): 'W-L', or 'W-L-T' once the team has a tie}
    '''
    totals = collections.defaultdict(collections.Counter)
    records = {}
    games = dict(tuple(df.groupby('Game ID')))
    order = df.drop_duplicates('Game ID').sort_values(['Session', 'Game ID'])['Game ID']
    for game_id in order:
        if int(game_id) not in finished:
            continue
        game = games[game_id]
        runs = game.groupby('Batter Team')['Run'].sum()
        teams = list(pd.unique(game[['Batter Team', 'Pitcher Team']].dropna().values.ravel()))
        results = {}
        for key, result in (('W', 'W'), ('L', 'L')):
            pid = decisions.get(int(game_id), {}).get(key)
            if pid is None:
                continue
            sides = list(game.loc[game['Pitcher ID'] == pid, 'Pitcher Team'].unique())
            if sides:
                # a log can show one pitcher on both teams: take the side that fits the score
                pick = max if key == 'W' else min
                results[pick(sides, key=lambda t: runs.get(t, 0))] = result
        for team in teams:
            result = results.get(team) if results else 'T'
            if result:
                totals[team][result] += 1
            total = totals[team]
            ties = f"-{total['T']}" if total['T'] else ''
            records[(int(game_id), team)] = f"{total['W']}-{total['L']}{ties}"
    return records


def season_to_date(df, decisions, batters, pitchers):
    '''
        df - gamelog for one whole season
        decisions - {game ID: {'W': id, 'L': id, 'SV': id}} for every game in it
        batters / pitchers - {game ID: set of player IDs} to report on

    Output:
        batting  - {(game ID, player ID): {'ba', 'ops', 'n': {stat: [this game, season]}}}
        pitching - {(game ID, player ID): {'era', 'W', 'L', 'SV', 'n': {stat: [this game, season]}}}
    '''
    batting_games, pitching_games = _batting_by_game(df), _pitching_by_game(df)
    bat_totals = collections.defaultdict(collections.Counter)
    pit_totals = collections.defaultdict(collections.Counter)
    batting, pitching = {}, {}

    order = df.drop_duplicates('Game ID').sort_values(['Session', 'Game ID'])['Game ID']
    for game_id in (int(g) for g in order):
        for pid, line in batting_games.get(game_id, {}).items():
            bat_totals[pid].update(line)
        for pid, line in pitching_games.get(game_id, {}).items():
            pit_totals[pid].update(line)
        for key, pid in decisions.get(game_id, {}).items():
            if pid is not None:
                pit_totals[pid][key] += 1

        for pid in batters.get(game_id, ()):
            total = bat_totals[pid]
            today = batting_games.get(game_id, {}).get(pid, {})
            notes = {stat: [today[stat], total[stat]] for stat in NOTE_STATS if today.get(stat)}
            batting[(game_id, pid)] = {**_rates(total), 'n': notes}
        for pid in pitchers.get(game_id, ()):
            total = pit_totals[pid]
            today = pitching_games.get(game_id, {}).get(pid, {})
            notes = {stat: [today[stat], total[stat]] for stat in PITCHING_NOTE_STATS if today.get(stat)}
            pitching[(game_id, pid)] = {'era': _era(total), 'W': total['W'], 'L': total['L'], 'SV': total['SV'],
                                        'n': notes}

    return batting, pitching
