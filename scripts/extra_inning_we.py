import glob
import os
import random

import pandas as pd

from simulate_runners import _simulate_runners

RUN_DIST_PATH = '../data/we_matrices/extra_inning_sim_run_dist.csv'
MAX_RUNS = 12 # runs scored in the rest of a simulated half-inning are capped (12 means 12+)
GHOST_STARTS = (2, 6, 7) # OBC an extra inning can start with: one, two or three automatic runners
SIM_SEASON = 13 # season/lineout logic used when simulating plays
SIM_LINEOUT_SEASON = 9
SIM_SOURCE_FILES = [f'../data/raw_gamelogs/mlr_raw_gamelog_S{s}.csv' for s in (9, 10, 11, 12, 13)]
INFIELD_IN_SHARE = 0.5 # share of plate appearances with a runner on 3rd and <2 outs taken with the infield in (0.44-0.55 in the data)
RESULT_TYPES = ['K', 'FO', '1B', 'LGO', 'RGO', 'PO', 'BB', '2B', 'HR', '3B']


def _obc_to_runners(obc):
    '''Function for converting an OBC code into a [1st, 2nd, 3rd] list of placeholder runners / None.'''

    return [
        'r' if obc in (1, 4, 5, 7) else None,
        'r' if obc in (2, 4, 6, 7) else None,
        'r' if obc in (3, 5, 6, 7) else None,
    ]


def _load_pa_pool(files = SIM_SOURCE_FILES):
    '''
    Function for loading the pool of real plate appearances to draw (Diff, Exact Result) pairs from. Only ordinary
    swings (PA Type 1) with a recorded Diff are used, so the pool carries the league's real diff distribution and the
    real chance of each result at each diff. Steals, bunts, intentional walks and automatic outcomes are left out.

    Infield-in swings (PA Type 2) go in a separate pool; they are drawn instead of an ordinary swing about half the time
    when there is a runner on 3rd and fewer than 2 outs.

    Output: (normal pool, infield-in pool), each a list of (result, diff) tuples
    '''

    pool = []
    infield_pool = []
    for path in files:
        df = pd.read_csv(path, usecols = ['PA Type', 'Exact Result', 'Diff'])
        df = df[df['Diff'].notna() & df['Exact Result'].isin(RESULT_TYPES)]
        normal = df[df['PA Type'] == 1]
        infield = df[df['PA Type'] == 2]
        pool.extend(zip(normal['Exact Result'], normal['Diff'].astype(int)))
        infield_pool.extend(zip(infield['Exact Result'], infield['Diff'].astype(int)))
    return pool, infield_pool


def _simulate_half(start_obc, start_outs, pools, rng):
    '''Function for simulating the rest of one half-inning from a starting state. Output: runs scored.'''

    pool, infield_pool = pools
    runners = _obc_to_runners(start_obc)
    outs = start_outs
    runs = 0
    while outs < 3:
        pa_type = 1
        source = pool
        if runners[2] and outs < 2 and rng.random() < INFIELD_IN_SHARE:
            pa_type = 2
            source = infield_pool
        result, diff = source[rng.randrange(len(source))]
        play = _simulate_runners(runners, outs, result, diff, SIM_SEASON, pa_type, 'h', SIM_LINEOUT_SEASON)
        runs += len(play['runs'])
        outs += play['outs']
        runners = play['runners']
    return runs


def _simulate_run_dist(n = 10000, seed = 1, out_path = RUN_DIST_PATH):
    '''
    Function for simulating n half-innings from every (obc, outs) state and recording the distribution of runs
    scored through the end of the half-inning. Plate appearances are drawn from the real (Diff, Result) pool.

    Output: dataframe [obc, outs, runs, n, p], also written to out_path
    '''

    pools = _load_pa_pool()
    rng = random.Random(seed)
    rows = []
    for obc in range(8):
        for outs in range(3):
            counts = {}
            for _ in range(n):
                r = min(_simulate_half(obc, outs, pools, rng), MAX_RUNS)
                counts[r] = counts.get(r, 0) + 1
            for r, c in sorted(counts.items()):
                rows.append((obc, outs, r, c, c / n))
    dist = pd.DataFrame(rows, columns = ['obc', 'outs', 'runs', 'n', 'p'])
    dist.to_csv(out_path, index = False)
    return dist


def _load_run_dist(path = RUN_DIST_PATH):
    '''Function for loading the simulated run distribution. Output: dict {(obc, outs): {runs: probability}}'''

    dist = pd.read_csv(path)
    out = {}
    for row in dist.itertuples():
        out.setdefault((row.obc, row.outs), {})[row.runs] = row.p
    return out


def _build_ghost_tables(run_dist):
    '''
    Function for building win probabilities for the halves of extra innings that start with automatic runners.
    Both teams bat the same way, so a tied inning start is exactly 50% for the top team by symmetry; the values
    below come straight from the simulated run distribution so that holds exactly.

    Bottom half, home team behind by dh (dh >= 0) from state s: wins if it scores more than dh in the rest of the
    half, and a tie sends the game to another identical inning (50%):  P(R_s > dh) + 0.5 * P(R_s = dh).
    Top half, away team ahead by d from state s, with the inning started from start_obc:  sum over k of
    P(R_s = k) * (1 - W_bottom(start_obc, 0 outs, d + k)).

    Output: {'bottom': {(obc, outs): {dh: wp}}, 'top': {start_obc: {(obc, outs): {d: wp}}}} for -10..10
    '''

    def bottom_wp(pk, dh):
        if dh < 0:
            return 1.0 # already ahead
        return sum(p for r, p in pk.items() if r > dh) + 0.5 * pk.get(dh, 0)

    bottom = {state: {-dh: bottom_wp(pk, dh) for dh in range(-10, 11)} for state, pk in run_dist.items()}
    # bottom is indexed by the batting team's score diff (home - away) = -dh

    top = {}
    for start_obc in GHOST_STARTS:
        pk0 = run_dist[(start_obc, 0)]
        top[start_obc] = {}
        for state, pk in run_dist.items():
            table = {}
            for d in range(-10, 11):
                table[d] = sum(p * (1 - bottom_wp(pk0, d + r)) for r, p in pk.items())
            top[start_obc][state] = table
    return {'bottom': bottom, 'top': top}


def _ghost_lookup(tables, top_bot, start_obc, obc, outs, diff):
    '''Function for looking up a ghost-inning win probability for the batting team (diff = batting minus fielding score, clamped to +/-10).'''

    diff = max(-10, min(10, diff))
    if top_bot == 1:
        return tables['top'][start_obc][(obc, outs)][diff]
    return tables['bottom'][(obc, outs)][diff]
