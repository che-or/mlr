'''
Pure lineup rules for the lineup-entry app (no file or network access, so they are easy to test).

A player's positions are a code string with one character per position held, in order:
    D DH (0 is accepted as an alias), 1 P, 2 C, 3 1B, 4 2B, 5 3B, 6 SS, 7 LF, 8 CF, 9 RF, H pinch hitter, R pinch runner
and an inning list with one entry per position character: the half-inning (T# top, B# bottom) in which the
player moved into that position. A slot's starter has no inning for the first position (the game began there);
every substitute needs one for all of their positions. e.g. pos 'H47', inn ['T6', 'B6', 'T8'].
'''
import re

POS_NAMES = {'D': 'DH', '1': 'P', '2': 'C', '3': '1B', '4': '2B', '5': '3B', '6': 'SS', '7': 'LF', '8': 'CF',
             '9': 'RF', 'H': 'PH', 'R': 'PR'}
FIELD_POSITIONS = '23456789'  # held by exactly one slot in every defensive half-inning, plus a pitcher (1) or the DH
FIELDING = '123456789'  # positions played in the field (the DH, D, is not)
LINEUP_SIZE = 9


def norm_code(value):
    '''Upper-case a position code, drop spaces, and turn the 0 alias into D.'''
    return re.sub(r'\s+', '', str(value)).upper().replace('0', 'D')


def half_key(label):
    '''(inning, 0 for top / 1 for bottom) so T12 < B12 < T13; None if the label is not T# / B#.'''
    m = re.fullmatch(r'([TB])([1-9]\d*)', label or '')
    return (int(m.group(2)), 0 if m.group(1) == 'T' else 1) if m else None


def _name(c):
    return POS_NAMES.get(c, c)


def batting_half(side):
    '''The half-inning letter in which a team bats: the away team in the top (T), the home team in the bottom (B).'''
    return {'away': 'T', 'home': 'B'}.get(side)


def timing_issues(player, starter, side):
    '''
    When each kind of change can happen: a pinch hitter / runner enters while his team is batting and a fielding
    position (1-9) begins while his team is in the field. The DH (D) is not tied to either half. A pinch hitter who
    bats again in the half he entered is a fielder from then on (e.g. H4 with T6 T6), so these are waived by the
    override, unlike the structural problems from player_issues.
    '''
    bat = batting_half(side)
    code = norm_code(player.get('pos', ''))
    if not bat or not code:
        return []
    inn = [str(x or '').strip().upper() for x in (player.get('inn') or [])]
    inn += [''] * (len(code) - len(inn))
    issues = []
    for k, c in enumerate(code):
        label = inn[k]
        if (k == 0 and starter) or not half_key(label):
            continue
        if c in 'HR' and label[0] != bat:
            issues.append(f"{_name(c)} must enter while the team is batting ({bat}#), not {label}")
        elif c in FIELDING and label[0] == bat:
            other = 'B' if bat == 'T' else 'T'
            issues.append(f"a change to {_name(c)} must happen while the team is in the field ({other}#), not {label}")
    return issues


def player_issues(player, starter, side=None):
    '''
    Blocking problems with one player's own position / inning entries. With `side` ('away' / 'home') it also
    includes the timing problems from timing_issues (check_lineup leaves those out so the override can waive them).
    '''
    code = norm_code(player.get('pos', ''))
    if not code:
        return ['no position entered']
    issues = []
    bad = sorted({c for c in code if c not in POS_NAMES})
    if bad:
        issues.append(f"invalid position character(s) {''.join(bad)} (use 2-9, 1, D or 0, H, R)")
    if any(c in 'HR' for c in code[1:]):
        issues.append('H and R can only be a first position')
    if any(a == b for a, b in zip(code, code[1:])):
        issues.append('the same position twice in a row')

    inn = [str(x or '').strip().upper() for x in (player.get('inn') or [])]
    inn += [''] * (len(code) - len(inn))
    last = None
    for k, c in enumerate(code):
        label = inn[k]
        if k == 0 and starter:
            if label:
                issues.append("a starter's first position takes no inning")
            continue
        if not label:
            issues.append(f'needs an inning for {_name(c)}')
            continue
        key = half_key(label)
        if key is None:
            issues.append(f"invalid inning '{label}' (use T# or B#)")
            continue
        if last is not None and key < last:
            issues.append(f'{label} is earlier than the previous change')
        last = key
    return issues + (timing_issues(player, starter, side) if side else [])


