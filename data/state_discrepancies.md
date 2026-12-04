# Gamelog audit: outs, bases, scores, RBI, results, bunts

Run 2026-11-30 against fresh downloads of all 67 gamelog sheets. Nothing in the sheets or the repo gamelogs was changed.

- **Row** is the sheet row number. **Outs** and **OBC** are the state *before* the play.
- OBC: 0 empty, 1 = 1st, 2 = 2nd, 3 = 3rd, 4 = 1st+2nd, 5 = 1st+3rd, 6 = 2nd+3rd, 7 = loaded.
- Method: each row's outs, bases and result should predict the next row. The expectation comes from
  `scripts/simulate_runners.py`, which uses MLR rules for every league.
- The last play of a game can't be checked this way, since nothing follows it.
- **Half** is the half-inning of the row (T = top, B = bottom); a range of rows lists each half it touches.
- Any season edited from this file (or from `run_discrepancies.md`) will probably need its WPA recalculated, on top of the normal re-download and recalculation.
- A suggested fix is an inference from the surrounding rows. Check it against the game thread.

## 1. Bunts

All six are `BUNT SAC` rows that should be `BUNT GO` (both `Exact Result` and `Old Result`).

| Done | League / season | Game | Half | Row | Why |
|---|---|---|---|---|---|
| [x] | MLR S9 | 42 | B4 | 2258 | Bases empty |
| [x] | MLR S10 | 26 | T3 | 1345 | Runner on 3rd did not advance |
| [x] | MiLR S4 | 96 | T4 | 4956 | Bases empty |
| [x] | MiLR S4 | 100 | B2 | 5168 | 2nd and 3rd, neither runner advanced |
| [x] | MiLR S5 | 95 | T4 | 4829 | 2 outs; it ends the inning |
| [x] | MiLR S7 | 86 | B5 | 4209 | Bases empty |

The other 200 bunt rows are consistent with the rows around them.

## 2. MLR S1-6

### 2a. Clear fixes

| Done | Season | Game | Row(s) | Half | Fix | Evidence |
|---|---|---|---|---|---|---|
| [x] | S1 | 20 | 973 | B2 | `OBC` 0 -> 2 | Strikeout cannot remove the runner on 2nd |
| [x] | S1 | 32 | 1617 | B5 | `OBC` 1 -> 0 | Follows a double play with only a runner on 1st |
| [x] | S2 | 4 | 194 | T6 | `OBC` 1 -> 0 | Follows a fly out with bases empty |
| [x] | S2 | 6 | 299, 300 | T6 | `OBC` 0 -> 1 | Auto K cannot remove the runner on 1st |
| [x] | S3 | 13 | 599 | B5 | `OBC` 0 -> 3 | The single drives in a run |
| [x] | S3 | 43 | 2024 | B7 | `OBC` 5 -> 2 | Previous fly out left only the runner on 2nd |
| [x] | S3 | 108 | 5292, 5293 | T5 | `OBC` 1 -> 0 | Runner was caught stealing |
| [x] | S3 | 118 | 5813, 5814 | T7 | `OBC` 0 -> 2 | Ghost runner missing in T7: he scores on row 5815. Also why that half's `Run` total is 1 short |
| [x] | S4 | 75 | 3772 | T1 | `Outs` 1 -> 0 | Follows a leadoff double |
| [x] | S4 | 185 | 9396 | B6 | `OBC` 0 -> 2 | Ghost runner missing at the start of B6 |
| [x] | S6 | 127 | 6608, 6609 | B5 | `OBC` 2 -> 0 | Follows a home run |
| [x] | S6 | 140 | 7249 | B6 | `Outs` 0 -> 1 | Follows a ground out |
| [x] | S6 | 141 | 7280 | B3 | `OBC` 5 -> 3 | Runner on 1st was caught stealing (row 7279) |

### 2b. Exact Result looks wrong (the following rows fit a different result)

| Done | Season | Game | Row | Half | Logged | Rows after fit |
|---|---|---|---|---|---|---|
| [x] | S2 | 7 | 350 | B5 | AUTO BB, 2 runs score from a runner on 1st | HR (fixed differently: kept Auto BB, removed the runs, `OBC` 4 on row 351, score columns lowered by 2) |
| [x] | S6 | 136 | 7055 | T4 | BB | an out (K, FO, PO) |
| [x] | S6 | 138 | 7131 | B3 | HR | 3B |
| [x] | S6 | 138 | 7141 | B4 | HR | 3B |
| [x] | S6 | 145 | 7501 | T5 | FO | BB |
| [x] | S6 | 150 | 7741 | T5 | 1B | BB |
| [x] | S6 | 152 | 7859 | B6 | FO | BB |
| [x] | S6 | 162 | 8337 | B5 | FO | BB or 1B |

