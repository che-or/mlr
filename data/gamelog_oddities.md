# Known gamelog oddities

Things in the *current* gamelogs that don't match what a simulation would produce, and that are known and should stay as they are. Anything that was fixed, any script convention and any data format note does not belong here. Row numbers are sheet rows (header = row 1), checked against the gamelogs on 2026-12-05.

If a future audit flags one of these, it is expected. Do not "fix" it.

## 1. Play oddities (do not change the log)

`Outs` and `OBC` are the state before the play, and the log records the game state the way the umpire called it.

Each state in the two comparison columns is the state after the play, written as outs · `OBC` · runs scored on the play. "Simulation expects" is what `scripts/simulate_runners.py` produces from the logged play and its before-state. "Log shows" is what the next row of the gamelog has. The diagrams show the same state: filled bases are runners, filled red circles are outs. `OBC` codes: 0 empty, 1 1st, 2 2nd, 3 3rd, 4 1st and 2nd, 5 1st and 3rd, 6 2nd and 3rd, 7 loaded.

| Type | League / season | Game | Row(s) | Half | What it looks like | Simulation expects (after the play) | Log shows (after the play) | Why |
|---|---|---|---|---|---|---|---|---|
| Umpire error | ECO S1 | 4 | 160 | B3 | The half ends after only 2 outs | <img src="oddities_img/o1_b0.svg" height="40" alt="1 out, OBC 0"> 1 out · OBC 0 · 0 runs | <img src="oddities_img/o2_b0.svg" height="40" alt="2 out, OBC 0"> 2 outs · OBC 0 · 0 runs | Only 2 outs were recorded. `Outs` is set to 2 on row 161 so the last play makes the 3rd out, so the outs jump from 0 to 2 across rows 160–161 |
| Umpire error | ECO S1 | 4 | 843 | T2 | A runner holds with no second out on a ground out | <img src="oddities_img/o2_b0.svg" height="40" alt="2 out, OBC 0"> 2 outs · OBC 0 · 0 runs (double play) | <img src="oddities_img/o1_b1.svg" height="40" alt="1 out, OBC 1"> 1 out · OBC 1 · 0 runs | Umpire's call |
| Umpire error | ECO S1 | 11 | 457 | B1 | The bases are loaded after a 2-out single instead of a run scoring | <img src="oddities_img/o2_b5.svg" height="40" alt="2 out, OBC 5"> 2 outs · OBC 5 · 1 run | <img src="oddities_img/o2_b7.svg" height="40" alt="2 out, OBC 7"> 2 outs · OBC 7 · 0 runs | Umpire's call |
| Umpire error | MiLR S3 | 9 | 317 | T3 | An LGO with a runner on 1st leaves one out and a runner still on 1st | <img src="oddities_img/o3_b0.svg" height="40" alt="3 out, OBC 0"> Half ends (3 outs, double play) | <img src="oddities_img/o2_b1.svg" height="40" alt="2 out, OBC 1"> 2 outs · OBC 1 · 0 runs | A double play should have happened and the umpire left the runner on 1st |
| Umpire error | MiLR S3 | 31 | 1351 | T1 | An inning-ending double play in a situation that is not a double play | <img src="oddities_img/o2_b2.svg" height="40" alt="2 out, OBC 2"> 2 outs · OBC 2 · 1 run | <img src="oddities_img/o3_b0.svg" height="40" alt="3 out, OBC 0"> Half ends (3 outs) · 0 runs | Umpire's call |
| Umpire error | MiLR S3 | 38 | 1716 | T4 | An infield-in ground out with runners on 1st and 3rd leaves the runner on 1st instead of moving him to 2nd | <img src="oddities_img/o1_b6.svg" height="40" alt="1 out, OBC 6"> 1 out · OBC 6 · 0 runs | <img src="oddities_img/o1_b5.svg" height="40" alt="1 out, OBC 5"> 1 out · OBC 5 · 0 runs | Umpire's call. Rows 1717–1719 follow from the log's state, so they match the simulation |
| Umpire error | MiLR S6 | 130 | 6442 | T2 | Three outs are reached but the half continues | <img src="oddities_img/o1_b0.svg" height="40" alt="1 out, OBC 0"> 1 out · OBC 0 · 0 runs | <img src="oddities_img/o0_b0.svg" height="40" alt="0 out, OBC 0"> 0 outs · OBC 0 · 0 runs | The 3rd out was not counted. `Outs` on rows 6443–6444 is lowered to the umpire's count (0, 0, 1, 2), so row 6442's RGO shows no out |
| Umpire error | MiLR S6 | 130 | 6448 | B2 | `Outs` goes 0, 1, 2 across a FO, a 1B and a FO, so the 1B seems to add an out | <img src="oddities_img/o1_b1.svg" height="40" alt="1 out, OBC 1"> 1 out · OBC 1 · 0 runs | <img src="oddities_img/o2_b1.svg" height="40" alt="2 out, OBC 1"> 2 outs · OBC 1 · 0 runs | The umpire skipped an out. The log already shows his call |
| Pre-standardization rules | MLR S1 | 6 | 267 | T2 | A runner on 2nd scores on a single with 1 out | <img src="oddities_img/o1_b5.svg" height="40" alt="1 out, OBC 5"> 1 out · OBC 5 · 0 runs | <img src="oddities_img/o1_b1.svg" height="40" alt="1 out, OBC 1"> 1 out · OBC 1 · 1 run | First session of fake baseball, before the rules were standardized |
| Pre-standardization rules | MLR S1 | 6 | 307 | B7 | A walk-off single with a runner on 2nd and 0 outs scores the runner | <img src="oddities_img/o0_b5.svg" height="40" alt="0 out, OBC 5"> 0 outs · OBC 5 · 0 runs, game continues tied 1–1 | The runner on 2nd scores and the game ends | First session of fake baseball, before the rules were standardized |
| Pre-standardization rules | MLR S1 | 6 | 296 | B5 | With 2 outs, a double with a runner on 1st: the runner stops at 3rd instead of scoring | <img src="oddities_img/o2_b2.svg" height="40" alt="2 out, OBC 2"> 2 outs · OBC 2 · 1 run | <img src="oddities_img/o2_b6.svg" height="40" alt="2 out, OBC 6"> 2 outs · OBC 6 · 0 runs | Before the rules were standardized |
| Pre-standardization rules | MLR S1 | 8 | 399 | B5 | With 2 outs, a double with a runner on 1st: the runner stops at 3rd instead of scoring | <img src="oddities_img/o2_b2.svg" height="40" alt="2 out, OBC 2"> 2 outs · OBC 2 · 1 run | <img src="oddities_img/o2_b6.svg" height="40" alt="2 out, OBC 6"> 2 outs · OBC 6 · 0 runs | Before the rules were standardized |
| Pre-standardization rules | MLR S1 | 10 | 511 | T5 | With 2 outs, a double with runners on 1st and 3rd: only 1 run scores and the runner from 1st stops at 3rd | <img src="oddities_img/o2_b2.svg" height="40" alt="2 out, OBC 2"> 2 outs · OBC 2 · 2 runs | <img src="oddities_img/o2_b6.svg" height="40" alt="2 out, OBC 6"> 2 outs · OBC 6 · 1 run | Before the rules were standardized |
| Pre-standardization rules | MLR S1 | 12 | 602 | T5 | With 2 outs, a single with runners on 1st and 2nd: no run scores and the bases fill up | <img src="oddities_img/o2_b5.svg" height="40" alt="2 out, OBC 5"> 2 outs · OBC 5 · 1 run | <img src="oddities_img/o2_b7.svg" height="40" alt="2 out, OBC 7"> 2 outs · OBC 7 · 0 runs | Before the rules were standardized |
| Pre-standardization rules | MLR S1 | 11 | 527 | T1 | A max-diff LGO is scored as a double play, not a triple play | <img src="oddities_img/o3_b0.svg" height="40" alt="3 out, OBC 0"> Half ends (3 outs, triple play) | <img src="oddities_img/o2_b3.svg" height="40" alt="2 out, OBC 3"> 2 outs · OBC 3 · 0 runs (double play) | Session 2, before the league had triple plays |

