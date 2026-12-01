'''
Local data-entry app for game lineups (positions, substitution innings, batting-order slots).

    python scripts/lineup_entry/server.py        # then open http://127.0.0.1:8777

Batting slots and "who batted" come from the raw gamelogs; the app pre-fills everything it can
and the user confirms positions / innings and places players who never had a plate appearance.
Saved lineups go to data/game_lineups/{league}_S{season}.csv (one row per player per game). Rules live in lineup_rules.py.
'''
import csv
import json
import os
import re
import shutil
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd

import lineup_rules as R

HERE = Path(__file__).resolve().parent
DATA = HERE.parent.parent / 'data'
GAMELOGS = DATA / 'raw_gamelogs'
PLAYER_TYPES = DATA / 'raw_player_types'
PLAYERS_JSON = HERE.parent.parent / 'docs' / 'generated' / 'all_players.json'
LINEUPS_DIR = DATA / 'game_lineups'  # one CSV per league-season, e.g. fcb_S13.csv
BACKUP_DIR = DATA / 'lineup_backups'
BACKUPS_KEPT = 30
LINKS_CSV = DATA / 'reddit_game_links.csv'
ADJ_CSV = DATA / 'game_played_adjustments.csv'  # tracked copy, refreshed nightly; used when the live sheet can't be fetched
ADJ_URL = ('https://docs.google.com/spreadsheets/d/1hyr3ITHxRkJy7mmM8ae7gLrWxA6J0eZUx0Qud7sreWI'
           '/export?format=csv&gid=0')
_ADJ_ROWS = None  # game-played adjustment rows, fetched live in memory so the tracked CSV isn't modified
LINKS_URL = ('https://docs.google.com/spreadsheets/d/1AkveuEwMjYSwbkHYhgC2K1NvsBz7arT8AfzuWlJzQ-g'
             '/export?format=csv&gid=1059927154')

# Pos = position code string, Innings = one token per Pos character ('-' = the game's start, blank allowed for a
# single-position starter), Flags = '' or 'irregular' (manually umpired game; lineup-validity rules waived).
COLS = ['League', 'Season', 'Session', 'Game ID', 'Team', 'Batting Slot', 'Slot Order',
        'Player ID', 'Name', 'Pos', 'Innings', 'Flags']

POS_NAMES = R.POS_NAMES
# Legacy files stored position names; they are converted to codes on load.
NAME_TO_CODE = {'DH': 'D', 'P': '1', 'C': '2', '1B': '3', '2B': '4', '3B': '5', 'SS': '6', 'LF': '7', 'CF': '8',
                'RF': '9', 'PH': 'H', 'PR': 'R'}

# PA Types that are real plate appearances for a batter (see simulate_runners / get_hitting_stats):
# 1 normal, 2 infield-in/sac fly variants, 3 bunt, 8 IBB, 9 auto K, 10 auto BB, 31 LLR error-on-out.
PA_TYPES = {1, 2, 3, 8, 9, 10, 31}
STEAL_TYPES = {4, 5, 6, 33}  # steal / caught-stealing attempts (33 = LLR caught stealing via error)
LINEUP_SIZE = R.LINEUP_SIZE


def season_key(label):
    '''"13" -> 13.0, "8A" -> 8.1, "8B" -> 8.2 so seasons sort chronologically.'''
    m = re.fullmatch(r'(\d+)([AB]?)', str(label))
    return int(m.group(1)) + {'': 0, 'A': 0.1, 'B': 0.2}[m.group(2)]


def list_gamelogs():
    '''{league: [season labels sorted]} from the files in data/raw_gamelogs.'''
    out = {}
    for f in GAMELOGS.glob('*_raw_gamelog_S*.csv'):
        m = re.fullmatch(r'(.+)_raw_gamelog_S(\d+[AB]?)\.csv', f.name)
        if m:
            out.setdefault(m.group(1), []).append(m.group(2))
    return {lg: sorted(s, key=season_key) for lg, s in sorted(out.items())}


def load_gamelog(league, season):
    df = pd.read_csv(GAMELOGS / f'{league}_raw_gamelog_S{season}.csv')
    df['Inning'] = df['Inning'].astype(str)
    return df


