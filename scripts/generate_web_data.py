import functools
import json
import sys
import traceback
import numpy as np
import pandas as pd
import ast
from pathlib import Path
from download_gamelogs import _download_gamelogs
from load_gamelogs import _load_gamelogs, _load_player_types
from add_re_column import _add_re_column
from add_war_columns import _add_war_columns
from get_hitting_stats import get_hitting_stats, get_aggregated_hitting_stats
from get_pitching_stats import get_pitching_stats, get_aggregated_pitching_stats
from create_subrows import create_hitting_subrows, create_pitching_subrows
from game_played_adjustments import apply_hitting_game_adjustments
from runs_scored_adjustments import apply_hitting_run_adjustments
from get_player_names import get_player_names
from update_glossary_re_matrix import update_glossary_re_matrix
from generate_playoff_brackets import generate_brackets
from get_single_game_stats import (
    get_hitting_game_stats, get_pitching_game_stats,
    get_hitting_team_game_stats, get_pitching_team_game_stats,
    get_hitting_combined_game_stats, get_pitching_combined_game_stats,
    get_single_game_records, get_team_game_records, get_combined_game_records,
)
from get_single_game_achievements import get_no_hitters, get_cycles, get_triangles, get_multi_hr_games
from get_streak_records import get_streak_records, _load_streak_cache
from generate_box_scores import generate_box_scores
from generate_matchups import generate_matchups
from generate_transactions import generate_transactions
from generate_schedules import generate_schedules
from generate_mlr_debuts import generate_mlr_debuts
import split_stats

# "Standard" stat columns for the vs-team breakdown, mirroring STAT_DEFINITIONS.batting['Standard Batting']
# and pitching['Standard Pitching'] in docs/js/constants.js (minus Display Season/Team/Type columns,
# which don't apply to a row aggregated across all seasons), to keep the vs-team JSON files small.
STANDARD_HITTING_VS_TEAM_COLS = ['ID', 'Franchise', 'WAR', 'G', 'PA', 'AB', 'R', 'H', '2B', '3B',
    'HR', 'RBI', 'SB', 'CS', 'BB', 'IBB', 'SO', 'Auto K', 'BA', 'OBP', 'SLG', 'OPS', 'OPS+']
STANDARD_PITCHING_VS_TEAM_COLS = ['ID', 'Franchise', 'WAR', 'W', 'L', 'W-L%', 'ERA', 'G', 'GS',
    'GF', 'CG', 'SHO', 'SV', 'OPP', 'HLD', 'IP', 'H', 'ER', 'HR', 'BB', 'IBB', 'Auto BB', 'SO', 'BF', 'ERA-']

PITCHING_SPLIT_COLS = ['ID', 'WAR', 'BF', 'H', 'HR', 'SB', 'CS', 'BB', 'IBB', 'Auto BB', 'SO', 'DP',
    'BA', 'OBP', 'SLG', 'OPS',
    'GB%', 'FB%', 'RE24']

INNING_PITCHING_COLS = ['ID', 'WAR', 'ERA', 'G', 'IP', 'BF', 'H', 'ER', 'HR', 'SB', 'CS', 'BB', 'IBB', 'Auto BB',
    'SO', 'DP', 'BA', 'OBP', 'SLG', 'OPS', 'ERA-']

def _drop_unused_columns(df):
    '''
    Function for dropping the df columns that aren't used by MLR Reference
    '''
    cols = ['nAB', 'nBB', 'nFO', 'nH', 'nOBP', 'nPA', 'nSF', 'nSH', 'nSLG', 'nTB',
            'lgnAB', 'lgnBB', 'lgnH', 'lgnOBP', 'lgnPA', 'lgnSLG', 'lgnTB',
            'nER', 'nERA', 'nIP', 'lgnERA', 'lgnIP',
            'FIP Constant', 'SF value', 'Total Diff', 'Total Plays', 'G_list',
            'H_RISP', 'AB_RISP']
    df = df.drop(columns = cols, errors = 'ignore') # ignoring errors effectively creates 'drop column if exists'

    return df


# Rate stats whose denominator can be legitimately 0 while the numerator isn't (e.g. a
# reliever charged with inherited runs in 0.0 IP, or a strikeout with zero walks). Their
# value is math.inf, distinct from the 0/0 NaN case (no meaningful value at all). Both
# collapse to JSON null via to_json(), so replace inf with a string sentinel here that
# survives the round-trip - the frontend's formatStat() already passes non-numeric values
# through unchanged, so it renders as "Inf." with no JS changes needed.
INF_PRONE_STATS = ['ERA', 'ERA-', 'WHIP', 'FIP', 'H6', 'HR6', 'BB6', 'SO6', 'SO/BB', 'GB/FB']

def _replace_inf_with_sentinel(df):
    '''
    Function for replacing +/-inf in rate stat columns with a JSON-safe "Inf." string,
    so it can be distinguished from a true undefined (0/0 = NaN) value on the frontend.
    '''
    cols = [c for c in INF_PRONE_STATS if c in df.columns]
    if cols:
        df[cols] = df[cols].replace([np.inf, -np.inf], 'Inf.')

    return df


def _finalize_stats_df(df):
    '''
    Function for preparing a hitting/pitching stats dataframe for to_json(): drops columns
    unused by MLR Reference and replaces inf with a JSON-safe sentinel (see
    _replace_inf_with_sentinel).
    '''
    df = _drop_unused_columns(df)
    df = _replace_inf_with_sentinel(df)

    return df


