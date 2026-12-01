# Gamelog audit: outs, bases, scores, RBI, results, bunts

Run 2026-11-30 against fresh downloads of all 67 gamelog sheets. Nothing in the sheets or the repo gamelogs was changed.

- **Row** is the sheet row number. **Outs** and **OBC** are the state *before* the play.
- OBC: 0 empty, 1 = 1st, 2 = 2nd, 3 = 3rd, 4 = 1st+2nd, 5 = 1st+3rd, 6 = 2nd+3rd, 7 = loaded.
- Method: each row's outs, bases and result should predict the next row. The expectation comes from
  `scripts/simulate_runners.py`, which uses MLR rules for every league.
- The last play of a game can't be checked this way, since nothing follows it.
- A suggested fix is an inference from the surrounding rows. Check it against the game thread.

## 1. Bunts

All six are `BUNT SAC` rows that should be `BUNT GO` (both `Exact Result` and `Old Result`).

| Done | League / season | Game | Half | Row | Why |
|---|---|---|---|---|---|
| [ ] | MiLR S5 | 95 | T4 | 4829 | 2 outs; it ends the inning |
| [ ] | MiLR S4 | 96 | T4 | 4956 | Bases empty |
| [ ] | MiLR S7 | 86 | B5 | 4209 | Bases empty |
| [ ] | MLR S9 | 42 | B4 | 2258 | Bases empty |
| [ ] | MiLR S4 | 100 | B2 | 5168 | 2nd and 3rd, neither runner advanced |
| [ ] | MLR S10 | 26 | T3 | 1345 | Runner on 3rd did not advance |

The other 200 bunt rows are consistent with the rows around them.

## 2. MLR S1-6

### 2a. Clear fixes

| Done | Season | Game | Row(s) | Fix | Evidence |
|---|---|---|---|---|---|
| [ ] | S3 | 118 | 5813, 5814 | `OBC` 0 -> 2 | Ghost runner missing in T7: he scores on row 5815. Also why that half's `Run` total is 1 short |
| [ ] | S4 | 185 | 9396 | `OBC` 0 -> 2 | Ghost runner missing at the start of B6 |
| [ ] | S3 | 13 | 599 | `OBC` 0 -> 3 | The single drives in a run |
| [ ] | S3 | 43 | 2024 | `OBC` 5 -> 2 | Previous fly out left only the runner on 2nd |
| [ ] | S3 | 108 | 5292, 5293 | `OBC` 1 -> 0 | Runner was caught stealing |
| [ ] | S4 | 75 | 3772 | `Outs` 1 -> 0 | Follows a leadoff double |
| [ ] | S6 | 127 | 6608, 6609 | `OBC` 2 -> 0 | Follows a home run |
| [ ] | S6 | 140 | 7249 | `Outs` 0 -> 1 | Follows a ground out |
| [ ] | S6 | 141 | 7280 | `OBC` 5 -> 3 | Runner on 1st was caught stealing (row 7279) |
| [ ] | S1 | 20 | 973 | `OBC` 0 -> 2 | Strikeout cannot remove the runner on 2nd |
| [ ] | S1 | 32 | 1617 | `OBC` 1 -> 0 | Follows a double play with only a runner on 1st |
| [ ] | S2 | 4 | 194 | `OBC` 1 -> 0 | Follows a fly out with bases empty |
| [ ] | S2 | 6 | 299, 300 | `OBC` 0 -> 1 | Auto K cannot remove the runner on 1st |

### 2b. Exact Result looks wrong (the following rows fit a different result)

| Done | Season | Game | Row | Logged | Rows after fit |
|---|---|---|---|---|---|
| [ ] | S6 | 138 | 7131 | HR | 3B |
| [ ] | S6 | 138 | 7141 | HR | 3B |
| [ ] | S6 | 150 | 7741 | 1B | BB |
| [ ] | S6 | 145 | 7501 | FO | BB |
| [ ] | S6 | 152 | 7859 | FO | BB |
| [ ] | S6 | 162 | 8337 | FO | BB or 1B |
| [ ] | S6 | 136 | 7055 | BB | an out (K, FO, PO) |
| [ ] | S2 | 7 | 350 | AUTO BB, 2 runs score from a runner on 1st | HR |

### 2c. Something is off, but I can't tell which cell

| Done | Season | Game | Row | What happens |
|---|---|---|---|---|
| [ ] | S1 | 6 | 267 | Runner scores from 2nd on a single with 1 out |
| [ ] | S1 | 36 | 1787 | Runner scores from 1st on a single |
| [ ] | S1 | 6 | 307 | Walk-off single with a runner on 2nd and 0 outs (`OBC` or result) |
| [ ] | S2 | 30 | 1514 | Walk-off HR with `OBC` 1 has `RBI` 3 (`OBC` or `RBI`) |

