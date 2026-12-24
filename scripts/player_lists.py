'''
Per-session player lists (name, batting/pitching type, pitching bonus, handedness for every player in a session).

The lists are Google Sheets linked from one index sheet (columns Season, Session, Player List Link). Names and
types can change during a season, so anything that needs a player's name or type at a given time should use the
list for that session. The lists are valid for both MLR and MiLR.
'''
import csv
import io
import re
import urllib.request

INDEX = '1AkveuEwMjYSwbkHYhgC2K1NvsBz7arT8AfzuWlJzQ-g'
INDEX_GID = '1309380435'
REGULAR_SESSIONS = 16  # every MLR regular season is 16 sessions; the MLR playoff sessions follow (17-20)


def fetch(sheet_id, gid):
    '''Text of one sheet tab as CSV. Raises on any download problem.'''
    url = f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}'
    with urllib.request.urlopen(url) as r:
        return r.read().decode('utf-8', errors='replace')


def index_rows(sheet=INDEX, gid=INDEX_GID):
    m = re.search(r'/d/([^/]+)', sheet)
    return list(csv.DictReader(io.StringIO(fetch(m.group(1) if m else sheet, gid))))


def list_link(row):
    '''(sheet id, gid) of an index row, or None if the session has no link yet.'''
    link = row['Player List Link'].strip()
    sid, gid = re.search(r'/d/([^/]+)', link), re.search(r'gid=(\d+)', link)
    return (sid.group(1), gid.group(1)) if sid and gid else None


def read_list(sheet_id, gid):
    '''{Player ID: row dict}'''
    return {p['Player ID']: p for p in csv.DictReader(io.StringIO(fetch(sheet_id, gid)))}


def session_lists(season, sessions=None, rows=None, league='MLR'):
    '''
    {session: {Player ID: row}} for a season of one index League (MLR lists also serve MiLR; FCB has its own). `sessions` limits which are downloaded; sessions with no link are
    left out. A download that fails raises (no partial results).
    '''
    out = {}
    for r in rows if rows is not None else index_rows():
        if r.get('League', 'MLR').strip().upper() != league.upper() or int(r['Season']) != int(season) or (sessions is not None and int(r['Session']) not in sessions):
            continue
        link = list_link(r)
        if link:
            out[int(r['Session'])] = read_list(*link)
    return out
