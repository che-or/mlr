'''
Which games are finished, for records and pitcher decisions.

A game is finished when its session is over, or (in the session being played) when it has a saved lineup, since a
lineup is only entered once the game is done. Decisions (W/L/SV...), team records and the schedules all use this one
definition, so they always agree. Run from the scripts/ directory like the rest.
'''
import re
from pathlib import Path

import pandas as pd

from game_played_adjustments import _game_key

_DATA = Path(__file__).resolve().parent.parent / 'data'
_LINEUP_FILE = re.compile(r'(.+)_S(\d+)([AB]?)\.csv')


def lineup_game_ids(league):
    '''Canonical Game IDs (season*1000 + raw, +500 for 8B) of every game with a saved lineup in one league.'''
    ids = set()
    for path in (_DATA / 'game_lineups').glob(f'{league.lower()}_S*.csv'):
        m = _LINEUP_FILE.fullmatch(path.name)
        if not m or m.group(1) != league.lower():
            continue
        base, half = int(m.group(2)), m.group(3)
        games = pd.read_csv(path, usecols=['Game ID'])['Game ID'].dropna().unique()
        ids.update(_game_key(base, g, half == 'B') for g in games)
    return ids


def finished_game_ids(df, league):
    '''
    Game IDs in a gamelog dataframe that are finished: every game outside the ongoing session, plus the games of the
    ongoing session that have a saved lineup.
    '''
    from determine_pitcher_decisions import get_active_session
    active_season, active_session = get_active_session(df, league)
    games = df.drop_duplicates('Game ID')
    if active_season is None or active_session is None:
        return {int(g) for g in games['Game ID']}
    ongoing = (games['Season'] == active_season) & (games['Session'] == active_session)
    return {int(g) for g in games.loc[~ongoing, 'Game ID']} | (lineup_game_ids(league) & {int(g) for g in games['Game ID']})