def _full_loader(league, season, all_seasons, gamelog_df, players_df):
    '''
    A function returning the gamelog and player types of every season, loading them on first use when this run only
    loaded the current season.
    '''
    @functools.lru_cache(maxsize = None)
    def load():
        if all_seasons:
            return gamelog_df, players_df
        print(f'Loading all {league} gamelogs...')
        df = _load_gamelogs(season, league, all_seasons = True)
        df = _add_war_columns(_add_re_column(df, league))
        return df, _load_player_types(season, league, all_seasons = True)

    return load


def _split_table(league, name, season, active, gamelog_df, players_df, load_all, build):
    '''
    A finer-grained stat table, cached like the season tables: an active league with a cache only rebuilds its
    current season. build(gamelog, players) may return None (nothing to split in those games).
    '''
    path = Path(f'../data/cache/{league}_{name}_cache.csv')
    cache = None
    if active and path.exists():
        cache = pd.read_csv(path)
        cache['G_list'] = cache['G_list'].apply(ast.literal_eval)
        for col in ['Batting Type', 'Pitching Type', 'Pos', 'Lineup Spot', 'Out Count', 'Base State', 'Inning Split', 'Home/Away', 'Matchup']:
            if col in cache.columns: # text columns, blank for unknown
                cache[col] = cache[col].map(lambda v: '' if pd.isna(v) else str(v).removesuffix('.0'))
        cache = cache[cache['Season'] != season]
        df = gamelog_df[gamelog_df['Season'].astype(int) == season]
        players = players_df[players_df['Season'].astype(int) == season]
    else:
        df, players = load_all()

    table = build(df, players)
    frames = [t for t in (cache, table) if t is not None and len(t)]
    table = pd.concat(frames, ignore_index = True) if len(frames) > 1 else frames[0]
    if active:
        table.to_csv(path, index = False)

    return table


# Renamed teams, totaled under the newer abbreviation (season rows keep the name of the time). MLR and its playoffs
# have their own franchise history, applied when gamelogs load.
_FRANCHISE_RENAMES = {'gib': {'VAN': 'VIP'}}


def _merge_franchises(stats, league):
    '''For totals by franchise: the player's own team, or the opponent in vs-team tables.'''
    if league not in _FRANCHISE_RENAMES:
        return stats
    return stats.assign(Franchise = stats['Franchise'].replace(_FRANCHISE_RENAMES[league]))


def _write_json(df, path):
    _finalize_stats_df(df).to_json(path, orient = 'records', indent = 2)


def _write_situation_splits(league, split_args, paths):
    '''
    Career batting by outs and by base state, then the same for the batting line against pitchers. No games or runs:
    neither belongs to one situation.
    '''
    hitting_cols = [c for c in STANDARD_HITTING_VS_TEAM_COLS if c not in ('Franchise', 'G', 'R')]
    tables = [('hitting', split_stats.build_situation_hitting, hitting_cols),
              ('pitcher_against', split_stats.build_situation_opponent_batting, PITCHING_SPLIT_COLS)]
    splits = [('outs', 'Out Count'), ('base_state', 'Base State')]
    for (kind, build, cols), (name, split), path in zip(
            [t for t in tables for _ in splits], splits * len(tables), paths):
        table = _split_table(league, f'{kind}_{name}', *split_args, functools.partial(build, split = split))
        totals = split_stats.aggregate_split(table, ['ID', split], split)
        if kind == 'pitcher_against':
            totals = totals.rename(columns = {'PA': 'BF', 'GIDP': 'DP'})
        _write_json(totals[cols + [split]], path)


def _write_inning_splits(league, split_args, paths):
    '''Career batting and pitching by inning.'''
    hitting_cols = [c for c in STANDARD_HITTING_VS_TEAM_COLS if c not in ('Franchise', 'G', 'R')]
    hitting = _split_table(league, 'hitting_inning', *split_args,
                           functools.partial(split_stats.build_inning_hitting, league = league))
    totals = split_stats.aggregate_split(hitting, ['ID', 'Inning Split'], 'Inning Split')
    _write_json(totals[hitting_cols + ['Inning Split']], paths[0])

    pitching = _split_table(league, 'pitching_inning', *split_args,
                            functools.partial(split_stats.build_inning_pitching, league = league))
    totals = split_stats.aggregate_split_pitching(split_stats.add_split_era_minus(pitching), 'Inning Split')
    _write_json(totals[INNING_PITCHING_COLS + ['Inning Split']], paths[1])


def _write_hand_splits(league, split_args, paths):
    '''Career batting by the batter's and pitcher's hands, then the same for the batting line against pitchers.'''
    hitting_cols = [c for c in STANDARD_HITTING_VS_TEAM_COLS if c not in ('Franchise', 'G', 'R')]
    tables = [('hitting', split_stats.build_hand_hitting, hitting_cols, 'Pitcher Hand'),
              ('pitcher_against', split_stats.build_hand_opponent_batting, PITCHING_SPLIT_COLS, 'Batter Hand')]
    for (kind, build, cols, opposing), path in zip(tables, paths):
        table = _split_table(league, f'{kind}_hand', *split_args, build)
        totals = split_stats.aggregate_split(table, ['ID', 'Matchup'], 'Matchup')
        # a Manfred runner who never batted against that hand would otherwise make an empty row
        totals = totals[totals[['PA', 'SB', 'CS']].sum(axis = 1) > 0]
        if kind == 'pitcher_against':
            totals = totals.rename(columns = {'PA': 'BF', 'GIDP': 'DP'})
        totals = totals.assign(**{'Hand': totals['Matchup'].str[0], opposing: totals['Matchup'].str[1]})
        _write_json(totals[cols + ['Hand', opposing]], path)