### 2c. Something is off, but I can't tell which cell

| Done | Season | Game | Row | Half | What happens |
|---|---|---|---|---|---|
| [x] | S1 | 6 | 267 | T2 | Runner scores from 2nd on a single with 1 out (accepted as is: first session, before the rules were standardized) |
| [x] | S1 | 6 | 307 | B7 | Walk-off single with a runner on 2nd and 0 outs (`OBC` or result) (accepted as is: first session, before the rules were standardized) |
| [x] | S1 | 36 | 1787 | B1 | Runner scores from 1st on a single (fixed by adding a steal row at 1787; rows after it shifted down by one) |
| [x] | S2 | 30 | 1514 | B7 | Walk-off HR with `OBC` 1 has `RBI` 3 (`OBC` or `RBI`) (`RBI` set to 2; `OBC` left alone) |

## 3. MiLR

### 3a. Clear fixes

| Done | Season | Game | Row(s) | Half | Fix | Evidence |
|---|---|---|---|---|---|---|
| [x] | S3 | 1 | 5 | T1 | `Away Score` 1 -> 0 | Run is scored on this row's play, not the one before |
| [x] | S3 | 21 | 912 | T6 | `OBC` 6 -> 2 | 2-run HR after a 2-out double |
| [x] | S3 | 22 | 934 | T2 | `OBC` 5 -> 1 | Only one run scores on the triple |
| [x] | S3 | 24 | 1018 | T4 | `OBC` 0 -> 7 | Auto K cannot clear loaded bases |
| [x] | S3 | 28 | 1190 | B2 | `OBC` 7 -> 5 | Only two runs score on the triple |
| [x] | S3 | 28 | 1210 | B4 | `OBC` 6 -> 2 | 2-run HR (fixed differently: `RBI` 0 on 1209, 3 on 1210, and `Home Score` 6 on 1210) |
| [x] | S3 | 41 | 1849 | B1 | `OBC` 1 -> 3 | Double play with 1st and 2nd leaves a runner on 3rd |
| [x] | S3 | 41 | 1855 | B2 | `OBC` 3 -> 1 | A strikeout can't move the runner |
| [x] | S3 | 54 | 2487 | B4 | `OBC` 0 -> 3 | Infield in: runner on 3rd holds |
| [x] | S8A | 16 | 764 | B2 | `Outs` 1 -> 2 | Follows a steal with 2 outs |

### 3b. Exact Result looks wrong

| Done | Season | Game | Row | Half | Logged | Rows after fit |
|---|---|---|---|---|---|---|
| [x] | S4 | 36 | 1799 | T3 | CMS HOME | CS HOME (trail runner stays) |
| [x] | S6 | 132 | 6535 | B2 | FO (Old: Sac, no run) | BB |
| [x] | S6 | 134 | 6612 | B1 | BB | an out |
| [x] | S6 | 136 | 6719 | B3 | BB | an out |
| [x] | S6 | 136 | 6723 | T4 | BB | an out (it ends the inning) |
| [x] | S6 | 139 | 6860 | B3 | `Diff` is blank | Set `Diff` to 132 (swing 867, pitch 999; circular difference) |
| [x] | S6 | 139 | 6866 | T4 | FO | BB |
| [x] | S6 | 140 | 6902 | B2 | LGO (Old: DP, one out recorded) | PO |
| [x] | S8A | 7 | 290 | T3 | BB, but Old is FO | Exact and Old disagree; the next row fits neither |
| [x] | S11 | 93 | 4906 | T6 | CMS HOME | CS HOME (trail runner stays) |

### 3c. Something is off, but I can't tell which cell