def all_players():
    with open(PLAYERS_JSON, encoding='utf-8') as f:
        return {int(p['ID']): p for p in json.load(f)}


# ---------------------------------------------------------------------------------------------------------
# Saved lineups
# ---------------------------------------------------------------------------------------------------------

def to_code(value):
    '''Legacy position names ('SS', 'PH') become codes; codes pass through with 0 -> D.'''
    value = str(value).strip().upper()
    return NAME_TO_CODE.get(value) or R.norm_code(value)


def parse_innings(text, n_steps):
    '''CSV Innings text -> list of n_steps strings ('' = none / game start). '-' is the start marker.'''
    toks = [t if t != '-' else '' for t in str(text).split()]
    return (toks + [''] * n_steps)[:n_steps]


def format_innings(inn):
    '''List -> CSV text. All-blank (a plain starter) stays blank so legacy rows are unchanged.'''
    return '' if not any(inn) else ' '.join(t or '-' for t in inn)


def lineup_path(league, season):
    return LINEUPS_DIR / f'{league}_S{season}.csv'


def load_saved(path):
    '''
    Saved lineups from one file, everything read as text. Normalized in memory only: legacy position names and the
    legacy 'Pos Change' column become codes, 0 becomes D, missing Innings / Flags columns become blank.
    The file itself is only rewritten when a game is saved.
    '''
    path = Path(path)
    if not path.exists():
        return pd.DataFrame(columns=COLS)
    df = pd.read_csv(path, dtype=str).fillna('')
    if 'Pos Change' in df.columns:
        df['Pos'] = [to_code(p) + (to_code(c) if c else '') for p, c in zip(df['Pos'], df['Pos Change'])]
        df = df.drop(columns=['Pos Change'])
    else:
        df['Pos'] = df['Pos'].map(to_code)
    for col in ('Innings', 'Flags'):
        if col not in df.columns:
            df[col] = ''
    return df[COLS]


def load_season(league, season):
    '''Saved lineups for one league-season (empty when nothing has been saved yet).'''
    return load_saved(lineup_path(league, season))


_LEAGUE_CACHE = {}  # league -> (signature of its files, DataFrame)


def load_league(league):
    '''Saved lineups for every season of a league, re-read only when one of its files changes.'''
    files = sorted(LINEUPS_DIR.glob(f'{league}_S*.csv')) if LINEUPS_DIR.exists() else []
    sig = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in files)
    cached = _LEAGUE_CACHE.get(league)
    if cached and cached[0] == sig:
        return cached[1]
    frames = [load_saved(f) for f in files]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLS)
    _LEAGUE_CACHE[league] = (sig, df)
    return df


def row_player(r, in_log):
    code = r['Pos']
    return {'id': int(r['Player ID']), 'name': r['Name'], 'pa': in_log, 'pos': code,
            'inn': parse_innings(r['Innings'], len(code)), 'source': 'saved'}


# ---------------------------------------------------------------------------------------------------------
# Sheets (Reddit links, game-played adjustments)
# ---------------------------------------------------------------------------------------------------------

def refresh_links():
    '''Download the Reddit game-thread links sheet to data/reddit_game_links.csv. Returns an error string, or '' on success.'''
    import requests
    try:
        r = requests.get(LINKS_URL, timeout=30)
        r.raise_for_status()
        if not r.content.startswith(b'League,'):
            return 'unexpected response (is the sheet still shared?)'
        LINKS_CSV.write_bytes(r.content)
        return ''
    except Exception as e:
        return f'{type(e).__name__}: {e}'


def refresh_adjustments():
    '''Fetch the game-played adjustments sheet into memory (not written to disk). Returns an error string, or ''.'''
    import io
    import requests
    global _ADJ_ROWS
    try:
        r = requests.get(ADJ_URL, timeout=30)
        r.raise_for_status()
        if not r.content.startswith(b'ID,'):
            return 'unexpected response (is the sheet still shared?)'
        _ADJ_ROWS = _parse_adjustments(pd.read_csv(io.BytesIO(r.content), dtype=str))
        return ''
    except Exception as e:
        return f'{type(e).__name__}: {e}'


