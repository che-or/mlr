'''
Every plate appearance and stolen base attempt of every season, in a compact form for the batter vs pitcher tool (docs/js/views/matchups.js).

Reads data/raw_gamelogs/{league}_raw_gamelog_S{season}[A|B].csv and writes
docs/generated/matchups/{league}_S{season}[A|B].json plus an index.json of what is available.
A season is rebuilt only when one of its inputs changes. Run from the scripts/ directory:

    python generate_matchups.py [--force] [--league mlr] [--season 12]
'''
import argparse
import hashlib
import json
import re
import traceback
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from load_gamelogs import _load_gamelogs
from generate_box_scores import _session_dates

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
_GAMELOG_DIR = _DATA / 'raw_gamelogs'
_OUT_DIR = _SCRIPT_DIR.parent / 'docs' / 'generated' / 'matchups'

# Bump when the output format or the logic changes, to force every season to rebuild.
FORMAT_VERSION = 4

_GAMELOG_FILE = re.compile(r'(.+)_raw_gamelog_S(\d+)([AB]?)\.csv')

# The exact results that are plate appearances (matches PA in get_hitting_stats.py)
_PA_RESULTS = {'1B', 'BUNT 1B', '2B', '3B', 'HR', 'BB', 'IBB', 'AUTO BB', 'FO', 'K', 'AUTO K', 'BUNT K', 'PO',
               'RGO', 'LGO', 'BUNT SAC', 'BUNT GO', 'BUNT DP'}
# Stolen base attempts (matches SB and CS in get_hitting_stats.py). The "batter" on these rows is the runner.
_STEAL_RESULTS = {'STEAL 2B', 'STEAL 3B', 'STEAL HOME', 'MSTEAL 3B', 'MSTEAL HOME',
                  'CS 2B', 'CS 3B', 'CS HOME', 'CMS 3B', 'CMS HOME'}
# LLR only: reached on an error that should have been an out. An at bat, but neither a hit nor that out.
_ERROR_PA_TYPE = 31


def _gamelog_seasons(league=None, season=None):
    '''Output: list of (league, display season, path), sorted.'''
    found = []
    for path in _GAMELOG_DIR.glob('*.csv'):
        m = _GAMELOG_FILE.fullmatch(path.name)
        if not m:
            continue
        lg, base, half = m.groups()
        if league and lg != league.lower():
            continue
        if season and str(season).upper().lstrip('S') not in (base, base + half):
            continue
        found.append((lg, f'S{base}{half}', path))
    return sorted(found, key=lambda t: (t[0], int(re.sub(r'\D', '', t[1])), t[1]))


def _input_hash(league, display_season, gamelog):
    '''Fingerprint of everything a season's file is built from.'''
    h = hashlib.sha256(f'v{FORMAT_VERSION}'.encode())
    # line endings differ between a Windows checkout and the Linux runner
    h.update(gamelog.read_bytes().replace(b'\r\n', b'\n'))
    h.update(json.dumps(sorted(_session_dates(league, display_season).items())).encode())
    return h.hexdigest()[:16]


def _matchup_rows(df):
    '''The rows of a gamelog that are a plate appearance or a stolen base attempt against a pitcher.'''
    wanted = df['Exact Result'].isin(_PA_RESULTS | _STEAL_RESULTS) | (df['PA Type'] == _ERROR_PA_TYPE)
    return df[wanted & df['Hitter ID'].notna() & df['Pitcher ID'].notna()]


def _result_codes(df):
    '''
    The exact result, told apart where the totals or the log need it: 'SF' (a sacrifice fly), 'LO' (a lineout), a
    'DP' / 'TP' suffix, and 'E' for an LLR error.
    '''
    exact, old = df['Exact Result'], df['Old Result']
    code = exact.where(~((exact == 'FO') & (old == 'SAC')), 'SF')
    code = code.where(~((exact == 'LGO') & (old == 'LO')), 'LO')
    double = exact.isin(['RGO', 'LGO']) & old.isin(['DP', 'TP'])
    code = code.where(~double, exact + ' ' + old.astype(str))
    return code.where(df['PA Type'] != _ERROR_PA_TYPE, 'E')