def start_issues(first_codes):
    '''Nobody starts the game as a pinch hitter / runner (everything else about the lineup is checked per defensive inning).'''
    return [f"slot {slot} starts as a pinch {'hitter' if c == 'H' else 'runner'}"
            for slot, c in enumerate(first_codes, start=1) if c in 'HR']


def _span(halves, letter):
    '''[1, 2, 3, 5] becomes B1-B3, B5'''
    runs = []
    for n in halves:
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ', '.join(f'{letter}{a}' if a == b else f'{letter}{a}-{letter}{b}' for a, b in runs)


def coverage_issues(slots, side, last_key=None):
    '''
    Every defensive half-inning of the team (away: the bottoms, home: the tops, up to the last half of the game) needs
    2-9 each held by exactly one slot, and the ninth slot a pitcher (1) or the DH. A pinch hitter / runner who has not
    been given a position yet counts as the DH. Each slot's position in a half is its latest step entered at or before it.
    Returns [(problem, defensive innings it lasted)] in order of first appearance.
    '''
    letter, w = ('B', 1) if side == 'away' else ('T', 0)
    timelines, latest = [], (1, w)
    for slot in slots:
        steps = []
        for j, p in enumerate(slot):
            code = norm_code(p.get('pos', ''))
            inn = [str(x or '').strip().upper() for x in (p.get('inn') or [])] + [''] * len(code)
            for k, c in enumerate(code):
                key = (0, 0) if (j == 0 and k == 0) else half_key(inn[k])
                if key:
                    steps.append((key, c))
                    latest = max(latest, key)
        timelines.append(steps)
    end = last_key or latest
    halves = [n for n in range(1, end[0] + 1) if (n, w) <= end] or [1]

    problems = {}
    for n in halves:
        cur = []
        for steps in timelines:
            now = None
            for key, c in steps:
                if key <= (n, w):
                    now = c
            cur.append(now)
        for c in FIELD_POSITIONS:
            where = [i + 1 for i, x in enumerate(cur) if x == c]
            if not where:
                problems.setdefault(f'missing {_name(c)} ({c})', []).append(n)
            elif len(where) > 1:
                problems.setdefault(f"{_name(c)} in slots {' and '.join(map(str, where))}", []).append(n)
    return [(m, _span(ns, letter)) for m, ns in problems.items()]


