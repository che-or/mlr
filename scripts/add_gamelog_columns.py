'''
Write a copy of a raw gamelog with pitcher/batter type, hand, position and batting order columns added
(pilot: MLR / MLR playoffs). The raw gamelog in data/raw_gamelogs is only read, never changed; the copy goes to
data/enriched_gamelogs/ under the same file name.

New columns, appended after the sheet's own: Pitcher Type, Pitcher Hand, Pitcher Hand Bonus, Batter Type,
Batter Hand, Position, Batting Order.

  - Names and types come from the per-session player lists (player_lists.py), looked up by Player ID for each row's
    own session, so a player who was renamed or retyped mid-season is right in every row. The Hitter and Pitcher
    name columns are corrected to that session's name; every correction is printed.
  - Position (1-9 fielding positions, 10 DH, 11 PH, 12 PR) and Batting Order (1-9) are for the batter / runner of
    each row and come from the saved lineup in data/game_lineups/{league}_S{season}.csv.
  - MLR and MLR playoffs only: a player whose primary position in the list is P gets Batter Type P, and a player
    whose primary position is neither P nor PH gets Pitcher Type POS when pitching, with a blank Pitcher Hand Bonus (PH keeps real types). Other
    leagues keep the list's types as they are.
  - All leagues: a player is a pinch hitter (Position 11) for one plate appearance per game only. A later plate
    appearance gets the position he moves to next in the lineup (10, DH, if he replaced the DH and never took the
    field). Steal rows are not plate appearances, so they keep
    whatever position he holds at that point (11 until he takes the field).
  - A blank type (or a player missing from the session's list) is filled from the next session's list in which the
    player has that type; every fill is printed and saved to {league}_S{season}_type_backfills.csv.
  - Everything that needs a look is also saved in data/enriched_gamelogs/enriched_gamelog_issues.csv (players
    missing from a list, types that stay blank, lineup rows that could not be matched, ...) and, for pinch hitters,
    pinch_hitter_issues.csv.
  - Rows that cannot be matched to a lineup row get blank Position / Batting Order and are listed.

Rerunnable: the output is rebuilt from the raw gamelog each time. Run from the scripts/ directory:

    python add_gamelog_columns.py --league mlr_playoff --season 12 [--dry-run]
'''
import argparse
import functools
import re
import sys
from pathlib import Path

import csv

import pandas as pd

from generate_box_scores import _split_assignments, _row_start, _PA_TYPES, _LINEUP_SIZE
from player_lists import REGULAR_SESSIONS, session_lists

_SCRIPT_DIR = Path(__file__).resolve().parent
_DATA = _SCRIPT_DIR.parent / 'data'
sys.path.append(str(_SCRIPT_DIR / 'lineup_entry'))
from lineup_rules import norm_code, half_key  # noqa: E402

NEW_COLS = ['Pitcher Type', 'Pitcher Hand', 'Pitcher Hand Bonus', 'Batter Type', 'Batter Hand', 'Position', 'Batting Order']
HAND = {'Left': 'L', 'Right': 'R'}
# MLR (and its playoffs) only: pitchers (primary position P) are batting type P and every other player except a
# pinch hitter (PH) who pitches is pitching type POS. Pinch hitters keep their real types, and in other leagues
# every player keeps the types in the session list.
PITCHER_RULE_LEAGUES = {'mlr', 'mlr_playoff'}
# Name decisions from reviewing names_to_review.csv (spelling, capitalization and space differences between a gamelog
# name and the player list name): these players keep the name in the original raw gamelog; the list's name is not
# applied. Only APPLY_NAME players (season type sheet runs, where names are otherwise never changed) get the list name.
# Differences that are a different name altogether are still corrected from the per-session lists.
KEEP_RAW_NAME = {('mlr', '9', '2785'), ('milr', '7', '770'), ('milr', '9', '2499'), ('milr', '9', '2785'), ('milr', '7', '2619'), ('milr', '7', '2647'), ('mlr', '7', '2629'), ('fcb', '11', '3112'), ('fcb', '11', '3081'), ('mlr', '9', '149'), ('milr', '9', '149'), ('fcb', '10', '3058'), ('milr', '8A', '2547'), ('mlr', '10', '3018'), ('mlr_playoff', '7', '2262'), ('mlr', '9', '2875'), ('fcb', '13', '3423'), ('fcb', '11', '2982'), ('fcb', '11', '3093'), ('mlr', '11', '59'), ('mlr', '8', '2547'), ('milr', '9', '2875'), ('fcb', '11', '3141'), ('mlr', '7', '770')}
APPLY_NAME = {('llr', '1', '180')}
POS_NUMBER = {**{str(n): n for n in range(1, 10)}, 'D': 10, 'H': 11, 'R': 12}


