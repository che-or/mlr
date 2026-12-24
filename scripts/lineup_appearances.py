'''
Game appearances read from the saved lineups (data/game_lineups), used for games played: a player counts for every
game he is listed in, whether or not he had a plate appearance.

Lineups are only used for enriched seasons (raw gamelogs that carry the Batter Type ... Batting Order columns). Other
seasons keep relying on the gamelog plus the game-played adjustments sheet.
'''
import csv
import functools
import re
import sys
from pathlib import Path

import pandas as pd

from game_played_adjustments import _parse_season, _game_key

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
sys.path.append(str(_SCRIPT_DIR / 'lineup_entry'))
from lineup_rules import norm_code, POS_NAMES  # noqa: E402

_GAMELOG_FILE = re.compile(r'(.+)_raw_gamelog_S(\d+[AB]?)\.csv')
_LINEUP_FILE = re.compile(r'(.+)_S(\d+[AB]?)\.csv')
_COLS = ['ID', 'Season', 'Session', 'Team', 'GameKey', 'RawSeason', 'Codes', 'Slot']


@functools.lru_cache(maxsize=None)
def enriched_seasons(league):
    '''Season values (8.1 / 8.2 for 8A / 8B) whose raw gamelog has the type, position and batting order columns.'''
    seasons = set()
    for path in (_DATA / 'raw_gamelogs').glob(f'{league.lower()}_raw_gamelog_S*.csv'):
        m = _GAMELOG_FILE.fullmatch(path.name)
        if not m or m.group(1) != league.lower():
            continue
        with open(path, encoding='utf-8', errors='replace', newline='') as f:
            header = next(csv.reader(f), [])
        if 'Batter Type' in header:
            seasons.add(_parse_season(m.group(2))[0])
    return frozenset(seasons)


@functools.lru_cache(maxsize=None)
def _all_lineup_rows(league):
    frames = []
    for path in sorted((_DATA / 'game_lineups').glob(f'{league.lower()}_S*.csv')):
        m = _LINEUP_FILE.fullmatch(path.name)
        if not m or m.group(1) != league.lower():
            continue
        season, base, is_b = _parse_season(m.group(2))
        lu = pd.read_csv(path, dtype={'Pos': str}).dropna(subset=['Player ID', 'Game ID'])
        frames.append(pd.DataFrame({
            'ID': lu['Player ID'].astype(int),
            'Season': season,
            'Session': lu['Session'].astype(int),
            'Team': lu['Team'].astype(str).str.strip(),
            'GameKey': [_game_key(base, g, is_b) for g in lu['Game ID']],
            'RawSeason': m.group(2),
            'Codes': lu['Pos'].fillna('').map(norm_code),
            'Slot': lu['Batting Slot'].astype(int),
        }))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=_COLS)


def lineup_rows(league):
    '''Lineup rows of one league's enriched seasons (a player can have several rows in one game).'''
    rows = _all_lineup_rows(league.lower())
    return rows[rows['Season'].isin(enriched_seasons(league))].reset_index(drop=True)


def position_appearances(league):
    '''One row per (player, game, team, position held), with the position in column Pos.'''
    rows = lineup_rows(league)
    rows = rows.assign(Pos=rows['Codes'].map(lambda c: [POS_NAMES[x] for x in c if x in POS_NAMES])).explode('Pos')
    return rows.dropna(subset=['Pos']).drop_duplicates(['ID', 'Season', 'Team', 'GameKey', 'Pos'])


def lineup_spot_appearances(league):
    '''One row per (player, game, team, batting slot), with the slot in column Lineup Spot.'''
    rows = lineup_rows(league)
    rows = rows.assign(**{'Lineup Spot': rows['Slot'].astype(str)})
    return rows.drop_duplicates(['ID', 'Season', 'Team', 'GameKey', 'Lineup Spot'])
