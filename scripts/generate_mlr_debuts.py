'''
Each player's MLR debut: the first game they appear in (batting, running or pitching) in an MLR gamelog.

Writes docs/generated/mlr_debuts.json for the player pages:

    {player ID: [league, season, session, team, opponent, 'H' or 'A', game ID]}

where session is the round (WC, DS, CS, PC) for a playoff game,

with league 'mlr' or 'mlr_playoff', season like 'S5', and the game ID the box scores use (season * 1000 + the log's).

The first game comes from the gamelog (batting, running or pitching), the saved lineups (which include pinch runners
and defensive replacements with no plate appearance) and the game-played adjustments sheet, whichever is earliest.
It is in the regular season unless the player only ever appeared in the playoffs, or the playoffs of an earlier
season came first. Run from the scripts/ directory.
'''
import json
import re
from pathlib import Path

import pandas as pd

from get_single_game_stats import PLAYOFF_ROUNDS

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
_OUT = _SCRIPT_DIR.parent / 'docs' / 'generated' / 'mlr_debuts.json'

_COLUMNS = ['Hitter ID', 'Pitcher ID', 'Game ID', 'Session', 'Inning', 'Batter Team', 'Pitcher Team']


def _first_appearances(df):
    '''One row per player ID in a gamelog: game, session, team, opponent and home or away of the first play.'''
    df = df.reset_index(drop=True)
    df['Row'] = df.index  # order in the log
    batting = df[df['Hitter ID'].notna()].assign(
        ID=lambda d: d['Hitter ID'].astype(int), Team=lambda d: d['Batter Team'],
        Opponent=lambda d: d['Pitcher Team'], Side=lambda d: d['Inning'].str[0].map({'T': 'A', 'B': 'H'}))
    pitching = df[df['Pitcher ID'].notna()].assign(
        ID=lambda d: d['Pitcher ID'].astype(int), Team=lambda d: d['Pitcher Team'],
        Opponent=lambda d: d['Batter Team'], Side=lambda d: d['Inning'].str[0].map({'T': 'H', 'B': 'A'}))
    both = pd.concat([batting, pitching]).sort_values('Row', kind='stable')
    return both.drop_duplicates('ID').rename(columns={'Game ID': 'Game'})[['ID', 'Game', 'Session', 'Team', 'Opponent', 'Side']]


def _game_teams(df):
    '''{game ID: (away, home)} for every game in a gamelog.'''
    top = df[df['Inning'].str.startswith('T')].drop_duplicates('Game ID')
    return {int(g): (away, home) for g, away, home in zip(top['Game ID'], top['Batter Team'], top['Pitcher Team'])}


def _lineup_appearances(league, season):
    '''[(player ID, raw game ID, session, team)] for everyone in the saved lineups of a season, pinch runners and
    defensive replacements included: they have no plate appearance, so the gamelog never shows them.'''
    path = _DATA / 'game_lineups' / f'{league}_S{season}.csv'
    if not path.exists():
        return []
    lineup = pd.read_csv(path, usecols=['Session', 'Game ID', 'Team', 'Player ID'])
    return [(int(p), int(g), int(s), t) for p, g, s, t in
            zip(lineup['Player ID'], lineup['Game ID'], lineup['Session'], lineup['Team'])]


def _adjustment_appearances(league, season):
    '''The same from the game-played adjustments sheet, which credits games the gamelog does not show.'''
    try:
        sheet = pd.read_csv(_DATA / 'game_played_adjustments.csv', dtype={'Season': str})
    except FileNotFoundError:
        return []
    sheet = sheet[(sheet['League'].astype(str).str.lower() == league) & (sheet['Season'] == str(season))]
    return [(int(p), int(g), int(s), str(t).strip()) for p, g, s, t in
            zip(sheet['ID'], sheet['Game ID'], sheet['Session'], sheet['Team'])]


def generate_mlr_debuts():
    best = {}  # player ID -> (order, record): the earliest game wins, whichever source shows it

    def consider(pid, season, league, raw_game, session, team, teams, last_session):
        away, home = teams.get(raw_game, (None, None))
        if team not in (away, home):
            return  # a game the gamelog does not have, or a team that did not play in it
        order = (season, league == 'mlr_playoff', session, raw_game)
        if pid not in best or order < best[pid][0]:
            side = 'A' if team == away else 'H'
            # playoff sessions are the rounds, counted back from the last one played
            shown = PLAYOFF_ROUNDS[last_session - session] if league == 'mlr_playoff' and 0 <= last_session - session < len(PLAYOFF_ROUNDS) else session
            best[pid] = (order, [league, f'S{season}', shown, team, home if side == 'A' else away, side,
                                 season * 1000 + raw_game])

    seasons = sorted(int(re.sub(r'\D', '', p.stem.rsplit('_S', 1)[1])) for p in (_DATA / 'raw_gamelogs').glob('mlr_raw_gamelog_S*.csv'))
    for season in seasons:
        for league in ('mlr', 'mlr_playoff'):  # a season's regular season comes before its playoffs
            path = _DATA / 'raw_gamelogs' / f'{league}_raw_gamelog_S{season}.csv'
            if not path.exists():
                continue
            df = pd.read_csv(path, usecols=_COLUMNS)
            if df.empty:
                continue
            teams = _game_teams(df)
            last_session = int(df['Session'].max())
            for r in _first_appearances(df).itertuples(index=False):
                consider(int(r.ID), season, league, int(r.Game), int(r.Session), r.Team, teams, last_session)
            for pid, game, session, team in _lineup_appearances(league, season) + _adjustment_appearances(league, season):
                consider(pid, season, league, game, session, team, teams, last_session)

    debuts = {str(pid): record for pid, (_, record) in best.items()}
    _OUT.write_text(json.dumps(debuts, separators=(',', ':')) + '\n', newline='\n')
    print(f'MLR debuts: {len(debuts)} player(s).')


if __name__ == '__main__':
    generate_mlr_debuts()