def _base_season(season):
    '''8 for a season label like 8, '8', '8A' or '8B' (MiLR S8 was played in two halves).'''
    return int(re.sub(r'\D', '', str(season)))


def _mlr_session_dates(season):
    '''{date: list session} of the MLR calendar, from session_dates.csv (playoff sessions follow the regular season).'''
    dates = pd.read_csv(_DATA / 'session_dates.csv', dtype=str)
    out = {}
    for name, offset in (('MLR', 0), ('MLR_Playoff', REGULAR_SESSIONS)):
        rows = dates[(dates['League'] == name) & (dates['Season'] == str(_base_season(season)))]
        out.update({pd.to_datetime(d, format='%m/%d/%y'): int(n) + offset for d, n in zip(rows['Date'], rows['Session'])})
    return out


@functools.lru_cache(maxsize=None)
def _list_session(league, season, session):
    '''
    Which per-session player list applies to a gamelog Session. MLR sessions are the list sessions and the MLR
    playoffs follow the regular season (17-20). MiLR plays on the MLR calendar, so a MiLR (or MiLR playoff) session
    uses the list of the MLR (or MLR playoff) session played on the same date, or, when MiLR played on a day MLR
    did not, the latest MLR session before it. `season` may be a label such as '8A'.
    '''
    if league == 'mlr':
        return session
    if league == 'mlr_playoff':
        return REGULAR_SESSIONS + session
    if league == 'fcb':  # FCB has its own lists, one per gamelog session
        return session
    if league in ('milr', 'milr_playoff'):
        dates = pd.read_csv(_DATA / 'session_dates.csv', dtype=str)
        name = 'MiLR' if league == 'milr' else 'MiLR_Playoff'
        row = dates[(dates['League'] == name) & (dates['Season'] == str(season).upper()) & (dates['Session'] == str(session))]
        if row.empty:
            raise SystemExit(f'{league} S{season} session {session}: not in session_dates.csv')
        day = pd.to_datetime(row['Date'].iloc[0], format='%m/%d/%y')
        earlier = {d: n for d, n in _mlr_session_dates(season).items() if d <= day}
        if not earlier:
            raise SystemExit(f'{league} S{season} session {session} ({row["Date"].iloc[0]}): no MLR session on or before that date')
        return earlier[max(earlier)]
    raise SystemExit(f'{league}: no mapping from gamelog session to player list session (mlr, mlr_playoff, milr, milr_playoff)')


def _position_at(lineup_row, at):
    '''Position number a lineup row's player held in half-inning `at` (a half_key).'''
    code, tokens = norm_code(lineup_row['Pos']), lineup_row['Innings'].split()
    held = 0
    for k in range(len(code)):
        start = half_key(tokens[k]) if k < len(tokens) and half_key(tokens[k]) else (0, 0)
        if start <= at:
            held = k
    return POS_NUMBER[code[held]]