def _parse_adjustments(df):
    '''Rows as dicts keyed for lookup: league (lowercase), season label (upper), raw game id, team, player id, notes.'''
    df = df.fillna('')
    rows = []
    for _, r in df.iterrows():
        try:
            rows.append({'league': r['League'].strip().lower(), 'season': r['Season'].strip().upper(),
                         'game_id': int(r['Game ID']), 'team': r['Team'].strip(), 'id': int(r['ID']), 'notes': r['Notes'].strip()})
        except ValueError:
            continue  # a row with a blank / non-numeric ID or Game ID can't be matched to anything
    return rows


def adjustment_rows(league, season):
    '''Game-played adjustment rows for one league-season (live sheet if it was fetched, else the tracked CSV).'''
    global _ADJ_ROWS
    if _ADJ_ROWS is None:
        _ADJ_ROWS = _parse_adjustments(pd.read_csv(ADJ_CSV, dtype=str)) if ADJ_CSV.exists() else []
    return [r for r in _ADJ_ROWS if r['league'] == league.lower() and r['season'] == str(season).upper()]


def note_position(notes):
    '''Position code a sheet note implies on its own ('' when the note doesn't say).'''
    n = notes.lower()
    if n.startswith('pitcher'):
        return '1'
    if n.startswith('pinch runner'):
        return 'R'
    return ''


def sheet_problems(league, season):
    '''Adjustment rows for this league-season that match no game in the gamelog (wrong Game ID, or a team that did not play).'''
    df = load_gamelog(league, season)
    teams = {}
    for gid, g in df.groupby('Game ID'):
        teams[int(gid)] = set(g['Batter Team'].astype(str).str.strip()) | set(g['Pitcher Team'].astype(str).str.strip())
    out = []
    for r in adjustment_rows(league, season):
        if r['game_id'] not in teams:
            out.append(f"ID {r['id']} ({r['team']}): game {r['game_id']} is not in the gamelog")
        elif r['team'] not in teams[r['game_id']]:
            out.append(f"ID {r['id']}: {r['team']} did not play in game {r['game_id']} (teams: {', '.join(sorted(teams[r['game_id']]))})")
    return out


def load_links(league):
    '''{(season label, raw game id): {'url', 'notes'}} for a league (sheet League is matched case-insensitively).'''
    if not LINKS_CSV.exists():
        return {}
    df = pd.read_csv(LINKS_CSV, dtype=str).fillna('')
    df = df[df['League'].str.lower() == league.lower()]
    return {(r['Season'].upper(), int(r['Game ID'])): {'url': r['Reddit Link'], 'notes': r['Notes']}
            for _, r in df.iterrows() if r['Reddit Link'].startswith(('https://', 'http://'))}


def roster_for(league, season, players):
    '''Players listed for this league-season (used for the add-player search), team first.'''
    path = PLAYER_TYPES / f'{league}_raw_player_type_S{season}.csv'
    out = []
    if path.exists():
        df = pd.read_csv(path).fillna('')  # free agents have a blank team; NaN is not valid JSON
        team_col = 'Team' if 'Team' in df.columns else None
        for _, r in df.iterrows():
            out.append({'id': int(r['Player ID']), 'name': str(r['Name']), 'team': str(r[team_col]) if team_col else '',
                        'pos': NAME_TO_CODE.get(str(r.get('Primary Position', '')).strip().upper(), '')})
    return out


# ---------------------------------------------------------------------------------------------------------
# Deriving a lineup from the gamelog
# ---------------------------------------------------------------------------------------------------------

def assign_slots(batters, anchors=None):
    '''
    Slot (0-8) of each plate appearance: the order cycles 0..8, except that an anchor {PA index: slot} forces
    the slot of that PA and the cycle continues from there. This is how a skipped / out-of-turn slot in a
    manually umpired game (ECO) is expressed.
    '''
    anchors = anchors or {}
    out, slot = [], 0
    for i in range(len(batters)):
        if i in anchors:
            slot = anchors[i] % LINEUP_SIZE
        out.append(slot)
        slot = (slot + 1) % LINEUP_SIZE
    return out


