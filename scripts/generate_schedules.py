'''
Season schedules with final scores, for the team stats pages.

Reads the raw gamelogs and writes docs/generated/schedules/{league}_{display season}.json, one file per season
(playoffs are their own league, e.g. mlr_playoff_S12.json). A season that is not active is built once and then
left alone, so run with --force after correcting an old gamelog. Run from the scripts/ directory:

    python generate_schedules.py [--force] [--league mlr] [--season 12]

Only finished games are listed: those of past sessions, and those of the ongoing session once they have a saved lineup.
Each file is {'games': [{'id', 's', 'a', 'h', 'ar', 'hr'}]}: game ID, session (or round label in the playoffs),
away and home team, and their runs. Games the pitcher decision sheet awards a win in (home run derbies, forfeits,
games decided under other rules) also carry 'w', the winning side ('a' or 'h').
'''
import argparse
import json
import re
import traceback
import warnings
from pathlib import Path

import pandas as pd

from load_gamelogs import _load_gamelogs
from get_single_game_stats import make_round_label_fn
from finished_games import finished_game_ids

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
_OUT_DIR = _SCRIPT_DIR.parent / 'docs' / 'generated' / 'schedules'


def _decided_elsewhere(league):
    '''
    {game ID: winning team} for games the decision sheet awards a win in: home run derbies, forfeits, and games
    like MLR S1.1 that were decided under different rules than the log shows. The pitching stats (and so the
    standings) count these wins, so the schedule has to as well.
    '''
    try:
        sheet = pd.read_csv(_DATA / 'pitcher_decision_adjustments.csv')
    except FileNotFoundError:
        return {}
    sheet = sheet[sheet['League'].astype(str).str.lower() == league]
    winners = {}
    for row in sheet.to_dict('records'):
        if pd.notna(row['Win+Team']):
            winners[int(row['Game ID'])] = str(row['Win+Team'])
    return winners


def _games(df, league, display_season):
    '''List of schedule entries for one season of gamelog rows, in the order played.'''
    round_label = make_round_label_fn(df) if league.endswith('_playoff') else None
    elsewhere = _decided_elsewhere(league)
    finished = finished_game_ids(df, league)
    games = []
    for game_id, game in df.groupby('Game ID'):
        if int(game_id) not in finished:
            continue  # still being played: no lineup yet
        top = game[game['Inning'].str.startswith('T')]
        bottom = game[game['Inning'].str.startswith('B')]
        if top.empty:
            continue
        away = top['Batter Team'].iloc[0]
        home = bottom['Batter Team'].iloc[0] if len(bottom) else top['Pitcher Team'].iloc[0]
        session = int(game['Session'].iloc[0])
        entry = {'id': int(game_id), 's': round_label(display_season, session) if round_label else session,
                 'a': away, 'h': home,
                 'ar': int(top['Run'].sum()), 'hr': int(bottom['Run'].sum())}
        won = elsewhere.get(int(game_id))
        if won in (away, home):
            entry['w'] = 'a' if won == away else 'h'
        games.append((session, int(game_id), entry))
    return [entry for _, _, entry in sorted(games, key=lambda t: t[:2])]


def generate_schedules(force=False, league=None, season=None):
    '''Build every missing season of schedules, and the active season of each league (or all of them with force=True).'''
    links = pd.read_csv(_DATA / 'gamelog_links.csv', encoding='utf-8-sig')
    links['league'] = links['League'].astype(str).str.lower()
    links['base'] = [int(re.sub(r'\D', '', str(s))) for s in links['Season']]
    _OUT_DIR.mkdir(parents=True, exist_ok=True)

    built = 0
    failed = []
    for lg, rows in links.groupby('league', sort=False):
        if league and lg != league.lower():
            continue
        for base in sorted(rows['base'].unique()):
            if season and base != int(re.sub(r'\D', '', str(season))):
                continue
            active = bool(rows[rows['base'] == base]['Active'].any())
            expected = [f'S{s}' for s in rows[rows['base'] == base]['Season'].astype(str)]
            if not force and not active and all((_OUT_DIR / f'{lg}_{d}.json').exists() for d in expected):
                continue
            # a season that won't build keeps its last file, and the others are still built
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    df = _load_gamelogs(base, lg, all_seasons=False)
                    if df.empty:
                        continue
                    for display in sorted(df['Display Season'].unique()):
                        games = _games(df[df['Display Season'] == display], lg, display)
                        (_OUT_DIR / f'{lg}_{display}.json').write_text(
                            json.dumps({'games': games}, separators=(',', ':')) + '\n', newline='\n')
                        built += 1
            except Exception:
                traceback.print_exc()
                failed.append(f'{lg} S{base}')
    print(f'Schedules: wrote {built} season file(s).')
    if failed:
        raise RuntimeError(f'Schedules failed for: {", ".join(failed)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate season schedules with final scores.')
    parser.add_argument('--force', action='store_true', help='rebuild every season')
    parser.add_argument('--league', help='only this league, e.g. mlr')
    parser.add_argument('--season', help='only this season, e.g. 12')
    args = parser.parse_args()
    generate_schedules(args.force, args.league, args.season)