def _write_bonus_type_split(typed_pitching, path):
    cols = [c for c in STANDARD_PITCHING_VS_TEAM_COLS if c != 'Franchise']
    _write_json(split_stats.bonus_type_totals(typed_pitching)[cols + ['Pitching Type']], path)


# leagues with splits on the player page, and those that also have vs Team
SPLIT_LEAGUES = ['mlr', 'mlr_playoff', 'milr', 'milr_playoff', 'fcb', 'gib', 'eco', 'llr', 'npr', 'wbc']
VS_TEAM_LEAGUES = ['mlr', 'mlr_playoff', 'gib']
TEAM_TOTAL_LEAGUES = ['mlr', 'mlr_playoff', 'gib'] # career totals per team under the player page's season rows


def _split_paths(league):
    names = ['career_hitting_by_position', 'career_hitting_by_order',
             'career_hitting_by_outs', 'career_hitting_by_base_state',
             'career_pitching_by_outs', 'career_pitching_by_base_state',
             'career_hitting_by_inning', 'career_pitching_by_inning',
             'career_hitting_by_home_away', 'career_pitching_by_home_away',
             'career_pitching_by_type_bonus',
             'career_hitting_by_hand', 'career_pitching_by_hand']
    if league in ['mlr', 'mlr_playoff']:
        names += ['hitting_stats_by_position', 'career_hitting_by_team_position'] # leaderboards
    else:
        names += ['hitting_stats_by_type', 'pitching_stats_by_type'] # MLR writes these with its other breakdowns
    return {name: Path(f'../docs/generated/{league}_{name}.json') for name in names}


def _write_splits(league, split_args, load_all, typed_hitting, typed_pitching):
    paths = _split_paths(league)

    print('Calculating hitting stats by position and lineup spot...')
    by_position, by_spot = [
        split_stats.adjust_split_hitting(
            _split_table(league, name, *split_args,
                         functools.partial(split_stats.build_split_hitting, split = split)),
            league, split)
        for name, split in (('hitting_position', 'Pos'), ('hitting_spot', 'Lineup Spot'))]
    _write_json(split_stats.aggregate_split(by_position, ['ID', 'Pos'], 'Pos'), paths['career_hitting_by_position'])
    spot_cols = [c for c in STANDARD_HITTING_VS_TEAM_COLS if c != 'Franchise'] + ['Lineup Spot']
    _write_json(split_stats.aggregate_split(by_spot, ['ID', 'Lineup Spot'], 'Lineup Spot')[spot_cols],
                paths['career_hitting_by_order'])
    if league in ['mlr', 'mlr_playoff']:
        _write_json(split_stats.split_season_rows(by_position, 'Pos'), paths['hitting_stats_by_position'])
        _write_json(split_stats.aggregate_split(by_position, ['ID', 'Franchise', 'Pos'], 'Pos'),
                    paths['career_hitting_by_team_position'])
    else:
        for kind, table, col, aggregate in (('hitting', typed_hitting, 'Batting Type', get_aggregated_hitting_stats),
                                            ('pitching', typed_pitching, 'Pitching Type', get_aggregated_pitching_stats)):
            by_type = aggregate(split_stats.typed_only(table, col), 'type')
            _finalize_stats_df(by_type).to_json(paths[f'{kind}_stats_by_type'], orient = 'records', indent = 2)

    print('Calculating hitting stats by outs and base state...')
    _write_situation_splits(league, split_args, [paths[f'career_{side}_by_{kind}']
                                                 for side in ('hitting', 'pitching') for kind in ('outs', 'base_state')])

    print('Calculating stats by inning...')
    _write_inning_splits(league, split_args, [paths['career_hitting_by_inning'], paths['career_pitching_by_inning']])

    print('Calculating home and away stats...')
    _write_home_away_splits(league, split_args, load_all,
                            [paths['career_hitting_by_home_away'], paths['career_pitching_by_home_away']])
    _write_bonus_type_split(typed_pitching, paths['career_pitching_by_type_bonus'])

    print('Calculating stats by handedness...')
    _write_hand_splits(league, split_args, [paths['career_hitting_by_hand'], paths['career_pitching_by_hand']])


def _write_home_away_splits(league, split_args, load_all, paths):
    '''Career batting and pitching at home and away.'''
    hitting_cols = [c for c in STANDARD_HITTING_VS_TEAM_COLS if c != 'Franchise'] # a game has one side, so G and R split
    hitting = _split_table(league, 'hitting_home_away', *split_args, split_stats.build_home_away_hitting)
    hitting = split_stats.adjust_home_away_hitting(hitting, league, load_all()[0])
    totals = split_stats.aggregate_split(hitting, ['ID', 'Home/Away'], 'Home/Away')
    _write_json(totals[hitting_cols + ['Home/Away']], paths[0])

    pitching = _split_table(league, 'pitching_home_away', *split_args,
                            functools.partial(split_stats.build_home_away_pitching, league = league))
    pitching = split_stats.adjust_home_away_pitching(pitching, league, load_all()[0])
    totals = split_stats.aggregate_split_pitching(split_stats.add_split_era_minus(pitching), 'Home/Away')
    _write_json(totals[[c for c in STANDARD_PITCHING_VS_TEAM_COLS if c != 'Franchise'] + ['Home/Away']], paths[1])