def conflict_players(batters, anchors=None):
    '''Players who would bat from more than one slot under these anchors.'''
    seen = {}
    for pid, slot in zip(batters, assign_slots(batters, anchors)):
        seen.setdefault(pid, set()).add(slot)
    return [pid for pid, s in seen.items() if len(s) > 1]


def suggest_skips(batters, max_skips=3):
    '''
    Find "a lineup slot was skipped before PA n" fixes that leave no player batting from two slots.
    Returns {'steps': [{'pa', 'before', 'after'}], 'anchors': {idx: slot}} or None when no fix of up to
    max_skips skips resolves every conflict (swaps / batting out of turn need the manual tools).
    '''
    anchors, steps = {}, []
    current = len(conflict_players(batters, anchors))
    while current and len(steps) < max_skips:
        base = assign_slots(batters, anchors)
        best = None
        for p in range(1, len(batters)):
            if p in anchors:
                continue
            trial = {**anchors, p: (base[p] + 1) % LINEUP_SIZE}
            c = len(conflict_players(batters, trial))
            if c < current and (best is None or c < best[0]):
                best = (c, p, trial)
        if best is None:
            break
        steps.append({'pa': best[1] + 1, 'before': current, 'after': best[0]})
        anchors, current = best[2], best[0]
    return {'steps': steps, 'anchors': anchors} if not current and steps else None


def team_rows(game, side):
    return game[game['Inning'].str.startswith(side)]


def team_pa(game, side):
    rows = team_rows(game, side)
    return rows[rows['PA Type'].isin(PA_TYPES)].reset_index(drop=True)


def derive_team_lineup(game, side, anchors=None):
    '''
    One team's lineup from the gamelog. Returns a dict:
      slots     {slot: [player ids who batted from that slot, in order of first PA]}
      sequence  [{n, inning, id, name, result, slot}] for every plate appearance
      conflicts player ids that bat from more than one slot
      no_pa     ids that appear in the log (steals) without a plate appearance
      warnings  informational strings
    '''
    rows = team_rows(game, side)
    pa = team_pa(game, side)
    batters = list(pa['Hitter ID'].astype(int))
    slot_of = assign_slots(batters, anchors)

    slots = {i: [] for i in range(LINEUP_SIZE)}
    for pid, slot in zip(batters, slot_of):
        if pid not in slots[slot]:
            slots[slot].append(pid)

    sequence = [{'n': i + 1, 'inning': r['Inning'], 'id': int(r['Hitter ID']), 'name': r['Hitter'],
                 'result': r['Exact Result'], 'slot': slot_of[i]} for i, (_, r) in enumerate(pa.iterrows())]
    appeared = set(rows['Hitter ID'].dropna().astype(int))
    warnings = []
    if len(pa) < LINEUP_SIZE:
        warnings.append(f'Only {len(pa)} plate appearances logged - slots after #{len(pa)} are unknown')
    return {'slots': slots, 'sequence': sequence, 'conflicts': conflict_players(batters, anchors),
            'no_pa': sorted(appeared - set(batters)), 'batters': batters, 'warnings': warnings}


def appearance_info(game):
    '''
    Log facts used for hints and the chronology warnings. Per side label: 'seen' {player id: (first half-inning, last
    half-inning)} over every row (PAs and steals), 'batters', 'pa' {id: [half-inning of each PA, in order]}, 'steal'
    {id: half-inning of the first steal attempt}; plus the last half-inning of the game.
    '''
    info = {}
    keyed = game.assign(_key=game['Inning'].map(R.half_key))
    keyed = keyed[keyed['_key'].notna()]
    for side, label in (('T', 'away'), ('B', 'home')):
        rows = keyed[keyed['Inning'].str.startswith(side)].dropna(subset=['Hitter ID'])
        seen = {}
        for pid, g in rows.groupby(rows['Hitter ID'].astype(int)):
            ordered = sorted(zip(g['_key'], g['Inning']))  # chronological: T1 < B1 < T2 ...
            seen[int(pid)] = (ordered[0][1], ordered[-1][1])
        pa = team_pa(game, side)
        pa_halves = {}
        for pid, inning in zip(pa['Hitter ID'].astype(int), pa['Inning']):  # log order is chronological
            pa_halves.setdefault(int(pid), []).append(inning)
        steals = team_rows(game, side)
        steals = steals[steals['PA Type'].isin(STEAL_TYPES)].dropna(subset=['Hitter ID'])
        steal_first = {}
        for pid, inning in zip(steals['Hitter ID'].astype(int), steals['Inning']):
            steal_first.setdefault(int(pid), inning)
        info[label] = {'seen': seen, 'batters': list(pa_halves), 'pa': pa_halves, 'steal': steal_first}
    info['last_key'] = max(keyed['_key']) if len(keyed) else None
    return info


