'''
Stat tables at a finer grain than player / season / team:

  - by type: the batting or pitching type at the time of each play, for seasons with a mid-season type change and for
    the by-type totals
  - by position and by lineup spot (batting, MLR and MLR playoffs, enriched seasons only)
  - by number of outs and by base state at the start of the play (batting, and opponent batting for pitchers;
    MLR and MLR playoffs, all seasons)
  - by inning (batting and pitching, MLR and MLR playoffs, all seasons); innings are whole, so pitching has ERA and ERA-
  - by home / away (batting and pitching, as by inning, plus pitcher decisions)
  - by the player's hand and the opposing hand (batting, and opponent batting for pitchers)

The "build" functions make the grain from a gamelog (these are what gets cached); the rest layer on the lineup and
adjustment sheet games and runs, and turn the tables into the generated files.
'''
import functools
import re
from pathlib import Path

import numpy as np
import pandas as pd

from create_subrows import create_hitting_subrows, create_pitching_subrows
from game_played_adjustments import apply_hitting_game_adjustments, appearances
from runs_scored_adjustments import apply_hitting_run_adjustments
from get_hitting_stats import (_hitting_stats_table, _calculate_ops_plus, _aggregate_stats as _aggregate_hitting)
from get_pitching_stats import (get_pitching_stats, _pitching_stats_table, _drop_redundant_adjustments,
    _aggregate_stats as _aggregate_pitching)
from determine_pitcher_decisions import get_pitcher_decisions, get_game_level_decisions, get_active_session
from finished_games import lineup_game_ids
from calculate_pitching_neutrals import _calculate_pitching_neutrals
from calculate_fip_constant import _get_fip_constants
from lineup_appearances import position_appearances, lineup_spot_appearances
from lineup_rules import POS_NAMES

_DATA = Path(__file__).resolve().parent.parent / 'data'

# gamelog Position numbers: 1-9 fielding positions, 10 DH, 11 PH, 12 PR
_POSITIONS = {**{n: POS_NAMES[str(n)] for n in range(1, 10)}, 10: 'DH', 11: 'PH', 12: 'PR'}
_GAMELOG_COLS = {'Pos': 'Position', 'Lineup Spot': 'Batting Order'}
# situational splits; named apart from the gamelog's own Outs / OBC, which the stat calculations still read
_SITUATION_COLS = {'Out Count': 'Outs', 'Base State': 'OBC'}
_HITTING_COUNTS = ['HR', '3B', '2B', '1B', 'BB', 'IBB', 'FO', 'SO', 'Auto K', 'PO', 'RGO', 'LGO', 'LO',
    'SF', 'SH', 'GO', 'GIDP', 'GITP', 'SB', 'CS', 'H', 'PA', 'AB', 'TB', 'G', 'R', 'RBI',
    '1RHR', '2RHR', '3RHR', '4RHR', 'TB+', 'H_RISP', 'AB_RISP',
    'SB 2B', 'SB 3B', 'SB Home', 'CS 2B', 'CS 3B', 'CS Home',
    'Total Diff', 'Total Plays', 'RE24', 'WPA', 'WAR', '0 Diffs', '500 Diffs',
    'nH', 'nTB', 'nBB', 'nFO', 'nSH', 'nPA', 'nAB', 'nSF']
_PITCHING_COUNTS = ['HR', '3B', '2B', '1B', 'BB', 'IBB', 'Auto BB', 'FO', 'SO', 'PO', 'RGO', 'LGO', 'LO',
    'SF', 'SH', 'GO', 'DP', 'TP', 'SB', 'CS', 'H', 'IP', 'BF', 'AB', 'TB', 'G', 'ER',
    'Total Diff', 'Total Plays', 'RE24', 'WAR', 'WPA', '0 Diffs', '500 Diffs', '300+ Pitches', '400+ Pitches',
    'W', 'L', 'SV', 'HLD', 'BS', 'GS', 'GF', 'CG', 'SHO', 'OPP', 'nER', 'nIP']
_MULTI_TYPE = re.compile(r'\d+TY')