def check_lineup(payload, info=None):
    '''
    Check a game payload ({'irregular': bool, 'teams': {label: {'team', 'slots': [[player, ...] x9], 'unplaced': [...]}}}).
    `info` optionally carries log facts per team label: {'seen': {pid: (first_half, last_half)}, 'batters': [pid, ...]}
    plus 'last_key' for the whole game; it drives the log-based warnings.

    Returns {'errors': [...], 'warnings': [...]}. Lineup-validity problems (start / end lineup) are demoted to warnings when
    the game is marked irregular (the override checkbox): start / end lineup problems and re-entries. Everything else, including an inning past the end of the game, always blocks.
    '''
    irregular = bool(payload.get('irregular'))
    errors, warnings = [], []
    info = info or {}
    last_key = info.get('last_key')

    for label, t in payload['teams'].items():
        tag = t.get('team') or label
        tinfo = info.get(label) or {}
        seen = tinfo.get('seen') or {}
        slots = t['slots']

        if len(slots) != LINEUP_SIZE:
            errors.append(f'{tag}: the batting order must have {LINEUP_SIZE} slots')
            continue
        if t.get('unplaced'):
            errors.append(f"{tag}: {', '.join(p['name'] for p in t['unplaced'])} still need a batting slot")

        placed = {}
        for i, slot in enumerate(slots, start=1):
            if not slot:
                errors.append(f'{tag}: batting slot {i} is empty')
            for j, p in enumerate(slot):
                placed.setdefault(p['id'], []).append(i)
                if j and slot[j - 1]['id'] == p['id']:
                    errors.append(f"{tag}: slot {i} {p['name']} is listed twice in a row (merge the entries, or put the replacement between them)")
        # a player who leaves and comes back (same slot or another) is allowed only as an override, like the lineup rules
        reentries = []
        for pid, where in placed.items():
            if len(where) > 1:
                name = next(p['name'] for slot in slots for p in slot if p['id'] == pid)
                reentries.append(f"{tag}: re-entry - {name} has {len(where)} entries (slot{'s' if len(set(where)) > 1 else ''} {' and '.join(map(str, where))})")
        missing = [pid for pid in (tinfo.get('batters') or []) if pid not in placed]
        if missing:
            errors.append(f'{tag}: {len(missing)} batter(s) from the log are not in the lineup')

        for i, slot in enumerate(slots, start=1):
            for j, p in enumerate(slot):
                for msg in player_issues(p, starter=(j == 0)):
                    errors.append(f"{tag}: slot {i} {p['name']} - {msg}")

        lineup_problems = list(reentries)
        for i, slot in enumerate(slots, start=1):
            for j, p in enumerate(slot):
                lineup_problems += [f"{tag}: slot {i} {p['name']} - {msg}" for msg in timing_issues(p, j == 0, label)]
        if all(slots) and not any(player_issues(p, j == 0) for slot in slots for j, p in enumerate(slot)):
            first = [norm_code(slot[0]['pos'])[0] for slot in slots]
            lineup_problems += [f'{tag}: start - {m}' for m in start_issues(first)]
            lineup_problems += [f'{tag}: defensive coverage - {m} (defense in {span})'
                                for m, span in coverage_issues(slots, label, last_key)]
        if irregular:
            warnings += [f'(override) {m}' for m in lineup_problems]
        else:
            errors += lineup_problems

        # log-based chronology checks (warnings: the log is the best evidence, not the last word)
        for i, slot in enumerate(slots, start=1):
            prev_end = None
            for j, p in enumerate(slot):
                inn = [str(x or '').strip().upper() for x in (p.get('inn') or [])]
                keys = [half_key(x) for x in inn if half_key(x)]
                s = seen.get(p['id'])
                if any(q['id'] == p['id'] for k, q in enumerate(slot) if k != j):
                    s = None  # a player with several entries: the log range spans all of them, so it says nothing per entry
                if j > 0 and keys:
                    if prev_end is not None and keys[0] < prev_end:
                        warnings.append(f"{tag}: slot {i} {p['name']} enters before the previous player's last change")
                    if s and half_key(s[0]) and keys[0] > half_key(s[0]):
                        warnings.append(f"{tag}: {p['name']} enters in {inn[0]} but is first in the log in {s[0]}")
                if last_key and keys and max(keys) > last_key:
                    errors.append(f"{tag}: {p['name']} has an inning after the end of the game ({max(inn, key=lambda x: half_key(x) or (0, 0))} is past the last logged inning)")
                prev_end = max(keys) if keys else prev_end
                if j < len(slot) - 1 and s and half_key(s[1]) and slot[j + 1].get('inn'):
                    nxt = half_key(str(slot[j + 1]['inn'][0] or '').upper())
                    if nxt and nxt < half_key(s[1]):
                        warnings.append(f"{tag}: {p['name']} appears in {s[1]} but {slot[j + 1]['name']} entered earlier")
    return {'errors': errors, 'warnings': warnings}