## 3. MiLR

### 3a. Clear fixes

| Done | Season | Game | Row(s) | Fix | Evidence |
|---|---|---|---|---|---|
| [ ] | S3 | 1 | 5 | `Away Score` 1 -> 0 | Run is scored on this row's play, not the one before |
| [ ] | S3 | 21 | 912 | `OBC` 6 -> 2 | 2-run HR after a 2-out double |
| [ ] | S3 | 22 | 934 | `OBC` 5 -> 1 | Only one run scores on the triple |
| [ ] | S3 | 24 | 1018 | `OBC` 0 -> 7 | Auto K cannot clear loaded bases |
| [ ] | S3 | 28 | 1190 | `OBC` 7 -> 5 | Only two runs score on the triple |
| [ ] | S3 | 28 | 1210 | `OBC` 6 -> 2 | 2-run HR |
| [ ] | S3 | 41 | 1849 | `OBC` 1 -> 3 | Double play with 1st and 2nd leaves a runner on 3rd |
| [ ] | S3 | 41 | 1855 | `OBC` 3 -> 1 | A strikeout can't move the runner |
| [ ] | S3 | 54 | 2487 | `OBC` 0 -> 3 | Infield in: runner on 3rd holds |
| [ ] | S8A | 16 | 764 | `Outs` 1 -> 2 | Follows a steal with 2 outs |

### 3b. Exact Result looks wrong

| Done | Season | Game | Row | Logged | Rows after fit |
|---|---|---|---|---|---|
| [ ] | S6 | 132 | 6535 | FO (Old: Sac, no run) | BB |
| [ ] | S6 | 139 | 6866 | FO | BB |
| [ ] | S6 | 134 | 6612 | BB | an out |
| [ ] | S6 | 136 | 6719 | BB | an out |
| [ ] | S6 | 136 | 6723 | BB | an out (it ends the inning) |
| [ ] | S6 | 140 | 6902 | LGO (Old: DP, one out recorded) | PO |
| [ ] | S8A | 7 | 290 | BB, but Old is FO | Exact and Old disagree; the next row fits neither |
| [ ] | S4 | 36 | 1799 | CMS HOME | CS HOME (trail runner stays) |
| [ ] | S11 | 93 | 4906 | CMS HOME | CS HOME (trail runner stays) |

### 3c. Something is off, but I can't tell which cell

| Done | Season | Game | Row(s) | What happens |
|---|---|---|---|---|
| [ ] | S3 | 9 | 317 | Ground out with a runner on 1st: one out, but the runner disappears |
| [ ] | S3 | 28 | 1209 | Runner scores from 1st on a double with 0 outs |
| [ ] | S3 | 38 | 1716, 1717 | A run scores on a ground out with bases listed empty |
| [ ] | S3 | 38 | 1742 | 2-out bases-loaded walk with no run: `Home Score` after it, `RBI` and `Run` |
| [ ] | S3 | 45 | 2023 | Game opens with a runner on 1st (missing row?) |
| [ ] | S6 | 130 | 6443-6444 | Three outs are reached but the half continues: one of these isn't an out |
| [ ] | S6 | 130 | 6448 | A single adds an out |
| [ ] | S6 | 141 | 6944 | Right ground out does not advance the runner on 2nd |
| [ ] | S6 | 146 | 7195 | Walk-off walk with only 2nd and 3rd occupied (`OBC` 7?) |
| [ ] | S8A | 5 | 227-231 | Row 227 is labelled B5 but looks like the end of T5; outs and bases in B5 don't follow either |
| [ ] | S8A | 17 | 859 | HR with a runner on 2nd scores only 1 (`OBC` or score) |

## 4. Other leagues

### 4a. Clear fixes

| Done | League / season | Game | Row(s) | Fix |
|---|---|---|---|---|
| [ ] | FCB S4 | 5 | 131 | `OBC` 2 -> 0 |
| [ ] | FCB S4 | 9 | 282, 283 | `RBI` is swapped: 282 should be 1, 283 should be 0 |
| [ ] | FCB S7 | 6 | 186 | `OBC` 0 -> 1 |
| [ ] | FCB S7 | 9 | 258, 259 | `OBC` 0 -> 1 (follows a walk) |
| [ ] | FCB S7 | 15 | 496 | `Home Score` 0 -> 1 |
| [ ] | FCB S7 | 15 | 516 | `OBC` 0 -> 2 |
| [ ] | FCB S8 | 12 | 571 | `Outs` 1 -> 2 |
| [ ] | FCB S8 | 15 | 758 | `Outs` 2 -> 1 |
| [ ] | GIB S2 | 1 | 13, 14 | `OBC` 0 -> 1 |
| [ ] | GIB S3 | 18 | 618, 619 | `OBC` 4 -> 0 (follows a HR) |
| [ ] | LLR S1 | 33 | 1562-1564 | `OBC` 2 -> 4 (3-run HR) |
| [ ] | MLR Playoffs S8 | 10 | 478 | `Outs` 1 -> 2 |
| [ ] | WBC S1 | 22 | 1117 | `Outs` 0 -> 1 |
| [ ] | WBC S1 | 22 | 1126 | `Outs` 1 -> 2 |
| [ ] | NPR S1 | 2 | 99 | `RBI` 0 -> 1 (sacrifice fly) |