# ---- building the grain from a gamelog ------------------------------------

def _finish_hitting_split(table, players, split):
    table = table.merge(players.drop(columns = split, errors = 'ignore'), on = ['Season', 'ID'], how = 'left')
    return _calculate_ops_plus(table)


def build_typed_hitting(df, players):
    table = _hitting_stats_table(df.assign(**{'Batting Type': df['Bat Type']}), split = 'Batting Type')
    return _finish_hitting_split(table, players, 'Batting Type')


def build_typed_pitching(df, players, league):
    return get_pitching_stats(df, players, league, split_types = 'full')


def build_split_hitting(df, players, split):
    '''Batting stats by 'Pos' or 'Lineup Spot' for the enriched seasons in df; None if there are none.'''
    df = df[df['Enriched'].astype(bool)]
    if df.empty:
        return None
    values = pd.to_numeric(df[_GAMELOG_COLS[split]], errors = 'coerce')
    if split == 'Pos':
        labels = values.map(_POSITIONS)
    else:
        labels = values.map(lambda v: str(int(v)), na_action = 'ignore')
    # rows with no value stay in (as '') so the league averages cover every play; they are dropped from the output
    table = _hitting_stats_table(df.assign(**{split: labels.fillna('')}), split = split)
    return _finish_hitting_split(table, players, split)


def build_situation_hitting(df, players, split):
    '''Batting stats by 'Out Count' or 'Base State' (the OBC code) before each play.'''
    labels = df[_SITUATION_COLS[split]].astype(int).astype(str)
    table = _hitting_stats_table(df.assign(**{split: labels}), split = split)
    return _finish_hitting_split(table, players, split)


def _opponent_batting(df, players, split, label):
    '''
    The batting line against each pitcher, split by label(df): the hitting table grouped by pitcher, with WAR taken
    from the pitcher's side of each play. RE24 stays as is, so lower is better for the pitcher.
    '''
    df = df[df['Pitcher ID'].notna()] # the added runner-movement rows have none
    df = df.assign(**{'Hitter ID': df['Pitcher ID'].astype(int), 'Batter WAR': df['Pitcher WAR']})
    df = df.assign(**{split: label(df)})
    table = _finish_hitting_split(_hitting_stats_table(df, split = split), players, split)

    # automatic walks are only counted on the pitching side
    keys = ['ID', 'Season', 'Team', split]
    auto = (df[df['Exact Result'] == 'AUTO BB']
            .groupby(['Hitter ID', 'Season', 'Batter Team', split]).size().rename('Auto BB').reset_index()
            .rename(columns = {'Hitter ID': 'ID', 'Batter Team': 'Team'}))
    table = table.merge(auto, on = keys, how = 'left')
    table['Auto BB'] = table['Auto BB'].fillna(0).astype(int)
    return table


def build_situation_opponent_batting(df, players, split):
    '''The batting line against each pitcher by 'Out Count' or 'Base State'.'''
    return _opponent_batting(df, players, split, lambda d: d[_SITUATION_COLS[split]].astype(int).astype(str))


def _matchup_labels(df, own, opposing):
    '''Both hands as one label, own first ('RL'); '' when either is unknown.'''
    return (df[own] + df[opposing]).where((df[own] != '') & (df[opposing] != ''), '')


def build_hand_hitting(df, players):
    table = _hitting_stats_table(df.assign(Matchup = _matchup_labels(df, 'Bat Hand', 'Pit Hand')), split = 'Matchup')
    return _finish_hitting_split(table, players, 'Matchup')


def build_hand_opponent_batting(df, players):
    return _opponent_batting(df, players, 'Matchup', lambda d: _matchup_labels(d, 'Pit Hand', 'Bat Hand'))


# Innings in a regulation game where it isn't 6
_REGULATION = {'gib': {1: 4, 2: 4, 3: 4}, 'fcb': {3: 3, 4: 4, 5: 4, 6: 4, 7: 4}}