# ---------------------------------------------------------------------------------------------------------
# Game payloads
# ---------------------------------------------------------------------------------------------------------

def suggest_position(pid, saved, league, game_key, fallback, starter):
    '''Most recent saved position for this player (nearest earlier game, else nearest later), else primary position.'''
    def pick(code):
        if starter:  # a slot's starter never starts as a pinch hitter / runner
            return next((c for c in code if c not in 'HR'), '')
        return code[:1]

    mine = saved[(saved['League'] == league) & (saved['Player ID'].astype(str) == str(pid))]
    if not mine.empty:
        keys = [(season_key(s), int(g)) for s, g in zip(mine['Season'], mine['Game ID'])]
        before = [(k, i) for i, k in enumerate(keys) if k < game_key]
        idx = max(before)[1] if before else min((k, i) for i, k in enumerate(keys))[1]
        code = pick(mine.iloc[idx]['Pos'])
        if code:
            return code, 'previous game'
    if fallback and pick(fallback):
        return pick(fallback), 'primary position'
    return '', ''


def build_game(league, season, game_id):
    df = load_gamelog(league, season)
    game = df[df['Game ID'] == game_id]
    if game.empty:
        raise KeyError('game not found')
    players = all_players()
    roster = {r['id']: r for r in roster_for(league, season, players)}
    saved = load_league(league)  # all seasons of the league: previous-position suggestions look back across seasons
    saved_game = saved[(saved['Season'] == str(season)) & (saved['Game ID'].astype(str) == str(game_id))]
    game_key = (season_key(season), game_id)
    batters_rows = game.dropna(subset=['Hitter ID'])  # LLR error-event rows (PA Type 32) have no batter
    # Names as they appear in this game's log (players get renamed; the log keeps the name they had at the time).
    pitchers_rows = game.dropna(subset=['Pitcher ID'])
    names_in_log = dict(zip(pitchers_rows['Pitcher ID'].astype(int), pitchers_rows['Pitcher']))
    names_in_log.update(zip(batters_rows['Hitter ID'].astype(int), batters_rows['Hitter']))
    info = appearance_info(game)

    def name_of(pid):
        return names_in_log.get(pid) or players.get(pid, {}).get('Name') or roster.get(pid, {}).get('name') or f'ID {pid}'

    def game_row_player(r, in_log):
        p = row_player(r, in_log)
        p['name'] = names_in_log.get(p['id'], p['name'])  # display only; the saved CSV is untouched until you save
        return p

    adj = [r for r in adjustment_rows(league, season) if r['game_id'] == int(game_id)]
    teams = {}
    for side, label in (('T', 'away'), ('B', 'home')):
        rows = team_rows(game, side)
        team = rows['Batter Team'].iloc[0] if len(rows) else ''
        d = derive_team_lineup(game, side)
        has_pa = set(d['batters'])
        entry_slots = []

        saved_team = saved_game[saved_game['Team'] == team]
        if not saved_team.empty:
            for slot in range(LINEUP_SIZE):
                part = saved_team[saved_team['Batting Slot'].astype(str) == str(slot + 1)].sort_values('Slot Order', key=lambda s: s.astype(int))
                entry_slots.append([game_row_player(r, int(r['Player ID']) in has_pa) for _, r in part.iterrows()])
        else:
            for slot in range(LINEUP_SIZE):
                lst = []
                for j, pid in enumerate(d['slots'][slot]):
                    pos, src = suggest_position(pid, saved, league, game_key, roster.get(pid, {}).get('pos', ''), starter=(j == 0))
                    lst.append({'id': pid, 'name': name_of(pid), 'pa': True, 'pos': pos, 'inn': [''] * len(pos), 'source': src})
                entry_slots.append(lst)

        sheet = {r['id']: r['notes'] for r in adj if r['team'] == team}
        seen = info[label]['seen']
        for lst in entry_slots:
            for p in lst:
                p['note'] = sheet.get(p['id'], '')
                p['seen'] = list(seen[p['id']]) if p['id'] in seen else None
                p['pa_inn'] = info[label]['pa'].get(p['id'], [])[:2]  # half-innings of the first two plate appearances
                p['steal_inn'] = info[label]['steal'].get(p['id'], '')

        in_entry = {p['id'] for lst in entry_slots for p in lst}
        unplaced = []
        for pid in sorted(set(d['no_pa']) | set(sheet)):
            if pid not in in_entry:
                pos, src = suggest_position(pid, saved, league, game_key, roster.get(pid, {}).get('pos', ''), starter=False)
                implied = note_position(sheet.get(pid, ''))
                if implied:
                    pos, src = implied, 'adjustment sheet note'
                unplaced.append({'id': pid, 'name': name_of(pid), 'pa': False, 'pos': pos, 'inn': [''] * len(pos), 'source': src,
                                 'note': sheet.get(pid, ''), 'from_sheet': pid in sheet,
                                 'seen': list(seen[pid]) if pid in seen else None,
                                 'pa_inn': info[label]['pa'].get(pid, [])[:2], 'steal_inn': info[label]['steal'].get(pid, '')})

        fix = suggest_skips(d['batters']) if d['conflicts'] and saved_team.empty else None
        teams[label] = {'team': team, 'slots': entry_slots, 'unplaced': unplaced, 'warnings': d['warnings'],
                        'sequence': d['sequence'], 'conflicts': d['conflicts'], 'anchors': {},
                        'skip_fix': ({'steps': fix['steps'], 'anchors': fix['anchors']} if fix else None)}

    played = {t['team'] for t in teams.values()}
    sheet_warnings = [f"Game-played sheet lists ID {r['id']} for {r['team']}, which didn't play in this game ({r['notes']})"
                      for r in adj if r['team'] not in played]
    away_runs = int(game[game['Inning'].str.startswith('T')]['Run'].sum())
    home_runs = int(game[game['Inning'].str.startswith('B')]['Run'].sum())
    return {'league': league, 'season': str(season), 'session': int(game['Session'].iloc[0]), 'game_id': int(game_id),
            'away_runs': away_runs, 'home_runs': home_runs, 'saved': not saved_game.empty,
            'irregular': bool((saved_game['Flags'] == 'irregular').any()) if not saved_game.empty else False,
            'thread': load_links(league).get((str(season).upper(), int(game_id))),
            'teams': teams, 'sheet_warnings': sheet_warnings,
            'roster': [{**r, 'name': names_in_log.get(r['id'], r['name'])} for r in roster.values()]}