def main():
    _download_gamelogs()

    print('Retrieving basic player info...')
    player_names = get_player_names()
    pn = Path('../docs/generated/all_players.json')
    player_names.to_json(pn, orient = 'records', indent = 2)
    
    all_fbb_seasons = pd.read_csv(r'../data/gamelog_links.csv')
    active_leagues = [l.lower() for l in all_fbb_seasons[all_fbb_seasons['Active']]['League'].unique()]
    failed_leagues = []

    for league in all_fbb_seasons['League'].unique():
        print(f'----- Processing {league} -----')
        league = league.lower()
        hitting_stats_cache_ex = False
        pitching_stats_cache_ex = False
    
        last_row = all_fbb_seasons[all_fbb_seasons['League'].str.lower() == league].iloc[-1]
        try:
            season = int(last_row['Season'])
        except:
            season = int(last_row['Season'][:-1])
        season_active = bool(last_row['Active'])
    
        p_hs = Path(f'../docs/generated/{league}_hitting_stats.json')
        p_ps = Path(f'../docs/generated/{league}_pitching_stats.json')
        p_ths = Path(f'../docs/generated/{league}_team_hitting_stats.json')
        p_tps = Path(f'../docs/generated/{league}_team_pitching_stats.json')
        p_chs = Path(f'../docs/generated/{league}_career_hitting_stats.json')
        p_cps = Path(f'../docs/generated/{league}_career_pitching_stats.json')
        p_hst = Path(f'../docs/generated/{league}_hitting_stats_by_team.json')
        p_pst = Path(f'../docs/generated/{league}_pitching_stats_by_team.json')
        p_hsty = Path(f'../docs/generated/{league}_hitting_stats_by_type.json')
        p_psty = Path(f'../docs/generated/{league}_pitching_stats_by_type.json')
        p_hstty = Path(f'../docs/generated/{league}_hitting_stats_by_team_type.json')
        p_pstty = Path(f'../docs/generated/{league}_pitching_stats_by_team_type.json')
        p_fhs = Path(f'../docs/generated/{league}_franchise_hitting_stats.json')
        p_fps = Path(f'../docs/generated/{league}_franchise_pitching_stats.json')
        p_hvt = Path(f'../docs/generated/{league}_hitting_stats_vs_team.json')
        p_pvt = Path(f'../docs/generated/{league}_pitching_stats_vs_team.json')
        p_sgr = Path(f'../docs/generated/{league}_single_game_records.json')
        p_ach = Path(f'../docs/generated/{league}_achievements.json')
        p_split = [Path(f'../docs/generated/{league}_{kind}_type_splits.json') for kind in ('hitting', 'pitching')]
        if league in SPLIT_LEAGUES:
            p_split += _split_paths(league).values()
        if league in VS_TEAM_LEAGUES:
            p_split += [p_hvt, p_pvt]
        if league in TEAM_TOTAL_LEAGUES:
            p_split += [p_hst, p_pst]

        p_hscache = Path(f'../data/cache/{league}_hitting_stats_cache.csv')
        p_pscache = Path(f'../data/cache/{league}_pitching_stats_cache.csv')
    
        # check for cached stats for active leagues
        if league in active_leagues:
            if p_hscache.exists():
                print('Loading cached hitting stats...')
                hitting_stats_cache = pd.read_csv(p_hscache)
                hitting_stats_cache['G_list'] = hitting_stats_cache['G_list'].apply(ast.literal_eval)
                hitting_stats_cache = hitting_stats_cache[hitting_stats_cache['Season'] != season]
                hitting_stats_cache_ex = True
            else:
                hitting_stats_cache_ex = False
                
            if p_pscache.exists():
                print('Loading cached pitching stats...')
                pitching_stats_cache = pd.read_csv(p_pscache)
                pitching_stats_cache['G_list'] = pitching_stats_cache['G_list'].apply(ast.literal_eval)
                pitching_stats_cache = pitching_stats_cache[pitching_stats_cache['Season'] != season]
                pitching_stats_cache_ex = True
            else:
                pitching_stats_cache_ex = False
    
        # check for generated files for inactive leagues
        elif p_hs.exists() and p_ps.exists() and p_ths.exists() and p_tps.exists() and all(x.exists() for x in p_split):
            if league in ['eco', 'npr', 'llr', 'wbc']:
                if p_sgr.exists() and p_ach.exists():
                    print('All files already generated.')
                    continue
            elif p_chs.exists() and p_cps.exists():
                if league in ['milr', 'milr_playoff', 'fcb', 'gib']:
                    if p_sgr.exists() and p_ach.exists():
                        print('All files already generated.')
                        continue
                elif p_hst.exists() and p_pst.exists() and p_hsty.exists() and p_psty.exists() and p_hstty.exists() and p_pstty.exists() and p_hvt.exists() and p_pvt.exists():
                    if p_sgr.exists() and p_ach.exists():
                        print('All files already generated.')
                        continue
    
        all_seasons = True # default option. Calculate stats for all seasons

        if hitting_stats_cache_ex and pitching_stats_cache_ex:
            all_seasons = False # if cached files already exist, use them

        # a league whose data won't load keeps its last generated files, and the others still update
        try:
            if all_seasons:
                print('Loading gamelogs...')
            else:
                print(f'Loading gamelogs for S{season}...')
            gamelog_df = _load_gamelogs(season, league, all_seasons)

            if gamelog_df.empty:
                if league in active_leagues and p_hs.exists() and p_ps.exists():
                    # Active season with no games logged yet (offseason gap) and a prior run
                    # already produced this league's output. Nothing new to compute - leave
                    # the existing files in place rather than doing a pointless full recompute
                    # every night until the season starts.
                    print(f'{league} S{season} has no games logged yet; keeping existing generated files.')
                elif league in active_leagues:
                    # The download/parse steps now raise loudly on real failures (bad downloads,
                    # corrupt CSVs), so a genuinely empty result here should only happen when a
                    # newly-active season hasn't had any games logged yet. Flag it anyway in case
                    # that assumption is wrong, rather than silently treating it as normal.
                    print(f'WARNING: active league {league} S{season} loaded zero gamelog rows. '
                          f'Expected: brand-new season with no games logged yet. '
                          f'Unexpected: a download/data issue masking real games - flagging for review.')
                    failed_leagues.append(f'{league} S{season} (zero gamelog rows)')
                else:
                    print(f'No gamelog data for {league} S{season} yet, skipping.')
                continue

            gamelog_df = _add_re_column(gamelog_df, league)
            gamelog_df = _add_war_columns(gamelog_df)
    
            if all_seasons:
                print('Loading players...')
            else:
                print(f'Loading players for S{season}...')
            players_df = _load_player_types(season, league, all_seasons)
        except Exception:
            traceback.print_exc()
            failed_leagues.append(f'{league} S{season} (failed to load)')
            continue

        print('Calculating hitting stats...')
        hitting_stats = get_hitting_stats(gamelog_df, players_df)
    
        if hitting_stats_cache_ex:
            print('Concatenating cached hitting stats...')
            hitting_stats = pd.concat([hitting_stats_cache, hitting_stats], ignore_index = True)
        if league in active_leagues:
            print('Caching hitting stats...')
            hitting_stats.to_csv(p_hscache, index = False)

        # Applied after the cache write so the frequently-updated adjustments sheet is
        # re-layered fresh every run rather than baked into the cache.
        hitting_stats = apply_hitting_game_adjustments(hitting_stats, league)
        hitting_stats = apply_hitting_run_adjustments(hitting_stats, league)

        print('Calculating pitching stats...')
        pitching_stats = get_pitching_stats(gamelog_df, players_df, league)
    
        if pitching_stats_cache_ex:
            print('Concatenating cached pitching stats...')
            pitching_stats = pd.concat([pitching_stats_cache, pitching_stats], ignore_index = True)
        if league in active_leagues:
            print('Caching pitching stats...')
            pitching_stats.to_csv(p_pscache, index = False)
    
        print('Calculating stats by type...')
        load_all = _full_loader(league, season, all_seasons, gamelog_df, players_df)
        active = league in active_leagues
        split_args = (season, active, gamelog_df, players_df, load_all)
        typed_hitting = _split_table(league, 'hitting_typed', *split_args, split_stats.build_typed_hitting)
        typed_hitting = split_stats.adjust_typed_hitting(typed_hitting, league, _load_player_types(season, league))
        typed_pitching = _split_table(league, 'pitching_typed', *split_args,
                                      lambda df, players: split_stats.build_typed_pitching(df, players, league))

        # season rows show the type(s) played under that season; aggregations below read these labels
        hitting_stats = split_stats.label_types(hitting_stats, typed_hitting, 'Batting Type')
        pitching_stats = split_stats.label_types(pitching_stats, typed_pitching, 'Pitching Type')

        _write_json(split_stats.type_splits(typed_hitting.copy(), 'Batting Type', False), p_split[0])
        pitching_splits = split_stats.type_splits(typed_pitching.copy(), 'Pitching Type', True)
        main_rows = split_stats.main_type_splits(typed_pitching)
        if main_rows is not None:
            main_rows = create_pitching_subrows(main_rows, keys = ['Pitching Type']).assign(main_only = True)
            pitching_splits = pd.concat([pitching_splits, main_rows], ignore_index = True)
        _write_json(pitching_splits, p_split[1])

        if league in SPLIT_LEAGUES:
            _write_splits(league, split_args, load_all, typed_hitting, typed_pitching)

        print('Calculating team hitting stats...')
        team_hitting_stats = get_aggregated_hitting_stats(hitting_stats, 'full-team')
        team_hitting_stats = _finalize_stats_df(split_stats.null_multi_types(team_hitting_stats))
        team_hitting_stats.to_json(p_ths, orient = 'records', indent = 2)
    
        print('Calculating team pitching stats...')
        team_pitching_stats = get_aggregated_pitching_stats(pitching_stats, 'full-team')
        team_pitching_stats = _finalize_stats_df(split_stats.null_multi_types(team_pitching_stats))
        team_pitching_stats.to_json(p_tps, orient = 'records', indent = 2)
    
        if league in ['mlr', 'mlr_playoff', 'milr', 'milr_playoff', 'fcb', 'gib']:
            print('Calculating career hitting stats...')
            career_hitting_stats = get_aggregated_hitting_stats(hitting_stats, 'career')
            career_hitting_stats = _finalize_stats_df(split_stats.label_totals(career_hitting_stats, typed_hitting, 'Batting Type', ['ID']))
            career_hitting_stats.to_json(p_chs, orient = 'records', indent = 2)
    
            print('Calculating career pitching stats...')
            career_pitching_stats = get_aggregated_pitching_stats(pitching_stats, 'career')
            career_pitching_stats = _finalize_stats_df(split_stats.label_totals(career_pitching_stats, typed_pitching, 'Pitching Type', ['ID']))
            career_pitching_stats.to_json(p_cps, orient = 'records', indent = 2)
    
            if league in TEAM_TOTAL_LEAGUES:
                print('Calculating hitting stats by team...')
                hitting_stats_by_team = get_aggregated_hitting_stats(_merge_franchises(hitting_stats, league), 'team')
                hitting_stats_by_team = _finalize_stats_df(split_stats.label_totals(hitting_stats_by_team, _merge_franchises(typed_hitting, league), 'Batting Type', ['ID', 'Franchise']))
                hitting_stats_by_team.to_json(p_hst, orient = 'records', indent = 2)
    
                print('Calculating pitching stats by team...')
                pitching_stats_by_team = get_aggregated_pitching_stats(_merge_franchises(pitching_stats, league), 'team')
                pitching_stats_by_team = _finalize_stats_df(split_stats.label_totals(pitching_stats_by_team, _merge_franchises(typed_pitching, league), 'Pitching Type', ['ID', 'Franchise']))
                pitching_stats_by_team.to_json(p_pst, orient = 'records', indent = 2)

            if league in ['mlr', 'mlr_playoff']:
                print('Calculating hitting stats by type...')
                hitting_stats_by_type = get_aggregated_hitting_stats(split_stats.typed_only(typed_hitting, 'Batting Type'), 'type')
                hitting_stats_by_type = _finalize_stats_df(hitting_stats_by_type)
                hitting_stats_by_type.to_json(p_hsty, orient = 'records', indent = 2)
    
                print('Calculating pitching stats by type...')
                pitching_stats_by_type = get_aggregated_pitching_stats(split_stats.typed_only(typed_pitching, 'Pitching Type'), 'type')
                pitching_stats_by_type = _finalize_stats_df(pitching_stats_by_type)
                pitching_stats_by_type.to_json(p_psty, orient = 'records', indent = 2)
    
                print('Calculating hitting stats by team/type...')
                hitting_stats_by_team_type = get_aggregated_hitting_stats(split_stats.typed_only(typed_hitting, 'Batting Type'), 'team-type')
                hitting_stats_by_team_type = _finalize_stats_df(hitting_stats_by_team_type)
                hitting_stats_by_team_type.to_json(p_hstty, orient = 'records', indent = 2)
    
                print('Calculating pitching stats by team/type...')
                pitching_stats_by_team_type = get_aggregated_pitching_stats(split_stats.typed_only(typed_pitching, 'Pitching Type'), 'team-type')
                pitching_stats_by_team_type = _finalize_stats_df(pitching_stats_by_team_type)
                pitching_stats_by_team_type.to_json(p_pstty, orient = 'records', indent = 2)

                print('Calculating franchise history hitting stats...')
                franchise_hitting_stats = get_aggregated_hitting_stats(hitting_stats, 'full-franchise')
                franchise_hitting_stats = _finalize_stats_df(split_stats.null_multi_types(franchise_hitting_stats))
                franchise_hitting_stats.to_json(p_fhs, orient = 'records', indent = 2)

                print('Calculating franchise history pitching stats...')
                franchise_pitching_stats = get_aggregated_pitching_stats(pitching_stats, 'full-franchise')
                franchise_pitching_stats = _finalize_stats_df(split_stats.null_multi_types(franchise_pitching_stats))
                franchise_pitching_stats.to_json(p_fps, orient = 'records', indent = 2)

        if league in VS_TEAM_LEAGUES:
            print('Calculating vs-team stats...')

            p_hvtcache = Path(f'../data/cache/{league}_hitting_stats_vs_team_cache.csv')
            p_pvtcache = Path(f'../data/cache/{league}_pitching_stats_vs_team_cache.csv')

            hitting_vs_team_cache_ex = False
            pitching_vs_team_cache_ex = False

            # check for cached vs-team stats for active leagues
            if league in active_leagues:
                if p_hvtcache.exists():
                    print('Loading cached vs-team hitting stats...')
                    hitting_vs_team_cache = pd.read_csv(p_hvtcache)
                    hitting_vs_team_cache['G_list'] = hitting_vs_team_cache['G_list'].apply(ast.literal_eval)
                    hitting_vs_team_cache = hitting_vs_team_cache[hitting_vs_team_cache['Season'] != season]
                    hitting_vs_team_cache_ex = True

                if p_pvtcache.exists():
                    print('Loading cached vs-team pitching stats...')
                    pitching_vs_team_cache = pd.read_csv(p_pvtcache)
                    pitching_vs_team_cache['G_list'] = pitching_vs_team_cache['G_list'].apply(ast.literal_eval)
                    pitching_vs_team_cache = pitching_vs_team_cache[pitching_vs_team_cache['Season'] != season]
                    pitching_vs_team_cache_ex = True

            # vs-team splits need full career history regardless of whether the "for" stats
            # above used a cached/current-season-only gamelog, since a player's totals against
            # a given opponent span every season they've faced that opponent. But if the vs-team
            # caches themselves already cover every prior season, only the current season needs loading.
            if hitting_vs_team_cache_ex and pitching_vs_team_cache_ex:
                if all_seasons:
                    # gamelog_df/players_df cover every season; narrow to the current one
                    vs_team_gamelog = gamelog_df[gamelog_df['Season'].astype(int) == season]
                    vs_team_players = players_df[players_df['Season'].astype(int) == season]
                else:
                    # gamelog_df/players_df were already loaded above for just the current season
                    vs_team_gamelog = gamelog_df
                    vs_team_players = players_df
            elif all_seasons:
                vs_team_gamelog = gamelog_df
                vs_team_players = players_df
            else:
                print(f'Loading all {league} gamelogs for vs-team stats...')
                vs_team_gamelog = _load_gamelogs(season, league, all_seasons = True)
                vs_team_gamelog = _add_re_column(vs_team_gamelog, league)
                vs_team_gamelog = _add_war_columns(vs_team_gamelog)
                vs_team_players = _load_player_types(season, league, all_seasons = True)

            against_hitting_stats = get_hitting_stats(vs_team_gamelog, vs_team_players, against = True)
            against_pitching_stats = get_pitching_stats(vs_team_gamelog, vs_team_players, league, against = True)

            if hitting_vs_team_cache_ex:
                print('Concatenating cached vs-team hitting stats...')
                against_hitting_stats = pd.concat([hitting_vs_team_cache, against_hitting_stats], ignore_index = True)
            if league in active_leagues:
                print('Caching vs-team hitting stats...')
                against_hitting_stats.to_csv(p_hvtcache, index = False)

            against_hitting_stats = apply_hitting_game_adjustments(against_hitting_stats, league, against = True)
            against_hitting_stats = apply_hitting_run_adjustments(against_hitting_stats, league, against = True)

            if pitching_vs_team_cache_ex:
                print('Concatenating cached vs-team pitching stats...')
                against_pitching_stats = pd.concat([pitching_vs_team_cache, against_pitching_stats], ignore_index = True)
            if league in active_leagues:
                print('Caching vs-team pitching stats...')
                against_pitching_stats.to_csv(p_pvtcache, index = False)

            hitting_vs_team = get_aggregated_hitting_stats(_merge_franchises(against_hitting_stats, league), 'team')
            hitting_vs_team = hitting_vs_team[STANDARD_HITTING_VS_TEAM_COLS]
            hitting_vs_team.to_json(p_hvt, orient = 'records', indent = 2)

            pitching_vs_team = get_aggregated_pitching_stats(_merge_franchises(against_pitching_stats, league), 'team')
            pitching_vs_team = pitching_vs_team[STANDARD_PITCHING_VS_TEAM_COLS]
            pitching_vs_team = _replace_inf_with_sentinel(pitching_vs_team)
            pitching_vs_team.to_json(p_pvt, orient = 'records', indent = 2)

        print('Computing single-game records...')
        p_hgcache  = Path(f'../data/cache/{league}_hitting_game_stats_cache.csv')
        p_pgcache  = Path(f'../data/cache/{league}_pitching_game_stats_cache.csv')
        p_htgcache = Path(f'../data/cache/{league}_hitting_team_game_stats_cache.csv')
        p_ptgcache = Path(f'../data/cache/{league}_pitching_team_game_stats_cache.csv')
        p_hcgcache = Path(f'../data/cache/{league}_hitting_combined_game_stats_cache.csv')
        p_pcgcache = Path(f'../data/cache/{league}_pitching_combined_game_stats_cache.csv')

        sg_caches_exist = all(p.exists() for p in [
            p_hgcache, p_pgcache, p_htgcache, p_ptgcache, p_hcgcache, p_pcgcache
        ])

        if sg_caches_exist:
            hg_cache  = pd.read_csv(p_hgcache);  hg_cache  = hg_cache[hg_cache['Season']   != season]
            pg_cache  = pd.read_csv(p_pgcache);  pg_cache  = pg_cache[pg_cache['Season']   != season]
            htg_cache = pd.read_csv(p_htgcache); htg_cache = htg_cache[htg_cache['Season'] != season]
            ptg_cache = pd.read_csv(p_ptgcache); ptg_cache = ptg_cache[ptg_cache['Season'] != season]
            hcg_cache = pd.read_csv(p_hcgcache); hcg_cache = hcg_cache[hcg_cache['Season'] != season]
            pcg_cache = pd.read_csv(p_pcgcache); pcg_cache = pcg_cache[pcg_cache['Season'] != season]

            sg_gamelog = gamelog_df

            hitting_game  = pd.concat([hg_cache,  get_hitting_game_stats(sg_gamelog)],          ignore_index=True)
            pitching_game = pd.concat([pg_cache,  get_pitching_game_stats(sg_gamelog)],         ignore_index=True)
            hitting_team  = pd.concat([htg_cache, get_hitting_team_game_stats(sg_gamelog)],     ignore_index=True)
            pitching_team = pd.concat([ptg_cache, get_pitching_team_game_stats(sg_gamelog)],    ignore_index=True)
            hitting_comb  = pd.concat([hcg_cache, get_hitting_combined_game_stats(sg_gamelog)], ignore_index=True)
            pitching_comb = pd.concat([pcg_cache, get_pitching_combined_game_stats(sg_gamelog)],ignore_index=True)
        else:
            if all_seasons:
                sg_gamelog = gamelog_df
            else:
                print(f'Loading all {league} gamelogs for single-game records...')
                sg_gamelog = _load_gamelogs(season, league, all_seasons=True)
                sg_gamelog = _add_re_column(sg_gamelog, league)
                sg_gamelog = _add_war_columns(sg_gamelog)

            hitting_game  = get_hitting_game_stats(sg_gamelog)
            pitching_game = get_pitching_game_stats(sg_gamelog)
            hitting_team  = get_hitting_team_game_stats(sg_gamelog)
            pitching_team = get_pitching_team_game_stats(sg_gamelog)
            hitting_comb  = get_hitting_combined_game_stats(sg_gamelog)
            pitching_comb = get_pitching_combined_game_stats(sg_gamelog)

        if league in active_leagues:
            hitting_game.to_csv(p_hgcache,   index=False)
            pitching_game.to_csv(p_pgcache,  index=False)
            hitting_team.to_csv(p_htgcache,  index=False)
            pitching_team.to_csv(p_ptgcache, index=False)
            hitting_comb.to_csv(p_hcgcache,  index=False)
            pitching_comb.to_csv(p_pcgcache, index=False)

        is_playoff = league.endswith('_playoff')
        player_rec = get_single_game_records(hitting_game, pitching_game, is_playoff=is_playoff)
        team_rec   = get_team_game_records(hitting_team, pitching_team, is_playoff=is_playoff)
        comb_rec   = get_combined_game_records(hitting_comb, pitching_comb, is_playoff=is_playoff)

        with open(p_sgr, 'w') as f:
            json.dump({'player': player_rec, 'team': team_rec, 'combined': comb_rec}, f, indent=2)
        print(f'Single-game records written to {p_sgr}')

        # Exclude the active (incomplete) session from achievements
        if league in active_leagues:
            active_sess = pitching_game[pitching_game['Season'] == season]['Session'].max()
            ach_pitching = pitching_game[~((pitching_game['Season'] == season) & (pitching_game['Session'] == active_sess))]
            ach_hitting  = hitting_game[~((hitting_game['Season'] == season) & (hitting_game['Session'] == active_sess))]
        else:
            ach_pitching = pitching_game
            ach_hitting  = hitting_game

        achievements = {
            'no_hitters': get_no_hitters(ach_pitching, is_playoff=is_playoff),
            'cycles':     get_cycles(ach_hitting, is_playoff=is_playoff),
            'triangles':  get_triangles(ach_hitting, is_playoff=is_playoff),
            'multi_hr':   get_multi_hr_games(ach_hitting, is_playoff=is_playoff),
        }
        with open(p_ach, 'w') as f:
            json.dump(achievements, f, indent=2)
        print(f'Achievements written to {p_ach}')

        if league == 'mlr':
            print('Computing streak records...')
            p_sr_cache = Path('../data/cache/mlr_streak_records_cache.json')
            if not all_seasons and sg_caches_exist:
                sr_cache = _load_streak_cache(p_sr_cache)
                cache_valid = (sr_cache is not None and
                               sr_cache.get('cached_through_season') == season - 1)
                if not cache_valid:
                    print('Loading all mlr gamelogs for streak records...')
                    streak_gamelog = _load_gamelogs(season, 'mlr', all_seasons=True)
                    streak_gamelog = _add_re_column(streak_gamelog, 'mlr')
                    streak_gamelog = _add_war_columns(streak_gamelog)
                else:
                    streak_gamelog = sg_gamelog
            else:
                streak_gamelog = sg_gamelog
            streak_recs = get_streak_records(streak_gamelog, hitting_game,
                                             hitting_team_game_stats=hitting_team,
                                             pitching_game_stats=pitching_game,
                                             cache_path=p_sr_cache,
                                             season_active=season_active)
            p_streaks = Path('../docs/generated/mlr_streak_records.json')
            with open(p_streaks, 'w') as f:
                json.dump(streak_recs, f, indent=2)
            print(f'Streak records written to {p_streaks}')

        # subrows are added after all aggregations so that things aren't counted twice
        hitting_stats = create_hitting_subrows(hitting_stats)
        hitting_stats = split_stats.label_types(hitting_stats, typed_hitting, 'Batting Type') # multi-team totals
        hitting_stats = _finalize_stats_df(hitting_stats)
        hitting_stats.to_json(p_hs, orient = 'records', indent = 2)

        pitching_stats = create_pitching_subrows(pitching_stats)
        pitching_stats = split_stats.label_types(pitching_stats, typed_pitching, 'Pitching Type')
        pitching_stats = _finalize_stats_df(pitching_stats)
        pitching_stats.to_json(p_ps, orient = 'records', indent = 2)
        
        print('Processing complete.')

    mlr_rows = all_fbb_seasons[all_fbb_seasons['League'].str.lower() == 'mlr']['Season']
    most_recent_mlr = int(str(mlr_rows.iloc[-1]).rstrip('AB'))
    print('Updating glossary RE Matrix...')
    update_glossary_re_matrix(most_recent_mlr)

    print('Generating playoff brackets...')
    generate_brackets('mlr')
    generate_brackets('milr')
    generate_brackets('fcb')
    generate_brackets('gib')
    generate_brackets('wbc')
    generate_brackets('llr')
    print('Playoff brackets generated.')

    # Outside the per-league loop so lineup or adjustment edits are picked up for finished leagues too.
    # Only seasons whose inputs changed are rebuilt.
    print('Generating box scores...')
    try:
        generate_box_scores()
    except Exception:
        traceback.print_exc()
        failed_leagues.append('box scores')

    print('Generating matchups...')
    try:
        generate_matchups()
    except Exception:
        traceback.print_exc()
        failed_leagues.append('matchups')

    print('Generating transactions...')
    try:
        generate_transactions()
    except Exception:
        traceback.print_exc()
        failed_leagues.append('transactions')

    # Finished seasons are built once; each league's active season is rebuilt every run.
    print('Generating schedules...')
    try:
        generate_schedules()
    except Exception:
        traceback.print_exc()
        failed_leagues.append('schedules')

    print('Generating MLR debuts...')
    try:
        generate_mlr_debuts()
    except Exception:
        traceback.print_exc()
        failed_leagues.append('MLR debuts')

    if failed_leagues:
        print(f'\nFAILED: {len(failed_leagues)} step(s) failed (active league with no gamelog data, or a failed build): '
              f'{", ".join(failed_leagues)}')
        sys.exit(1)

if __name__ == '__main__':
    main()