def _inning_labels(df, league):
    '''The inning of each play ('T3' -> '3'), with everything past regulation together as 'Extra'.'''
    number = df['Inning'].str[1:].astype(int)
    regulation = df['Season'].astype(int).map(_REGULATION.get(league, {})).fillna(6)
    return number.astype(str).where(number <= regulation, 'Extra')


def build_inning_hitting(df, players, league):
    table = _hitting_stats_table(df.assign(**{'Inning Split': _inning_labels(df, league)}), split = 'Inning Split')
    return _finish_hitting_split(table, players, 'Inning Split')


_DECISIONS = ['W', 'L', 'SV', 'HLD', 'BS', 'OPP', 'GS', 'GF', 'CG', 'SHO', 'QS']


def _pitching_by(df, league, labels, column, decisions_for = None):
    '''
    Pitching stats split by a label that is the same for a whole half inning. Each label's plays are run through the
    season calculations on their own, so earned runs and the neutral replay behind ERA- work as usual. Decisions are
    0 unless decisions_for(label) returns per-game decisions to count. ERA- still needs add_split_era_minus.
    '''
    fip_constants = _get_fip_constants(league)
    tables = []
    for label, part in df.groupby(labels):
        if decisions_for:
            wls = get_pitcher_decisions(part, league, False, decisions_for(label))
            wls = wls[wls['ID'] != -1]
        else:
            wls = pd.DataFrame({'ID': pd.Series(dtype = part['Pitcher ID'].dtype),
                                'Season': pd.Series(dtype = part['Season'].dtype),
                                'Team': pd.Series(dtype = object),
                                **{col: pd.Series(dtype = float) for col in _DECISIONS}})
        neutrals = _calculate_pitching_neutrals(part, league)
        table = _pitching_stats_table(part, wls, neutrals, fip_constants.copy())
        tables.append(table.assign(**{column: label}))
    return pd.concat(tables, ignore_index = True)


def build_inning_pitching(df, players, league):
    '''Pitching by inning. Decisions belong to whole games, so there are none. (players is unused.)'''
    return _pitching_by(df, league, _inning_labels(df, league), 'Inning Split')


def _home_away_labels(df, pitching):
    '''The home team bats in the bottom of an inning and pitches in the top.'''
    home = df['Inning'].str[0] == ('T' if pitching else 'B')
    return home.map({True: 'Home', False: 'Away'})


def build_home_away_hitting(df, players):
    table = _hitting_stats_table(df.assign(**{'Home/Away': _home_away_labels(df, False)}), split = 'Home/Away')
    return _finish_hitting_split(table, players, 'Home/Away')


def adjust_home_away_hitting(table, league, df):
    '''Games from the lineups and games-played sheet, and moved runs, each on the side the team was on that game.'''
    decisions = _game_decisions(df, league)
    home = {(float(s), int(g)): team for s, g, team in zip(decisions['Season'], decisions['Game ID'], decisions['HomeTeam'])}

    def side(season, game, team):
        return None if (float(season), int(game)) not in home else ('Home' if home[float(season), int(game)] == team else 'Away')

    apps = appearances(league)
    apps = apps.assign(**{'Home/Away': [side(s, g, t) for s, g, t in zip(apps['Season'], apps['GameKey'], apps['Team'])]})
    table = apply_hitting_game_adjustments(table, league, split = 'Home/Away', split_apps = apps.dropna(subset = ['Home/Away']))
    return apply_hitting_run_adjustments(table, league, split = 'Home/Away',
                                         resolve = lambda r, pid, delta: side(r.Season, r.GameKey, r.Team))


def _one_side_decisions(decisions, side):
    '''
    Per-game decisions with only the home or only the away team's kept. The other side's are given to a stand-in
    pitcher -1 (dropped after counting), since the counting needs every column to hold something.
    '''
    out = decisions.copy()
    mine, theirs = ('H', 'A') if side == 'Home' else ('A', 'H')
    team = out[f'{side}Team']
    out['W'] = out['W'].where(out['WinTeam'] == team, -1)
    out['SV'] = out['SV'].where(out['WinTeam'] == team, -1)
    out['L'] = out['L'].where(out['LossTeam'] == team, -1)
    for col in ['GS', 'GF', 'CG', 'SHO', 'QS']:
        out[f'{col}{theirs}'] = -1
    for col in ['HLD', 'BS']:
        out[f'{col}{theirs}'] = [[-1]] * len(out)
    return out