def derive_for_api(league, season, game_id, side, anchors):
    '''Re-derive one team's slots for the given anchors (JSON keys arrive as strings).'''
    df = load_gamelog(league, season)
    game = df[df['Game ID'] == int(game_id)]
    d = derive_team_lineup(game, {'away': 'T', 'home': 'B'}[side], {int(k): int(v) for k, v in (anchors or {}).items()})
    return {'slots': {str(k): v for k, v in d['slots'].items()}, 'sequence': d['sequence'], 'conflicts': d['conflicts']}


def check_payload(payload):
    '''Rule check of a game payload, with the log-based facts for its game.'''
    df = load_gamelog(payload['league'], payload['season'])
    game = df[df['Game ID'] == int(payload['game_id'])]
    return R.check_lineup(payload, appearance_info(game))


def saved_status(league, season, saved_game, game):
    '''Rule status of a saved game: ('ok' | 'irregular' | 'review', [first few issues]).'''
    away_team = team_rows(game, 'T')['Batter Team'].iloc[0] if len(team_rows(game, 'T')) else None
    teams = {}
    for team, g in saved_game.groupby('Team'):
        label = 'away' if team == away_team else 'home'
        slots = []
        for slot in range(1, LINEUP_SIZE + 1):
            part = g[g['Batting Slot'].astype(str) == str(slot)].sort_values('Slot Order', key=lambda s: s.astype(int))
            slots.append([row_player(r, True) for _, r in part.iterrows()])
        teams[label] = {'team': team, 'slots': slots, 'unplaced': []}
    irregular = bool((saved_game['Flags'] == 'irregular').any())
    result = R.check_lineup({'teams': teams, 'irregular': irregular}, appearance_info(game))
    if result['errors']:
        return 'review', result['errors'][:6]
    return ('irregular' if irregular else 'ok'), []