def add_columns(league, season, dry_run=False, season_types=False):
    log_path = _DATA / 'raw_gamelogs' / f'{league}_raw_gamelog_S{season}.csv'
    raw = log_path.read_bytes()
    ends_with_newline = raw.endswith(b'\n')
    log = pd.read_csv(log_path, dtype=str, keep_default_na=False)
    log = log.drop(columns=[c for c in NEW_COLS if c in log.columns])  # in case the sheet already has them
    original = log.copy()

    num = log.copy()  # numeric view for the lineup logic; `log` keeps the sheet's text exactly
    for c in ['Hitter ID', 'Pitcher ID', 'PA Type', 'Game ID', 'Session']:
        num[c] = pd.to_numeric(num[c], errors='coerce')

    # ---- names, types and hands from the per-session lists
    sessions = sorted(num['Session'].dropna().astype(int).unique())
    if season_types:
        # only the end-of-season type sheet exists: one list (key 0) for every session; names are never overwritten
        tp = _DATA / 'raw_player_types' / f'{league}_raw_player_type_S{season}.csv'
        with open(tp, encoding='utf-8', errors='replace', newline='') as f:
            all_lists = {0: {p['Player ID']: p for p in csv.DictReader(f)}}
        list_of = lambda lg, se, s: 0
    else:
        all_lists = session_lists(_base_season(season), league='FCB' if league == 'fcb' else 'MLR')  # every session, since a blank type is filled from a later session's list
        list_of = _list_session
    for s in sessions:
        if list_of(league, season, s) not in all_lists:
            raise SystemExit(f'no player list for session {list_of(league, season, s)} (gamelog session {s})')

    # last resort for a blank type: the end-of-season type sheet, when there is one
    sheet_path = _DATA / 'raw_player_types' / f'{league}_raw_player_type_S{season}.csv'
    season_sheet = {}
    if not season_types and sheet_path.exists():
        with open(sheet_path, encoding='utf-8', errors='replace', newline='') as f:
            season_sheet = {p['Player ID']: p for p in csv.DictReader(f)}

    def later_with_type(pid, list_session, type_col):
        '''(session, list row) of the next session's list in which the player has this type, else (None, None).'''
        for s2 in sorted(all_lists):
            q = all_lists[s2].get(pid)
            if s2 > list_session and q and q[type_col].strip():
                return s2, q
        q = season_sheet.get(pid)
        if q and q[type_col].strip():
            return 'season type sheet', q
        return None, None

    corrections, not_listed, backfills, still_blank = {}, {}, {}, {}
    rule = league in PITCHER_RULE_LEAGUES
    overrides = {'Batter Type P': [0, 0], 'Pitcher Type POS': [0, 0]}  # [rows set, rows where the list differed]
    unknown_primary = {}
    for role, name_col, id_col, type_col in [('Pitcher', 'Pitcher', 'Pitcher ID', 'Pitching Type'),
                                             ('Batter', 'Hitter', 'Hitter ID', 'Batting Type')]:
        types, hands, bonus = [], [], []
        for i, r in log.iterrows():
            ls = list_of(league, season, int(r['Session']))
            p = all_lists[ls].get(r[id_col])
            q_session, q = (None, None)
            if p is None or not p[type_col].strip():
                q_session, q = later_with_type(r[id_col], ls, type_col)
            ref = p or q  # the list row to take primary position and handedness from
            if ref is None:
                types.append(''), hands.append(''), bonus.append('')
                if r[id_col] != '':
                    k = (role, int(r['Session']), r[id_col], r[name_col])
                    not_listed[k] = not_listed.get(k, 0) + 1
                continue
            primary = ref['Primary Position'].strip()
            used = p  # the list row the type and bonus come from
            if rule and not primary:
                k = (role, int(r['Session']), r[id_col], ref['Name'])
                unknown_primary[k] = unknown_primary.get(k, 0) + 1
            if rule and role == 'Batter' and primary == 'P':
                overrides['Batter Type P'][0] += 1
                overrides['Batter Type P'][1] += (p[type_col] if p else '') != 'P'
                kind = 'P'
            elif rule and role == 'Pitcher' and primary and primary not in ('P', 'PH'):
                overrides['Pitcher Type POS'][0] += 1
                overrides['Pitcher Type POS'][1] += (p[type_col] if p else '') != 'POS'
                kind = 'POS'
            else:
                kind = p[type_col] if p else ''
                if not kind.strip() and q:
                    used, kind = q, q[type_col]
                    key = (role, int(r['Session']), r[id_col], (p or q)['Name'], q_session, kind,
                           q['Pitching Bonus'] if role == 'Pitcher' else '')
                    backfills[key] = backfills.get(key, 0) + 1
                elif not kind.strip() and r[id_col] != '':
                    k = (role, int(r['Session']), r[id_col], ref['Name'])
                    still_blank[k] = still_blank.get(k, 0) + 1
            types.append(kind)
            hand = (p or q)['Handedness'] if (p or q)['Handedness'] else ref['Handedness']
            if not hand and r[id_col] in season_sheet:
                hand = season_sheet[r[id_col]]['Handedness']
            hands.append(HAND.get(hand, ''))
            bonus.append(used['Pitching Bonus'] if used and role == 'Pitcher' and kind != 'POS' else '')  # POS pitchers never have a bonus
            if p is not None and p['Name'] != r[name_col]:
                skipped = '\ufffd' in p['Name']
                key = (int(r['Session']), r[id_col], r[name_col], p['Name'])
                ident = (league, str(season), str(r[id_col]))
                keep = ident in KEEP_RAW_NAME or (season_types and ident not in APPLY_NAME)
                what = ('NOT APPLIED (reviewed; raw name kept)' if ident in KEEP_RAW_NAME else 'NOT APPLIED (season type sheet; names kept)') if keep else ('SKIPPED (garbled in the list)' if skipped else 'corrected')
                corrections.setdefault(key, [what, 0])[1] += 1
                if not skipped and not keep:
                    log.at[i, name_col] = p['Name']
        log[f'{role} Type'] = types
        log[f'{role} Hand'] = hands
        if role == 'Pitcher':
            log['Pitcher Hand Bonus'] = bonus

    for c in ('Hitter', 'Pitcher'):  # no leading/trailing spaces in names
        log[c] = log[c].str.strip()

    # ---- position and batting order from the lineup
    lineup_path = _DATA / 'game_lineups' / f'{league}_S{season}.csv'
    lineup = pd.read_csv(lineup_path, dtype={'Pos': str, 'Innings': str})
    lineup[['Pos', 'Innings']] = lineup[['Pos', 'Innings']].fillna('')
    position, order, unmatched, slot_mismatch, warnings = {}, {}, [], [], []
    warn_rows = []
    ph_moved, ph_as_dh, ph_stuck = 0, 0, []
    ph_issues = []  # lineup problems to fix by hand: a pinch hitter who bats again with no position after PH
    for game_id, game in num.groupby('Game ID'):
        lg = lineup[(lineup['Game ID'] == game_id)]
        if lg.empty:
            unmatched += [(game_id, i, 'game has no saved lineup') for i in game.index]
            continue
        _, assigned, w = _split_assignments(game, lg)
        warnings += [f'game {int(game_id)}: {x}' for x in w]
        warn_rows += [(int(game_id), x) for x in w]
        for team, team_log in game.groupby('Batter Team'):
            rows, n = lg[lg['Team'] == team], 0
            pa_done = set()  # lineup rows whose first plate appearance has happened
            for i, play in team_log.iterrows():
                is_pa = play['PA Type'] in _PA_TYPES and pd.notna(play['Hitter ID'])
                expected = n % _LINEUP_SIZE + 1 if is_pa else None
                n += is_pa
                if pd.isna(play['Hitter ID']):
                    continue
                pid = int(play['Hitter ID'])
                if i in assigned:
                    row = lineup.loc[assigned[i]]
                else:
                    mine = rows[rows['Player ID'] == pid]
                    if mine.empty:
                        unmatched.append((game_id, i, f'player {pid} not in the {team} lineup'))
                        continue
                    row = mine.iloc[0]
                pos_no = _position_at(row, half_key(play['Inning']))
                code = norm_code(row['Pos'])
                if code[0] == 'H' and is_pa and row.name not in pa_done:
                    # his first plate appearance is the pinch hit, even if his next position already started in the
                    # same half (a pinch hitter who bats around and hits again, e.g. H4 with T6 T6)
                    pos_no = POS_NUMBER['H']
                if code[0] == 'H' and is_pa and row.name in pa_done:
                    # a player pinch hits for one plate appearance only; a later plate appearance is under the
                    # position he moves to (steals are not plate appearances and stay as they are)
                    prev = rows[(rows['Batting Slot'] == row['Batting Slot'])
                                & (rows['Slot Order'] == row['Slot Order'] - 1)]
                    replaced = prev.iloc[0] if len(prev) else None
                    if len(code) > 1:
                        # only worth a look when his next position had not started yet, so the plate appearance
                        # could have been read either way (still PH or already in the field)
                        still_ph = pos_no == POS_NUMBER['H']
                        ph_moved += still_ph
                        pos_no = POS_NUMBER[code[1]]
                        if still_ph:
                            ph_issues.append([league, season, int(play['Session']), int(game_id), team, pid, row['Name'],
                                              row['Pos'], row['Innings'], play['Inning'], play['Old Result'],
                                              replaced['Name'] if replaced is not None else '',
                                              replaced['Pos'] if replaced is not None else '',
                                              f'Second plate appearance while still a pinch hitter; used his next lineup position ({code[1]}). Check the lineup',
                                              pos_no])
                    else:
                        # no position after pinch hitting: he stays in the batting slot of the player he replaced,
                        # which is only clear when that player was the DH
                        issue = ('Lineup has no position after PH; replaced the DH so Position 10 was used'
                                 if replaced is not None and _position_at(replaced, half_key(play['Inning'])) == POS_NUMBER['D']
                                 else 'Lineup has no position after PH and the replaced player was not the DH; Position left blank')
                        if issue.endswith('was used'):
                            pos_no, ph_as_dh = POS_NUMBER['D'], ph_as_dh + 1
                        else:
                            ph_stuck.append((int(game_id), team, play['Inning'], pid))
                            pos_no = ''
                        ph_issues.append([league, season, int(play['Session']), int(game_id), team, pid, row['Name'],
                                          row['Pos'], row['Innings'], play['Inning'], play['Old Result'],
                                          replaced['Name'] if replaced is not None else '',
                                          replaced['Pos'] if replaced is not None else '', issue, pos_no])
                if is_pa:
                    pa_done.add(row.name)
                position[i], order[i] = pos_no, int(row['Batting Slot'])
                if is_pa and expected != order[i]:
                    slot_mismatch.append((int(game_id), team, play['Inning'], pid, expected, order[i]))
    log['Position'] = [position.get(i, '') for i in log.index]
    log['Batting Order'] = [order.get(i, '') for i in log.index]

    # ---- report
    print(f'{league} S{season}: {len(log)} rows, sessions {sessions} -> player lists {[list_of(league, season, s) for s in sessions] if not season_types else 'end-of-season type sheet'}')
    print(f'  position / batting order filled: {len(position)}; unmatched: {len(unmatched)}')
    for u in unmatched[:20]:
        print(f'    unmatched game {u[0]} row {u[1]}: {u[2]}')
    print(f'  later plate appearances moved off PH: {ph_moved}')
    print(f'  later plate appearances by a pinch hitter who replaced the DH (Position 10): {ph_as_dh}')
    for g_, t_, inn, pid in ph_stuck:
        print(f'    game {g_} {t_} {inn} player {pid}: pinch hitter for a second plate appearance but the lineup has no other position and he did not replace the DH (Position left blank)')
    if rule:
        print(f'  batting type set to P for pitchers: {overrides["Batter Type P"][0]} rows ({overrides["Batter Type P"][1]} differed from the list)')
        print(f'  pitching type set to POS for position players: {overrides["Pitcher Type POS"][0]} rows ({overrides["Pitcher Type POS"][1]} differed from the list)')
        if unknown_primary:
            print(f'  no primary position in the list (types left as listed): {sum(unknown_primary.values())} rows')
    print(f'  PA-count-mod-9 vs lineup batting slot disagreements: {len(slot_mismatch)}')
    for m in slot_mismatch[:20]:
        print(f'    game {m[0]} {m[1]} {m[2]} player {m[3]}: PA count says {m[4]}, lineup says {m[5]}')
    for w in warnings:
        print('  warning:', w)
    print(f'  name differences vs the session lists: {len(corrections)}')
    for (s, pid, old, new), (what, n) in sorted(corrections.items(), key=lambda kv: (kv[0][0], int(kv[0][1])))[:(25 if season_types else None)]:
        print(f'    session {s}: {old!r} -> {new!r} ({what}, {n} cells)')
    print(f'  blank types filled from a later session: {sum(backfills.values())} cells')
    for (role, sess, pid, name, src, kind, bon), n in sorted(backfills.items(), key=lambda kv: (kv[0][0], kv[0][1], int(kv[0][2]))):
        print(f'    {role} session {sess}: {name} ({pid}) -> {kind}{"/" + bon if bon else ""} from session {src} ({n} rows)')
    if still_blank:
        print(f'  blank types with no later session that has one: {sum(still_blank.values())} rows')
    if not_listed:
        print(f'  players not in their session list (name kept, types blank): {sum(not_listed.values())} rows')
    changed = [c for c in original.columns if not original[c].equals(log[c])]
    print(f'  existing columns changed: {changed or "none"}')

    if dry_run:
        print('  dry run: nothing written')
        return
    out_path = _DATA / 'enriched_gamelogs' / log_path.name
    out_path.parent.mkdir(exist_ok=True)
    text = log.to_csv(index=False, lineterminator='\n')
    if not ends_with_newline:
        text = text.rstrip('\n')
    out_path.write_bytes(text.encode('utf-8'))
    print(f'  wrote {out_path}')
    corr_path = out_path.with_name(f'{league}_S{season}_name_corrections.csv')
    pd.DataFrame([[league, season, s, pid, old, new, what, n]
                  for (s, pid, old, new), (what, n) in sorted(corrections.items(), key=lambda kv: (kv[0][0], int(kv[0][1])))],
                 columns=['League', 'Season', 'Session', 'Player ID', 'Gamelog Name', 'List Name', 'Action', 'Cells']
                 ).to_csv(corr_path, index=False, encoding='utf-8')
    print(f'  wrote {corr_path} ({len(corrections)} rows)')
    # one log of everything that needs a look, for every league and season (this run replaces only its own rows)
    issue_rows = []
    for (role, sess, pid, name), n in not_listed.items():
        issue_rows.append([sess, '', pid, name, role, 'Player not in the session list',
                           'Name kept as in the gamelog; types and hands left blank unless a later session had them', n])
    for (role, sess, pid, name), n in still_blank.items():
        issue_rows.append([sess, '', pid, name, role, 'Blank type, no later session in the season has one', 'Type left blank', n])
    for (role, sess, pid, name), n in unknown_primary.items():
        issue_rows.append([sess, '', pid, name, role, 'No primary position in the session list',
                           'The P / POS rules could not be applied; types left as listed', n])
    for (s_, pid, old, new), (what, n) in corrections.items():
        if what.startswith('SKIPPED'):
            issue_rows.append([s_, '', pid, old, '', 'Name not corrected: garbled in the list', f'List name {new!r}', n])
    for gid, i, why in unmatched:
        issue_rows.append([log.at[i, 'Session'], int(gid), log.at[i, 'Hitter ID'], log.at[i, 'Hitter'], 'Batter',
                           'No lineup row for this gamelog row', f'{why}; Position and Batting Order left blank (row index {i})', 1])
    for gid, team, inn, pid, expected, got in slot_mismatch:
        sess = num.loc[(num['Game ID'] == gid) & (num['Hitter ID'] == pid), 'Session'].iloc[0]
        issue_rows.append([int(sess), gid, pid, '', 'Batter', 'Batting order: PA count and lineup slot disagree',
                           f'{team} {inn}: PA count says {expected}, lineup says {got}; the lineup slot was used', 1])
    for gid, text in warn_rows:
        sess = num.loc[num['Game ID'] == gid, 'Session'].iloc[0]
        issue_rows.append([int(sess), gid, '', '', '', 'Lineup assignment warning', text, 1])
    ic = ['League', 'Season', 'Session', 'Game ID', 'Player ID', 'Name', 'Role', 'Category', 'Detail', 'Rows']
    all_issues = pd.DataFrame([[league, season] + r for r in issue_rows], columns=ic).astype(str)
    all_path = out_path.with_name('enriched_gamelog_issues.csv')
    if all_path.exists():
        old = pd.read_csv(all_path, dtype=str, keep_default_na=False)
        all_issues = pd.concat([old[~((old['League'] == league) & (old['Season'] == str(season)))], all_issues], ignore_index=True)
    all_issues['_s'] = pd.to_numeric(all_issues['Session'], errors='coerce')
    all_issues.sort_values(['League', 'Season', 'Category', '_s', 'Player ID'], kind='stable').drop(columns='_s').to_csv(
        all_path, index=False, encoding='utf-8')
    print(f'  other issues logged: {len(issue_rows)} (all leagues/seasons in {all_path.name})')

    ph_path = out_path.with_name('pinch_hitter_issues.csv')
    cols = ['League', 'Season', 'Session', 'Game ID', 'Team', 'Player ID', 'Pinch Hitter', 'Lineup Pos', 'Lineup Innings',
            'Inning Of Second PA', 'Result', 'Replaced Player', 'Replaced Pos', 'Issue', 'Position Used']
    issues = pd.DataFrame(ph_issues, columns=cols)
    if ph_path.exists():  # one log for every league and season; this run replaces only its own rows
        old = pd.read_csv(ph_path, dtype=str, keep_default_na=False)
        old = old[~((old['League'] == league) & (old['Season'] == str(season)))]
        issues = pd.concat([old, issues.astype(str)], ignore_index=True)
    issues['_s'], issues['_g'] = pd.to_numeric(issues['Session']), pd.to_numeric(issues['Game ID'])
    issues.sort_values(['League', 'Season', '_s', '_g']).drop(columns=['_s', '_g']).to_csv(ph_path, index=False, encoding='utf-8')
    print(f'  pinch hitter lineup issues: {len(ph_issues)} (all leagues/seasons in {ph_path.name})')
    bf_path = out_path.with_name(f'{league}_S{season}_type_backfills.csv')
    pd.DataFrame([[league, season, sess, pid, name, role, src, kind, bon, n]
                  for (role, sess, pid, name, src, kind, bon), n in sorted(backfills.items(), key=lambda kv: (kv[0][1], int(kv[0][2]), kv[0][0]))],
                 columns=['League', 'Season', 'Session', 'Player ID', 'Name', 'Role', 'Filled From Session', 'Type', 'Pitching Bonus', 'Rows']
                 ).to_csv(bf_path, index=False, encoding='utf-8')
    print(f'  wrote {bf_path} ({len(backfills)} rows)')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--league', required=True)
    ap.add_argument('--season', required=True, help='season number, or a half such as 8A / 8B')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--season-types', action='store_true', help='use data/raw_player_types (end-of-season) for every session; names are not changed')
    a = ap.parse_args()
    add_columns(a.league.lower(), a.season.upper().lstrip('S'), a.dry_run, a.season_types)