def _game_decisions(df, league):
    return get_game_level_decisions(df, *get_active_session(df, league), lineup_game_ids(league))


def build_home_away_pitching(df, players, league):
    decisions = _game_decisions(df, league)
    return _pitching_by(df, league, _home_away_labels(df, True), 'Home/Away',
                        lambda side: _one_side_decisions(decisions, side))


def adjust_home_away_pitching(table, league, df):
    '''
    The decision adjustments sheet, each entry applied to the side its team was on. An entry for a game with no
    gamelog (a forfeit) has no known side and is left out.
    '''
    sheet = pd.read_csv(_DATA / 'pitcher_decision_adjustments.csv')
    sheet = sheet[sheet['League'].str.lower() == league].copy()
    if sheet.empty:
        return table
    decisions = _game_decisions(df, league)
    sheet = _drop_redundant_adjustments(sheet, decisions, league)
    home = {(float(s), int(g)): team for s, g, team in zip(decisions['Season'], decisions['Game ID'], decisions['HomeTeam'])}
    for _, row in sheet.iterrows():
        for name, col in (('Win', 'W'), ('Loss', 'L')):
            for sign, delta in (('+', 1), ('-', -1)):
                pid, team = row[f'{name}{sign}'], row[f'{name}{sign}Team']
                if pd.isna(pid):
                    continue
                key = (float(row['Season']), int(row['Game ID']))
                if key not in home:
                    print(f'Home/away: no gamelog for {league} game {key[1]}, so its {name}{sign} is not split')
                    continue
                side = 'Home' if home[key] == team else 'Away'
                rows = table.index[(table['ID'] == int(pid)) & (table['Season'].astype(float) == key[0])
                                   & (table['Team'] == team) & (table['Home/Away'] == side)]
                if len(rows):
                    table.loc[rows[0], col] += delta
                else:
                    print(f'Home/away: no {side} row for pitcher {int(pid)} in {league} game {key[1]}')
    return table


def bonus_type_totals(typed_pitching):
    '''
    Career pitching by full type (TYPE-BONUS). The player page shows these under their main type, or names the main
    type's row after the only one.
    '''
    typed = typed_only(typed_pitching, 'Pitching Type')
    return _aggregate_pitching(typed, _PITCHING_COUNTS, [], ['G_list'], ['ID', 'Pitching Type'])


def add_split_era_minus(table):
    '''ERA- against the season's league ERA over all plays, not only those in the row's split.'''
    season = table.groupby('Season')[['nER', 'nIP']].transform('sum')
    table['lgnERA'] = season['nER'] / season['nIP'] * 6
    return table


def aggregate_split_pitching(table, column):
    '''Career totals of a pitching split.'''
    return _aggregate_pitching(table, _PITCHING_COUNTS, [], ['G_list'], ['ID', column])


# ---- games and runs -------------------------------------------------------

def _type_lookup(typed, col):
    '''
    (player, season, game) -> the type he had in that game, from the games behind each row of the typed table. A game
    with no gamelog row for him (lineup only) takes the type of his nearest game that season.
    '''
    games = {}
    for pid, season, kind, game_ids in zip(typed['ID'], typed['Season'], typed[col], typed['G_list']):
        games.setdefault((int(pid), float(season)), {}).update({int(g): kind for g in game_ids})

    def lookup(pid, season, game):
        mine = games.get((int(pid), float(season)))
        if not mine:
            return None
        return mine[min(mine, key = lambda g: (abs(g - int(game)), g))]

    return lookup