_STATUS_CACHE = {}  # (league, season, game id) -> (signature, (status, issues)); in memory only, never written to disk


def list_games(league, season):
    df = load_gamelog(league, season)
    saved_season = load_season(league, season)
    links = load_links(league)
    log_path = GAMELOGS / f'{league}_raw_gamelog_S{season}.csv'
    log_sig = (log_path.stat().st_mtime_ns, log_path.stat().st_size)
    by_game = {k: v for k, v in saved_season.groupby(saved_season['Game ID'].astype(str))}
    games = []
    for gid, g in df.groupby('Game ID', sort=True):
        away = g[g['Inning'].str.startswith('T')]['Batter Team']
        home = g[g['Inning'].str.startswith('B')]['Batter Team']
        mine = by_game.get(str(int(gid)), saved_season.iloc[0:0])
        if mine.empty:
            status, issues = 'unsaved', []
        else:
            # Re-validate a saved game only when its saved rows or the gamelog changed (validation costs ~50 ms per game).
            sig = (log_sig, int(pd.util.hash_pandas_object(mine, index=False).sum()))
            key = (league, str(season), int(gid))
            hit = _STATUS_CACHE.get(key)
            if hit and hit[0] == sig:
                status, issues = hit[1]
            else:
                status, issues = saved_status(league, season, mine, g)
                _STATUS_CACHE[key] = (sig, (status, issues))
        games.append({'game_id': int(gid), 'session': int(g['Session'].iloc[0]),
                      'away': away.iloc[0] if len(away) else '?', 'home': home.iloc[0] if len(home) else '?',
                      'saved': not mine.empty, 'status': status, 'issues': issues,
                      'has_thread': (str(season).upper(), int(gid)) in links})
    return games


# ---------------------------------------------------------------------------------------------------------
# Saving (never loses data: backup first, other games verified unchanged before the file is replaced)
# ---------------------------------------------------------------------------------------------------------

def backup_lineups(path):
    '''Copy one season file into its own backup folder before it is replaced; keep the newest BACKUPS_KEPT.'''
    if not path.exists():
        return
    folder = BACKUP_DIR / path.stem
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, folder / f"game_lineups_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.csv")
    for old in sorted(folder.glob('game_lineups_*.csv'))[:-BACKUPS_KEPT]:
        old.unlink()


_SAVE_LOCK = threading.Lock()  # the server is threaded; saves must not interleave on the same temp file


def save_game(payload):
    '''Returns a list of blocking errors (empty on success). Nothing is written when there are errors.'''
    with _SAVE_LOCK:
        return _save_game(payload)


