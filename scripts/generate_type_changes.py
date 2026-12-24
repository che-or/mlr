"""Log player name / batting type / pitching type / pitching bonus changes.

Reads the index sheet of per-session player lists (Season, Session, Player List Link),
diffs each session against the previous one by Player ID, and writes
data/player_type_changes.csv.

Changes first seen in a playoff session (session > last regular session) are labelled
'Playoffs' if the player appeared in that MLR playoff session's gamelog (as hitter or
pitcher), otherwise 'Offseason'.

Usage: python scripts/generate_type_changes.py [SHEET_URL_OR_ID]
"""
import csv, sys
from pathlib import Path

from player_lists import REGULAR_SESSIONS, fetch, index_rows, list_link, read_list

DATA = Path(__file__).resolve().parent.parent / 'data'
FIELDS = ['Name', 'Batting Type', 'Pitching Type', 'Pitching Bonus']


def regular_max(season):
    return REGULAR_SESSIONS


def playoff_players(season):
    """{playoff session: set of player ids who played}"""
    out = {}
    p = DATA / 'raw_gamelogs' / f'mlr_playoff_raw_gamelog_S{season}.csv'
    if not p.exists():
        return out
    with open(p, encoding='utf-8', errors='replace') as f:
        for r in csv.DictReader(f):
            out.setdefault(int(r['Session']), set()).update([r['Hitter ID'], r['Pitcher ID']])
    return out


def main():
    rows = index_rows(sys.argv[1]) if len(sys.argv) > 1 else index_rows()
    rows = [r for r in rows if r.get('League', 'MLR').strip().upper() == 'MLR']  # FCB lists are separate
    seasons = sorted({int(r['Season']) for r in rows})
    log = []
    for season in seasons:
        lists = {}
        for r in rows:
            if int(r['Season']) != season:
                continue
            link = list_link(r)
            if not link:
                continue  # session not set up yet (e.g. in-progress season)
            try:
                lists[int(r['Session'])] = read_list(*link)
            except Exception as e:
                print(f'S{season} session {r["Session"]}: could not fetch ({e}); skipped')
        reg_max, po = regular_max(season), playoff_players(season)
        ss = sorted(lists)
        for a, b in zip(ss, ss[1:]):
            if b != a + 1:
                print(f'S{season}: session {a+1} missing; changes shown under session {b}')
            for pid, new in lists[b].items():
                old = lists[a].get(pid)
                if not old:
                    continue
                for fld in FIELDS:
                    if old[fld] != new[fld]:
                        if b <= reg_max:
                            period = 'Regular season'
                        elif pid in po.get(b - reg_max, set()):
                            period = 'Playoffs'
                        else:
                            period = 'Offseason'
                        log.append([season, b, period, pid, new['Name'], fld, old[fld], new[fld]])
    order = {'Regular season': 0, 'Playoffs': 1, 'Offseason': 2}
    log.sort(key=lambda x: (x[0], x[1], order[x[2]], x[4], x[5]))
    with open(DATA / 'player_type_changes.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['Season', 'Session', 'Period', 'Player ID', 'Name', 'Field', 'Old', 'New'])
        w.writerows(log)
    print(f'wrote {len(log)} changes')


main()