def adjust_typed_hitting(typed, league, players):
    lookup = _type_lookup(typed, 'Batting Type')
    sheet = {(int(i), float(s)): t for i, s, t in zip(players['ID'], players['Season'], players['Batting Type'])
             if isinstance(t, str)}

    def type_in(pid, season, game):
        return lookup(pid, season, game) or sheet.get((int(pid), float(season)), '')

    apps = appearances(league)
    apps = apps.assign(**{'Batting Type': [type_in(i, s, g) for i, s, g in
                                           zip(apps['ID'], apps['Season'], apps['GameKey'])]})
    typed = apply_hitting_game_adjustments(typed, league, split = 'Batting Type', split_apps = apps)
    return apply_hitting_run_adjustments(typed, league, split = 'Batting Type',
                                         resolve = lambda r, pid, delta: type_in(pid, r.Season, r.GameKey))


@functools.lru_cache(maxsize = None)
def _scoring_positions(league, raw_season):
    '''(raw Game ID, hitter ID) -> Position on the row where he is logged as scoring.'''
    path = _DATA / 'raw_gamelogs' / f'{league}_raw_gamelog_S{raw_season}.csv'
    log = pd.read_csv(path)
    log = log[(log['Run'] > 0) & log['Position'].notna() & log['Hitter ID'].notna()]
    return {(int(g), int(h)): _POSITIONS.get(int(p)) for g, h, p in zip(log['Game ID'], log['Hitter ID'], log['Position'])}


def _split_appearances(league, split):
    return position_appearances(league) if split == 'Pos' else lineup_spot_appearances(league)


def adjust_split_hitting(table, league, split):
    apps = _split_appearances(league, split)
    codes = {}
    for pid, game, value in zip(apps['ID'], apps['GameKey'], apps[split]):
        codes.setdefault((int(pid), int(game)), []).append(value)

    def resolve(r, pid, delta):
        held = codes.get((pid, int(r.GameKey)))
        if split == 'Pos' and delta < 0:
            # take the run off the position it was logged under
            raw_game = int(r.GameKey) % 1000 - (500 if r.RawSeason.upper().endswith('B') else 0)
            logged = _scoring_positions(league, r.RawSeason).get((raw_game, pid))
            if logged:
                return logged
        if not held:
            return None
        return 'PR' if 'PR' in held else held[-1]

    table = apply_hitting_game_adjustments(table, league, split = split, split_apps = apps)
    return apply_hitting_run_adjustments(table, league, split = split, resolve = resolve)


# ---- type labels ----------------------------------------------------------

def _label(kinds):
    return next(iter(kinds)) if len(kinds) == 1 else f'{len(kinds)}TY'


def label_types(stats, typed, col):
    '''
    Set the type column of a season table (with multi-team total rows) from the typed table: the one type played
    under, or 2TY / 3TY. Pitching also gets its main type, null when the main types differ.
    '''
    team_kinds, season_kinds = {}, {}
    for pid, season, team, kind in zip(typed['ID'], typed['Season'], typed['Team'], typed[col]):
        if isinstance(kind, str) and kind:
            team_kinds.setdefault((int(pid), float(season), team), set()).add(kind)
            season_kinds.setdefault((int(pid), float(season)), set()).add(kind)

    labels, mains = stats[col].astype(object).tolist(), None
    if col == 'Pitching Type':
        mains = stats['Pitching Type (Main)'].astype(object).tolist()
    for n, (pid, season, team) in enumerate(zip(stats['ID'], stats['Season'], stats['Team'])):
        if re.fullmatch(r'\d+TM', str(team)):
            kinds = season_kinds.get((int(pid), float(season)))
        else:
            kinds = team_kinds.get((int(pid), float(season), team))
        if not kinds:
            continue
        labels[n] = _label(kinds)
        if mains is not None:
            main = {k.split('-')[0] for k in kinds}
            mains[n] = next(iter(main)) if len(main) == 1 else np.nan
    stats[col] = labels
    if mains is not None:
        stats['Pitching Type (Main)'] = mains
    return stats