def _save_game(payload):
    result = check_payload(payload)
    if result['errors']:
        return result['errors']

    irregular = 'irregular' if payload.get('irregular') else ''
    new_rows = []
    for side in ('away', 'home'):
        t = payload['teams'][side]
        for i, slot in enumerate(t['slots']):
            for order, p in enumerate(slot, start=1):
                code = R.norm_code(p['pos'])
                inn = [str(x or '').strip().upper() for x in (p.get('inn') or [])]
                inn = (inn + [''] * len(code))[:len(code)]
                if order == 1:
                    inn[0] = ''
                new_rows.append({'League': payload['league'], 'Season': payload['season'], 'Session': payload['session'],
                                 'Game ID': payload['game_id'], 'Team': t['team'], 'Batting Slot': i + 1, 'Slot Order': order,
                                 'Player ID': p['id'], 'Name': p['name'], 'Pos': code, 'Innings': format_innings(inn),
                                 'Flags': irregular})

    path = lineup_path(payload['league'], payload['season'])
    saved = load_saved(path)
    same = saved['Game ID'].astype(str) == str(payload['game_id'])
    kept = saved[~same].to_dict('records')
    rows = kept + [{k: str(v) for k, v in r.items()} for r in new_rows]
    rows.sort(key=lambda r: (str(r['League']), season_key(r['Season']), int(r['Game ID']), str(r['Team']),
                             int(r['Batting Slot']), int(r['Slot Order'])))

    LINEUPS_DIR.mkdir(exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)

    # Safety net: every other game must read back exactly as it was before this save.
    after = load_saved(tmp)
    after_other = after[after['Game ID'].astype(str) != str(payload['game_id'])]
    key = ['League', 'Season', 'Game ID', 'Team', 'Batting Slot', 'Slot Order', 'Player ID']
    before_other = saved[~same].sort_values(key).reset_index(drop=True)
    after_other = after_other.sort_values(key).reset_index(drop=True)
    # Compare row contents, not frame dtypes: an empty frame (first game of a season) differs in dtype from an empty read-back.
    if before_other.to_dict('records') != after_other.to_dict('records'):
        tmp.unlink()
        detail = (f'{path.name}: {len(before_other)} other rows before, {len(after_other)} after; '
                  f'dtypes equal: {list(before_other.dtypes) == list(after_other.dtypes)}')
        if len(before_other) == len(after_other):
            diff = (before_other != after_other).any()
            detail += f'; differing columns: {list(diff[diff].index)}'
        print('SAFETY CHECK FAILED -', detail)
        return ['Safety check failed: saving would have changed other games, so nothing was written. (' + detail + ')']

    backup_lineups(path)
    os.replace(tmp, path)
    return []


def json_safe(obj):
    '''Replace NaN (pandas missing values) with None: browsers reject NaN in JSON.'''
    if isinstance(obj, float) and obj != obj:
        return None
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return obj


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype='application/json', status=200):
        data = body if isinstance(body, bytes) else json.dumps(json_safe(body), allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == '/':
                self._send((HERE / 'index.html').read_bytes(), 'text/html; charset=utf-8')
            elif url.path == '/api/leagues':
                self._send({'leagues': list_gamelogs(), 'pos_names': POS_NAMES})
            elif url.path == '/api/games':
                self._send(list_games(q['league'], q['season']))
            elif url.path == '/api/refresh_links':
                errs = [e for e in (refresh_links(), refresh_adjustments()) if e]
                self._send({'error_message': '; '.join(errs)})
            elif url.path == '/api/sheet_problems':
                self._send(sheet_problems(q['league'], q['season']))
            elif url.path == '/api/game':
                self._send(build_game(q['league'], q['season'], int(q['game_id'])))
            else:
                self._send({'error': 'not found'}, status=404)
        except Exception as e:  # surface the error in the UI rather than a blank page
            self._send({'error': f'{type(e).__name__}: {e}'}, status=500)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if path == '/api/save':
                errors = save_game(body)
                self._send({'ok': not errors, 'errors': errors})
            elif path == '/api/check':
                self._send(check_payload(body))
            elif path == '/api/derive':
                self._send(derive_for_api(body['league'], body['season'], body['game_id'], body['side'], body.get('anchors')))
            else:
                self._send({'error': 'not found'}, status=404)
        except Exception as e:
            self._send({'error': f'{type(e).__name__}: {e}'}, status=500)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8777
    print(f'Lineup entry running at http://127.0.0.1:{port}  (Ctrl+C to stop)')
    print(f'Saving to {LINEUPS_DIR}  (one file per league-season; backups of every previous version go to {BACKUP_DIR})')
    for what, fn in (('Reddit links', refresh_links), ('game-played adjustments', refresh_adjustments)):
        err = fn()
        print(f'{what} refreshed' if not err else f'Could not refresh {what} ({err}); using the cached copy if any')
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()
