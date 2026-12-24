'''
Splitting pitching stats by the type a pitcher had in each game.

Decisions, neutrals, charged runs and the decision sheet are all keyed by pitcher ID, so each (player, type) pair is
temporarily given its own ID (player ID * 100 + n). The normal pipeline then splits every stat consistently.
'''
import numpy as np
import pandas as pd

from game_played_adjustments import _parse_season

_SINGLE = ['W', 'L', 'SV', 'GSH', 'GSA', 'GFH', 'GFA', 'CGH', 'CGA', 'SHOH', 'SHOA', 'QSH', 'QSA']
_LISTS = ['HLDH', 'HLDA', 'BSH', 'BSA']


class TypeKeys:
    def __init__(self, df, main_only = False):
        rows = df.dropna(subset = ['Pitcher ID'])
        types = rows['Pit Type'].str.split('-', n = 1).str[0] if main_only else rows['Pit Type']
        games = pd.DataFrame({'Season': rows['Season'].astype(float), 'Game': rows['Game ID'].astype(int),
                              'Session': rows['Session'], 'ID': rows['Pitcher ID'].astype(int), 'Type': types})
        games = games.sort_values(['Session', 'Game'], kind = 'stable').drop_duplicates(['Game', 'ID'])

        self.types = {}   # key -> type
        self.by_game = {} # (game ID, player ID) -> key
        self.latest = {}  # (season, player ID) -> key of the most recent game
        codes = {}        # (player ID, type) -> key
        counts = {}
        for season, game, _, pid, kind in games.itertuples(index = False):
            if (pid, kind) not in codes:
                codes[(pid, kind)] = pid * 100 + counts.get(pid, 0)
                counts[pid] = counts.get(pid, 0) + 1
                self.types[codes[(pid, kind)]] = kind
            self.by_game[(game, pid)] = self.latest[(season, pid)] = codes[(pid, kind)]

    def key(self, season, game, pid):
        '''The temporary ID for a player in one game; a game with no gamelog uses the latest type that season.'''
        if pid is None or pd.isna(pid):
            return pid
        pid = int(pid)
        found = self.by_game.get((int(game), pid), self.latest.get((float(season), pid)))
        return pid * 100 if found is None else found

    @staticmethod
    def player_ids(keys):
        return keys.astype(int) // 100

    def relabel_gamelog(self, df):
        df = df.copy()
        for col in ['Pitcher ID', 'Charged Pitcher ID']:
            df[col] = pd.to_numeric(pd.Series(
                [self.key(s, g, p) for s, g, p in zip(df['Season'], df['Game ID'], df[col])],
                index = df.index, dtype = object))
        return df

    def relabel_decisions(self, decisions):
        out = decisions.copy()
        seasons, games = out['Season'].tolist(), out['Game ID'].tolist()
        for col in _SINGLE:
            out[col] = pd.Series([self.key(s, g, p) for s, g, p in zip(seasons, games, out[col])],
                                 index = out.index, dtype = object)
        for col in _LISTS:
            out[col] = pd.Series([[self.key(s, g, p) for p in ids] if isinstance(ids, list) else ids
                                  for s, g, ids in zip(seasons, games, out[col])], index = out.index, dtype = object)
        return out

    def relabel_adjustments(self, sheet):
        out = sheet.copy()
        for col in ['Win+', 'Win-', 'Loss+', 'Loss-']:
            out[col] = [np.nan if pd.isna(p) else self.key(_parse_season(s)[0], g, p)
                        for s, g, p in zip(out['Season'], out['Game ID'], out[col])]
        return out

    def merge_players(self, pitching_stats, players):
        '''Player attributes by real ID, with Pitching Type taken from the key. ID stays the temporary one.'''
        attrs = players.drop(columns = 'Pitching Type').rename(columns = {'ID': '_player'})
        out = pitching_stats.assign(_player = self.player_ids(pitching_stats['ID']))
        out = out.merge(attrs, on = ['Season', '_player'], how = 'left').drop(columns = '_player')
        out['Pitching Type'] = out['ID'].astype(int).map(self.types).fillna('')
        return out