def null_multi_types(agg):
    '''Career and team rows keep a type only when everything in them shares it, so a 2TY season blanks it.'''
    for col in ['Batting Type', 'Pitching Type']:
        if col in agg.columns:
            agg.loc[agg[col].map(lambda v: isinstance(v, str) and bool(_MULTI_TYPE.fullmatch(v))), col] = np.nan
    return agg


def label_totals(agg, typed, col, keys):
    '''
    Type column of a player's career (keys ['ID']) or per-franchise (['ID', 'Franchise']) rows: the one type played
    under, or how many (2TY, 3TY ...). Team-wide columns of the other role are blanked as in null_multi_types.
    '''
    agg = null_multi_types(agg)
    kinds = typed_only(typed, col).groupby(keys)[col].agg(lambda s: _label(set(s)))
    index = pd.MultiIndex.from_frame(agg[keys]) if len(keys) > 1 else pd.Index(agg[keys[0]])
    labels = pd.Series(kinds.reindex(index).to_numpy(), index = agg.index)
    agg[col] = labels.fillna(agg[col])
    return agg


def typed_only(typed, col):
    '''Rows with a known type, for the by-type totals.'''
    return typed[typed[col].fillna('') != '']


def type_splits(typed, col, is_pitching):
    '''The per-type rows of every player-season with more than one type, including its multi-team totals.'''
    typed = typed_only(typed, col)
    multi = typed[typed.groupby(['ID', 'Season'])[col].transform('nunique') > 1].copy()
    if multi.empty:
        return multi
    create = create_pitching_subrows if is_pitching else create_hitting_subrows
    return create(multi, keys = [col])


def main_type_splits(typed_pitching):
    '''
    Extra rows by main type alone, needed only for a season where a pitcher changed main type and also has two
    bonuses of one main type (otherwise each full-type row is already its main type's row). They are added up from
    the typed table, so no gamelog is read. Returns None when there is no such season.
    '''
    def needs(kinds):
        mains = [k.split('-')[0] for k in set(kinds)]
        return len(set(mains)) > 1 and len(mains) > len(set(mains))

    typed = typed_only(typed_pitching, 'Pitching Type')
    kinds = typed.groupby(['ID', 'Season'])['Pitching Type'].apply(needs)
    if not kinds.any():
        return None
    keep = set(kinds[kinds].index)
    rows = typed[[(i, s) in keep for i, s in zip(typed['ID'], typed['Season'])]].copy()
    rows['Pitching Type'] = rows['Pitching Type'].str.split('-').str[0]

    group = ['ID', 'Season', 'Team', 'Pitching Type']
    counts = [c for c in _PITCHING_COUNTS if c in rows.columns]
    # everything else is the same for all of a player's rows on a team, or recalculated from the counts
    constants = [c for c in rows.columns if c not in group + counts + ['G_list', 'FIP Constant', 'lgnERA']]
    # a main type with a single full type keeps its row as it is; only the others are added up
    combine = rows.duplicated(group, keep = False)
    several = rows[combine]
    table = _aggregate_pitching(several, counts, [], ['G_list'], group)
    table = table.merge(several.groupby(group)[[c for c in constants if c not in table.columns]].first().reset_index(),
                        on = group)
    table['G'] = table['G_list'].map(len)
    table['Last Session'] = several.groupby(group)['Last Session'].max().to_numpy()
    return pd.concat([rows[~combine], table], ignore_index = True)


# ---- position / lineup spot outputs ----------------------------------------

def aggregate_split(table, group, split):
    '''Career totals of a split table, e.g. group ['ID', 'Pos'].'''
    table = table[table[split] != '']
    constants = [c for c in ['Handedness'] if c in table.columns]
    counts = _HITTING_COUNTS + [c for c in ['Auto BB'] if c in table.columns] # pitcher tables only
    return _aggregate_hitting(table, counts, constants, ['G_list'], group)


def split_season_rows(table, split):
    '''Season rows of a split table, with multi-team totals.'''
    table = table[table[split] != ''].copy()
    table = create_hitting_subrows(table, keys = [split])
    return table.drop(columns = ['Batting Type', 'Pitching Type', 'Position'], errors = 'ignore')