### 4b. Something is off, but I can't tell which cell

| Done | League / season | Game | Row(s) | What happens |
|---|---|---|---|---|
| [ ] | ECO S1 | 4 | 161 | Half ends with only 2 outs |
| [ ] | FCB S3 | 3 | 64 | Ground out with 2nd and 3rd leaves 1st and 3rd |
| [ ] | FCB S3 | 7 | 153, 154 | Bases after the ground out and the double don't follow |
| [ ] | FCB S7 | 2 | 35-37 | `Outs` and `OBC` stay 0 through a walk and two ground outs |
| [ ] | FCB S7 | 4 | 94-95, 114-116 | Doubles leave 1st and 3rd; the "DP" rows record one out |
| [ ] | LLR S1 | 23 | 1096-1097 | Caught stealing with no out (a PA type 33?), then the half ends an out early |

## 5. Result labels and RBI

Two outs on the play but `Old Result` is not `DP`, so no GIDP is counted:

- MiLR Playoffs S3: game 3 row 133
- MiLR Playoffs S11: game 2 row 85; game 3 rows 118, 126, 156

`Old Result` disagrees with or is missing next to `Exact Result`:

- GIB S2 game 6 row 212: Exact LGO, Old RGO
- LLR S1 game 7 row 337: `Old Result` is blank
- LLR S1 game 16 row 735: Exact CS 2B, Old `ECS` (possibly deliberate)

`RBI` 1 on a steal of home (should it be 0?): MiLR S5 game 94 row 4788 and game 110 row 5612; MLR S2 game 23 row 1148.

`RBI` 1 on a double play (normally 0):

- MLR S3 rows 2877, 4266, 4394, 4462, 4547, 5377, 7696, 8835 (8 of 13 such plays that season)
- MiLR S3 row 5 (game 1) and row 643 (game 16)

## 6. Possible season rules (not listed as errors)

These disagree with the simulator in a repeated way. If they are real rules, the code should learn them; if not,
the rows need fixing.

- **MiLR S3, hits with 2 outs.** Runners take the extra base on only 24 of 77. The other 53 rows by game:
  g1: 10; g5: 156; g6: 204; g8: 294; g9: 307, 308, 313; g15: 605, 606; g16: 650; g17: 687; g18: 733;
  g20: 835, 842, 844; g21: 870, 890, 911; g22: 933; g25: 1043, 1052; g28: 1189; g30: 1325; g32: 1414;
  g33: 1496, 1497, 1506; g34: 1538, 1547; g35: 1577, 1606, 1607; g36: 1646; g38: 1727, 1729, 1741; g39: 1796;
  g42: 1917; g43: 1965; g45: 2065, 2066, 2067; g47: 2135, 2157, 2162; g50: 2290; g51: 2314, 2332, 2349;
  g53: 2436; g54: 2459; g56: 2564, 2581.
- **Same thing occasionally elsewhere** (usual rule is the extra base): MLR S1 rows 296, 399, 511, 602;
  ECO S1 row 457; FCB S9 row 66.
- **MLR S3, right ground out with 2nd and 3rd.** When a run scores, the batter ends up on 1st and the runner on
  2nd is gone: rows 1327, 1447, 3205, 4935, 5349, 5941.
- **MLR S3, `PO` with `Old Result` `DP`.** Rows 5785, 5797, 6891. Each ends the half from 1 out.
- **Max-diff left ground outs.** No triple play in MLR S1 row 527. Runner holds with no second out in
  ECO S1 row 843 and FCB S9 row 144.
- **Other single cases:** MiLR S3 row 1351 (inning-ending double play on a non-DP situation) and row 1394
  (infield-in ground out ends the half from 1 out); MLR Playoffs S8 row 461 and S9 row 239 (the next row's bases are one
  base off: check row 462 `OBC` and the row 239 result).
- **LLR error plays** are covered in section 4c of `run_discrepancies.md`.
