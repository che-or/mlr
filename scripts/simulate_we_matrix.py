import argparse
import random

import pandas as pd

from extra_inning_we import _load_pa_pool, INFIELD_IN_SHARE
from simulate_runners import _simulate_runners

OBC_CODES = {(0, 0, 0): 0, (1, 0, 0): 1, (0, 1, 0): 2, (0, 0, 1): 3, (1, 1, 0): 4, (1, 0, 1): 5, (0, 1, 1): 6, (1, 1, 1): 7}
DIFF_COLUMNS = list(range(-10, 11))
MIN_SAMPLE = 100 # cells with fewer plate appearances are written as SS


def _simulate_games(n_games, seed = 7, regulation_innings = 6):
    '''
    Function for simulating n_games complete games between two identical average teams and tallying, for every
    (inning bucket, top/bot, obc, outs, score diff) state reached, how often the batting team went on to win.
    Plate appearances come from the real (Diff, Result) pool of MLR S9-S13 (see extra_inning_we._load_pa_pool),
    with infield-in swings used about half the time with a runner on 3rd and <2 outs. Extra innings have no
    automatic runner. Innings past the 6th share one bucket (7), like the real matrix.

    Output: dict {(inning_bucket, top_bot, obc, outs, diff): [plate appearances, batting team wins]}
    '''

    rng = random.Random(seed)
    pool, infield_pool = _load_pa_pool()
    stats = {}
    for _ in range(n_games):
        score = [0, 0] # [away, home]
        records = []
        winner = None
        inning = 1
        while winner is None and inning <= 40:
            for top_bot in (1, 2):
                batting = top_bot - 1
                runners = [None] * 3
                outs = 0
                while outs < 3:
                    obc = OBC_CODES[tuple(1 if r else 0 for r in runners)]
                    records.append(((inning, top_bot, obc, outs, score[batting] - score[1 - batting]), batting))
                    pa_type, source = 1, pool
                    if runners[2] and outs < 2 and rng.random() < INFIELD_IN_SHARE:
                        pa_type, source = 2, infield_pool
                    result, diff = source[rng.randrange(len(source))]
                    play = _simulate_runners(runners, outs, result, diff, 13, pa_type, 'h', 9)
                    outs += play['outs']
                    score[batting] += len(play['runs'])
                    runners = play['runners']
                    if top_bot == 2 and inning >= regulation_innings and score[1] > score[0]:
                        winner = 1 # walk-off
                        break
                if winner is not None:
                    break
                if top_bot == 1 and inning >= regulation_innings and score[1] > score[0]:
                    winner = 1 # home already ahead, bottom not played
                    break
            if winner is None and inning >= regulation_innings and score[0] != score[1]:
                winner = 0 if score[0] > score[1] else 1
            inning += 1
        if winner is None:
            continue
        for (inn, top_bot, obc, outs, diff), batting in records:
            key = (min(inn, 7), top_bot, obc, outs, max(-10, min(10, diff)))
            cell = stats.setdefault(key, [0, 0])
            cell[0] += 1
            cell[1] += batting == winner
    return stats


def _write_matrix(stats, path, counts_path):
    '''Function for writing the tallies as a WE matrix csv (win probabilities, same layout as the real matrix) plus a counts csv.'''

    prob_rows, count_rows = [], []
    for inning in range(1, 8):
        for top_bot in (1, 2):
            for obc in range(8):
                for outs in range(3):
                    p = {'Inning': inning, 'Top/Bot': top_bot, 'OBC': obc, 'Outs': outs}
                    c = dict(p)
                    for d in DIFF_COLUMNS:
                        n, w = stats.get((inning, top_bot, obc, outs, d), [0, 0])
                        p[str(d)] = f'{100 * w / n:.2f}%' if n >= MIN_SAMPLE else 'SS'
                        c[str(d)] = n
                    prob_rows.append(p)
                    count_rows.append(c)
    pd.DataFrame(prob_rows).to_csv(path, index = False)
    pd.DataFrame(count_rows).to_csv(counts_path, index = False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description = 'Build a win expectancy matrix by simulating full games.')
    parser.add_argument('--games', type = int, default = 200000)
    parser.add_argument('--seed', type = int, default = 7)
    args = parser.parse_args()
    stats = _simulate_games(args.games, args.seed)
    _write_matrix(stats, '../data/we_matrices/we_matrix_6inn_simulated.csv', '../data/we_matrices/we_matrix_6inn_simulated_counts.csv')
    print('PAs simulated:', sum(v[0] for v in stats.values()))