def _number(value):
    return None if pd.isna(value) else int(value)


def _plays(df):
    '''
    [game ID, session, inning, outs, obc, batter ID, pitcher ID, diff, result, RBI, batter's team, pitcher's team] per
    plate appearance or stolen base attempt, in the gamelog's order. Diff is null when there was none (automatic
    results and the trailing runner of a double steal). The pitch and swing numbers are left out on
    purpose: the site must not be usable for scouting.
    '''
    df = _matchup_rows(df)
    columns = [df[c] for c in ['Game ID', 'Session', 'Inning', 'Outs', 'OBC', 'Hitter ID', 'Pitcher ID',
                               'Diff']]
    columns += [_result_codes(df), df['RBI'], df['Batter Team'], df['Pitcher Team']]
    plays = []
    for game, session, inning, outs, obc, batter, pitcher, diff, result, rbi, bat_team, pit_team in zip(*columns):
        plays.append([int(game), _number(session), inning, _number(outs), _number(obc), int(batter), int(pitcher),
                      _number(pd.to_numeric(diff, errors='coerce')), result, _number(rbi) or 0, bat_team, pit_team])
    return plays


def generate_matchups(force=False, league=None, season=None):
    '''Build every season whose inputs changed (or all of them with force=True).'''
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    index_path = _OUT_DIR / 'index.json'
    try:
        index = {(e['league'], e['season']): e for e in json.loads(index_path.read_text())['seasons']}
    except FileNotFoundError:
        index = {}

    cache_key, season_df = None, None
    built = 0
    failed = []
    for lg, display_season, path in _gamelog_seasons(league, season):
        digest = _input_hash(lg, display_season, path)
        out = _OUT_DIR / f'{lg}_{display_season}.json'
        if not force and out.exists() and index.get((lg, display_season), {}).get('hash') == digest:
            continue

        print(f'Building matchups for {lg} {display_season}...')
        base = int(re.sub(r'\D', '', display_season))
        # a season that won't build keeps its last file, and the others are still built
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')  # pandas noise from the shared loader
                if cache_key != (lg, base):  # 8A and 8B share one load
                    cache_key, season_df = (lg, base), _load_gamelogs(base, lg, all_seasons=False)
                df = season_df[season_df['Display Season'] == display_season] if len(season_df) else season_df
                plays = _plays(df) if len(df) else []
        except Exception:
            traceback.print_exc()
            failed.append(f'{lg} {display_season}')
            continue

        dates = _session_dates(lg, display_season)
        out.write_text(json.dumps({'dates': dates, 'plays': plays}, separators=(',', ':')) + '\n', newline='\n')
        index[(lg, display_season)] = {'league': lg, 'season': display_season, 'plays': len(plays), 'hash': digest}
        built += 1

    # forget seasons whose gamelog no longer exists
    present = {(lg, s) for lg, s, _ in _gamelog_seasons()}
    entries = [index[k] for k in sorted(index, key=lambda k: (k[0], int(re.sub(r'\D', '', k[1])), k[1]))
               if k in present]
    index_path.write_text(json.dumps({'seasons': entries}, indent=2) + '\n', newline='\n')
    print(f'Matchups: rebuilt {built} season(s); {sum(e["plays"] for e in entries)} play(s) available.')
    if failed:
        raise RuntimeError(f'Matchups failed for: {", ".join(failed)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate plate appearance files for the batter vs pitcher tool.')
    parser.add_argument('--force', action='store_true', help='rebuild even if nothing changed')
    parser.add_argument('--league', help='only this league, e.g. mlr')
    parser.add_argument('--season', help="only this season, e.g. 12 or 8B")
    args = parser.parse_args()
    generate_matchups(args.force, args.league, args.season)