## 2. Missing swing, pitch or diff (data lost, not fixable)

These real plate appearances have a blank `Swing`, `Pitch` or `Diff`. The data is lost, so they stay blank. Auto K, Auto BB, IBB, steal and LLR error rows are blank by design and are not listed.

| League / season | Rows (game, half) | Missing | Notes |
|---|---|---|---|
| ECO S1 | 8 (g1, B1), 69 (g2, B3) | `Pitch` | |
| ECO S1 | 30 (g1, T3), 50 (g1, T5), 660 (g15, T6) | `Pitch`, `Diff` | |
| ECO S1 | 375 (g9, B1) | `Swing` | |
| FCB S3 | 108 (g5, T2) | `Pitch` | |
| FCB S8 | 789 (g16, B3) | `Pitch`, `Diff` | |
| GIB S2 | 64 (g2, T4), 671 (g19, B2), 1019 (g29, B2) | `Pitch`, `Diff` | |
| GIB S3 | 591 (g17, T3) | `Pitch`, `Diff` | |
| MiLR S2 | 3, 4, 18, 19, 40, 41 (game 1, T1/T3/T6) | `Swing` | |
| MLR Playoffs S6 | 31 (g1, B3) | `Pitch`, `Diff` | |
| NPR S1 | 512 (g11, B1) | `Pitch` | |
| NPR S1 | 786 (g16, B3) | `Pitch`, `Diff` | |
| WBC S1 | 999 (g20, B2) | `Pitch`, `Diff` | |