| Done | Season | Game | Row(s) | Half | What happens |
|---|---|---|---|---|---|
| [x] | S3 | 9 | 317 | T3 | Ground out with a runner on 1st: one out, but the runner disappears (legitimate umpire error: runner left on 1st after a double play should have happened) |
| [x] | S3 | 28 | 1209 | B4 | Runner scores from 1st on a double with 0 outs (`RBI` now 0 here and 3 on the HR) |
| [x] | S3 | 38 | 1716, 1717 | T4 | A run scores on a ground out with bases listed empty (legitimate umpire error: runner left on 2nd; states changed to match) |
| [x] | S3 | 38 | 1742 | B5 | 2-out bases-loaded walk with no run: `Home Score` after it, `RBI` and `Run` |
| [x] | S3 | 45 | 2023 | T1 | Game opens with a runner on 1st (missing row?) (fixed: game now opens with the bases empty) |
| [x] | S6 | 130 | 6443-6444 | T2 | Three outs are reached but the half continues: one of these isn't an out (legitimate umpire error: the 3rd out was not counted, so the half continued; `Outs` changed to the umpire's call) |
| [x] | S6 | 130 | 6448 | B2 | A single adds an out (legitimate umpire error: B2 skips an out; log already shows the umpire's call, left as is) |
| [x] | S6 | 141 | 6944 | T3 | Right ground out does not advance the runner on 2nd |
| [x] | S6 | 146 | 7195 | B5 | Walk-off walk with only 2nd and 3rd occupied (`OBC` 7?) |
| [x] | S8A | 5 | 227-231 | B5 | Row 227 is labelled B5 but looks like the end of T5; outs and bases in B5 don't follow either |
| [x] | S8A | 17 | 859 | T7 | HR with a runner on 2nd scores only 1 (`OBC` or score) |

## 4. Other leagues

### 4a. Clear fixes

| Done | League / season | Game | Row(s) | Half | Fix |
|---|---|---|---|---|---|
| [x] | FCB S4 | 5 | 131 | T1 | `OBC` 2 -> 0 |
| [x] | FCB S4 | 9 | 282, 283 | T4 | `RBI` is swapped: 282 should be 1, 283 should be 0 |
| [x] | FCB S7 | 6 | 186 | B4 | `OBC` 0 -> 1 |
| [x] | FCB S7 | 9 | 258, 259 | B1 | `OBC` 0 -> 1 (follows a walk) |
| [x] | FCB S7 | 15 | 496 | T3 | `Home Score` 0 -> 1 |
| [x] | FCB S7 | 15 | 516 | T5 | `OBC` 0 -> 2 |
| [x] | FCB S8 | 12 | 571 | B2 | `Outs` 1 -> 2 |
| [x] | FCB S8 | 15 | 758 | B5 | `Outs` 2 -> 1 |
| [x] | GIB S2 | 1 | 13, 14 | B2 | `OBC` 0 -> 1 |
| [x] | GIB S3 | 18 | 618, 619 | B1 | `OBC` 4 -> 0 (follows a HR) |
| [x] | LLR S1 | 33 | 1562-1564 | T1 | `OBC` 2 -> 4 (3-run HR) |
| [x] | MLR Playoffs S8 | 10 | 478 | T1 | `Outs` 1 -> 2 |
| [x] | WBC S1 | 22 | 1117 | B3 | `Outs` 0 -> 1 |
| [x] | WBC S1 | 22 | 1126 | T4 | `Outs` 1 -> 2 |
| [x] | NPR S1 | 2 | 99 | T6 | `RBI` 0 -> 1 (sacrifice fly) |

### 4b. Something is off, but I can't tell which cell

| Done | League / season | Game | Row(s) | Half | What happens |
|---|---|---|---|---|---|
| [x] | FCB S3 | 3 | 64 | B2 | Ground out with 2nd and 3rd leaves 1st and 3rd |
| [x] | FCB S3 | 7 | 153, 154 | T1 | Bases after the ground out and the double don't follow |
| [x] | FCB S7 | 2 | 35-37 | T1 | `Outs` and `OBC` stay 0 through a walk and two ground outs |
| [x] | FCB S7 | 4 | 94-95, 114-116 | T1/T3 | Doubles leave 1st and 3rd; the "DP" rows record one out |
| [x] | LLR S1 | 23 | 1096-1097 | B3 | Caught stealing with no out (a PA type 33?), then the half ends an out early |
| [x] | ECO S1 | 4 | 161 | B3 | Half ends with only 2 outs (legitimate umpire error: only 2 outs were recorded in B3; `Outs` set to 2 on row 161 to match the umpire's call) |

## 5. Result labels and RBI

All fixed. LLR S1 game 16 row 735 (`ECS`) is deliberate and was left as is.

Two outs on the play but `Old Result` is not `DP`, so no GIDP is counted:

- MiLR Playoffs S3: game 3 row 133 (T3)
- MiLR Playoffs S11: game 2 row 85 (B4); game 3 rows 118 (T1), 126 (B1), 156 (B4)

`Old Result` disagrees with or is missing next to `Exact Result`:

- GIB S2 game 6 row 212 (B3): Exact LGO, Old RGO
- LLR S1 game 7 row 337 (B3): `Old Result` is blank
- LLR S1 game 16 row 735 (B2): Exact CS 2B, Old `ECS` (deliberate)

`RBI` 1 on a steal of home (should it be 0?): MiLR S5 game 94 row 4788 (B5) and game 110 row 5612 (T6); MLR S2 game 23 row 1148 (B4).

`RBI` 1 on a double play (normally 0):

- MLR S3 rows 2877 (B7), 4266 (B4), 4394 (T1), 4462 (T3), 4547 (B5), 5377 (T3), 7696 (T4), 8835 (T1) (8 of 13 such plays that season)
- MiLR S3 row 5 (game 1, T1) and row 643 (game 16, B3)

## 6. Two-out hits where the runners do not take the extra base (errors)

With 2 outs, runners take the extra base on a hit, so the next row's `OBC` should differ from what is logged. The expected `OBC` comes from `scripts/simulate_runners.py`. Check each against the game thread, and where the expected number of runs differs from the log, check the score columns, `RBI` and `Run` too.

| Done | League / season | Game | Row | Half | Play | Fix (next row) |
|---|---|---|---|---|---|---|
| [x] | MLR S1 | 6 | 296 | B5 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 297; runs on the play: log 0, expected 1 (check scores, `RBI`, `Run`) (accepted as is: from before the rules were standardized) |
| [x] | MLR S1 | 8 | 399 | B5 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 400; runs on the play: log 0, expected 1 (check scores, `RBI`, `Run`) (accepted as is: from before the rules were standardized) |
| [x] | MLR S1 | 10 | 511 | T5 | 2B, `OBC` 5, 2 outs | `OBC` 6 -> 2 on row 512; runs on the play: log 1, expected 2 (check scores, `RBI`, `Run`) (accepted as is: from before the rules were standardized) |
| [x] | MLR S1 | 12 | 602 | T5 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 603; runs on the play: log 0, expected 1 (check scores, `RBI`, `Run`) (accepted as is: from before the rules were standardized) |
| [x] | MiLR S3 | 5 | 156 | T3 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 157 |
| [x] | MiLR S3 | 6 | 204 | T3 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 205 |
| [x] | MiLR S3 | 8 | 294 | T4 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 295 |
| [x] | MiLR S3 | 9 | 307 | T2 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 308 |
| [x] | MiLR S3 | 9 | 308 | T2 | 2B, `OBC` 5, 2 outs | `OBC` 6 -> 2 on row 309; runs on the play: log 1, expected 2 (check scores, `RBI`, `Run`) |
| [x] | MiLR S3 | 9 | 313 | B2 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 314 |
| [x] | MiLR S3 | 15 | 605 | B5 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 606 |
| [x] | MiLR S3 | 15 | 606 | B5 | 2B, `OBC` 4, 2 outs | `OBC` 6 -> 2 on row 607 |
| [x] | MiLR S3 | 16 | 650 | T4 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 651 |
| [x] | MiLR S3 | 17 | 687 | T4 | 1B, `OBC` 5, 2 outs | `OBC` 4 -> 5 on row 688 |
| [x] | MiLR S3 | 18 | 733 | T3 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 734 |
| [x] | MiLR S3 | 20 | 835 | T2 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 836 |
| [x] | MiLR S3 | 20 | 842 | B2 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 843 |
| [x] | MiLR S3 | 20 | 844 | B2 | 1B, `OBC` 7, 2 outs | `OBC` 7 -> 5 on row 845 |
| [x] | MiLR S3 | 21 | 870 | B1 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 871 |
| [x] | MiLR S3 | 21 | 890 | B3 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 891 |
| [x] | MiLR S3 | 25 | 1043 | B3 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 1044 |
| [x] | MiLR S3 | 25 | 1052 | B4 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 1053 |
| [x] | MiLR S3 | 30 | 1325 | T4 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 1326 |
| [x] | MiLR S3 | 32 | 1414 | T2 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 1415 |
| [ ] | MiLR S3 | 33 | 1496 | T5 | 1B, `OBC` 5, 2 outs | `OBC` 4 -> 5 on row 1497; runs on the play: log 2, expected 1 (check scores, `RBI`, `Run`) (`RBI` and `OBC` changed, but row 1497 `Away Score` is still 8; it should be 7) |
| [ ] | MiLR S3 | 33 | 1497 | T5 | 2B, `OBC` 4, 2 outs | `OBC` 6 -> 2 on row 1498; runs on the play: log 1, expected 2 (check scores, `RBI`, `Run`) (`RBI` and `OBC` changed; see row 1496, row 1497 `Away Score` should be 7) |
| [x] | MiLR S3 | 33 | 1506 | T6 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 1507 |
| [x] | MiLR S3 | 34 | 1538 | T4 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 1539 |
| [x] | MiLR S3 | 35 | 1577 | B2 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 1578 |
| [x] | MiLR S3 | 35 | 1606 | T5 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 1607 |
| [x] | MiLR S3 | 35 | 1607 | T5 | 1B, `OBC` 7, 2 outs | `OBC` 7 -> 5 on row 1608; runs on the play: log 1, expected 2 (check scores, `RBI`, `Run`) |
| [x] | MiLR S3 | 36 | 1646 | T5 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 1647 |
| [x] | MiLR S3 | 39 | 1796 | B5 | 2B, `OBC` 4, 2 outs | `OBC` 6 -> 2 on row 1797 |
| [x] | MiLR S3 | 42 | 1917 | T3 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 1918 |
| [x] | MiLR S3 | 43 | 1965 | B2 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 1966 |
| [x] | MiLR S3 | 45 | 2065 | T6 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 2066 |
| [x] | MiLR S3 | 45 | 2066 | T6 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 2067 |
| [x] | MiLR S3 | 45 | 2067 | T6 | 2B, `OBC` 7, 2 outs | `OBC` 6 -> 2 on row 2068; runs on the play: log 2, expected 3 (check scores, `RBI`, `Run`) |
| [x] | MiLR S3 | 47 | 2157 | T3 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 2158 |
| [x] | MiLR S3 | 47 | 2162 | B3 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 2163 |
| [x] | MiLR S3 | 50 | 2290 | B2 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 2291 |
| [x] | MiLR S3 | 51 | 2314 | B1 | 1B, `OBC` 2, 2 outs | `OBC` 5 -> 1 on row 2315 |
| [x] | MiLR S3 | 51 | 2332 | B3 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 2333 |
| [x] | MiLR S3 | 53 | 2436 | B3 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 2437 |
| [x] | MiLR S3 | 54 | 2459 | B1 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 2460 |
| [x] | MiLR S3 | 56 | 2564 | B1 | 1B, `OBC` 1, 2 outs | `OBC` 4 -> 5 on row 2565 |
| [x] | MiLR S3 | 56 | 2581 | T3 | 2B, `OBC` 1, 2 outs | `OBC` 6 -> 2 on row 2582 |
| [x] | ECO S1 | 11 | 457 | B1 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 458; runs on the play: log 0, expected 1 (check scores, `RBI`, `Run`) (legitimate umpire error: the bases were loaded instead of a run scoring; left as is) |
| [ ] | FCB S9 | 2 | 66 | B2 | 1B, `OBC` 4, 2 outs | `OBC` 7 -> 5 on row 67; runs on the play: log 0, expected 1 (check scores, `RBI`, `Run`) (`RBI` and `OBC` changed, but row 67 `Home Score` is still 3; it should be 4) |

## 7. Other rows to check

Right ground outs with 2nd and 3rd occupied (fixed: the runner on 2nd now advances to 3rd, and the following rows were updated):

- MLR S3: When a run scores, the batter ends up on 1st and the runner on
  2nd is gone: rows 1327 (T3), 1447 (B1), 3205 (B3), 4935 (T1), 5349 (B5), 5941 (T3).

Pop outs scored as double plays (fixed: `Exact Result` changed from `PO` to `RGO`):

- MLR S3, `PO` with `Old Result` `DP`: Rows 5785 (T3), 5797 (B4), 6891 (T1). Each ends the half from 1 out.

Other cases (all resolved):

- MLR S1 row 527 (T1): not an error. It is from session 2, before the league had triple plays, so it is scored as a double play.
- ECO S1 row 843 (T2): legitimate umpire error (the runner holds with no second out).
- FCB S9 row 144 (T1): correct as logged. The code was wrong: FCB S9 plays by MLR S8 rules, which have no lineout logic, but the simulator applied it from S9 on. Fixed in the scripts with a `lineout_season` (10 for FCB, 9 for every other league).
- MiLR S3 row 1351 (T1): legitimate umpire error.
- MiLR S3 row 1394 (T6): the play was not infield in. Changed to PA Type 1 and `Old Result` `DP`, which ends the half from 1 out.
- MLR Playoffs S8 row 461 (T5): fixed by changing row 462 `OBC` to 3.
- MLR Playoffs S9 row 239 (T2): fixed by changing row 240 `OBC` to 1.
- LLR error plays are covered in section 4c of `run_discrepancies.md`.
