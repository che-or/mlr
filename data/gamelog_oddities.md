# Known gamelog oddities

Things in the gamelogs that look wrong to a checker or a script but are legitimate, plus data that is known to be missing or unfixable. The gamelogs were cleaned up on 2026-12-02 (see `run_discrepancies.md` and `state_discrepancies.md` for the errors that were found and fixed). Row numbers are sheet rows (header = row 1) as of that date.

If a future audit flags one of these, it is expected. Do not "fix" it.

## 1. Legitimate play oddities (do not change the log)

`Outs` and `OBC` are the state before the play, and the log records the game state the way the umpire called it.

| Type | League / season | Game | Row(s) | Half | What it looks like | Why |
|---|---|---|---|---|---|---|
| Umpire error | ECO S1 | 4 | 161 | B3 | The half ends after only 2 outs | Only 2 outs were recorded. `Outs` is set to 2 on row 161 so the last play makes the 3rd out, so the outs jump from 0 to 2 across rows 160–161 |
| Umpire error | ECO S1 | 4 | 843 | T2 | A runner holds with no second out on a ground out | Umpire's call |
| Umpire error | ECO S1 | 11 | 457 | B1 | The bases are loaded after a 2-out single instead of a run scoring | Umpire's call |
| Umpire error | MiLR S3 | 9 | 317–318 | T3 | An LGO with a runner on 1st leaves one out and a runner still on 1st | A double play should have happened and the umpire left the runner on 1st |
| Umpire error | MiLR S3 | 31 | 1351 | T1 | An inning-ending double play in a situation that is not a double play | Umpire's call |
| Umpire error | MiLR S3 | 38 | 1716–1719 | T4 | A run scores on a ground out and a runner is left on 2nd | Umpire's call. Row 1717 has `OBC` 5, 1718 has `OBC` 2 and 1719 has `OBC` 4 |
| Umpire error | MiLR S6 | 130 | 6442–6444 | T2 | Three outs are reached but the half continues | The 3rd out was not counted. `Outs` on rows 6443–6444 is lowered to the umpire's count (0, 0, 1, 2), so row 6442's RGO shows no out |
| Umpire error | MiLR S6 | 130 | 6447–6449 | B2 | `Outs` goes 0, 1, 2 across a FO, a 1B and a FO, so the 1B seems to add an out | The umpire skipped an out. The log already shows his call |
| Pre-standardization rules | MLR S1 | 6 | 267, 307 | T2, B7 | Runners score from 1st or 2nd on singles with fewer than 2 outs, and a walk-off single with a runner on 2nd and 0 outs | First session of fake baseball, before the rules were standardized |
| Pre-standardization rules | MLR S1 | 6, 8, 10, 12 | 296, 399, 511, 602 | B5, B5, T5, T5 | With 2 outs, runners do not take the extra base on a hit | Before the rules were standardized |
| Pre-standardization rules | MLR S1 | 11 | 527 | T1 | A max-diff LGO is scored as a double play, not a triple play | Session 2, before the league had triple plays |
| Stolen base added | MLR S1 | 36 | 1787 | B1 | A steal row (Conrad Love, `OBC` 1, 2 outs) sits between a K and Cy Hadd's single | A runner scores from 2nd on the single. The steal only sort of happened in the game thread, but it was in the write-up for the single. Every row after it has a row number one higher than in older exports |
| RBI count | MLR S2 | 30 | 1514 | B7 | A walk-off HR with `OBC` 1 and `RBI` 2 | `RBI` was changed to 2. `OBC` was left alone because changing it brings up other issues |
| Deliberate result code | LLR S1 | 16 | 735 | B2 | `Exact Result` `CS 2B` next to `Old Result` `ECS` | LLR caught-stealing-via-error (PA Type 33) |

## 2. Conventions that look wrong to a script

| Convention | Where | What it looks like | Why |
|---|---|---|---|
| Score columns are the score before the play | All seasons | A walk-off play's runs do not show in any row's score columns | The last play of a game, and any half that ends with the game, can't be checked against a next row |
| The last half-inning of a game can have fewer than 3 outs | All seasons | A walk-off or a called-early game ends with 0–2 outs | Games end before the 3rd out |
| Automatic runner (extra innings and ghost runners) | MLR, MiLR and others in extra innings, plus the starts of MLR S3 game 118 T7 and S4 game 185 B6 | The runner starts on 2nd (`OBC` 2) with no row of their own, and no `Run` is credited to that runner in the half | The sum of `Run` for the half can be 1 less than the score change. Don't treat it as a `Run` error |
| PA Type 2 | MiLR, MLR | An infield-in swing | Not a hit-type flag. It is normal on ground outs with infield in. MiLR S8A game 17 row 865 is a `Sac` on a regular swing (PA Type 1) because the run did not matter |
| `Old Result` `DP` with `Exact Result` `RGO`/`LGO` | All | The result label says double play but `Exact Result` is a ground out | `Old Result` carries the double play label. `Exact Result` carries the type of out |
| `Old Result` `Sac` with `Exact Result` `FO` | All | A sacrifice fly is logged as a fly out | Same idea. `Old Result` has the sac label |
| Pinch-runner steals carrying `Run` | MLR S5 rows 3829 and 10097, MLR S6 rows 753 and 5067, MiLR Playoffs S5 row 239 (plus MLR S13 row 2018 and MiLR S13 row 598) | The `Run` is on the steal row of a pinch runner | Correct. The script that drops it was fixed on 2026-11-30 |
| LLR error plays | LLR S1 | PA Types 31, 32 and 33 with outs that do not change | PA 31 is a batter reaching on an error that should have been an out, 32 is a standalone error with no batter, and 33 is a caught stealing via an error. No real out is recorded on these |
| Home run derby ties | `pitcher_decision_adjustments.csv` rows with `Notes` `HRD` | The gamelog ends in a tie | The derby happens outside the plate appearances. WPA treats them as 50/50 |
| Shorter regulation | FCB S3 (3 innings), FCB S4–7 and GIB (4 innings) | Games end after 3 or 4 innings | The WE matrix is offset to the real last inning (`recompute_all_wpa.py`) |
| Lineout logic start | MLR S9, but FCB S10 | FCB S9 left grounders with 2nd and 3rd or 1st and 3rd do not use lineout logic | FCB S9 plays by MLR S8 rules. The scripts use `lineout_season` 10 for FCB and 9 for every other league |
| Split MiLR seasons | MiLR S8A and S8B | Two gamelogs for one season number | Loaded as seasons 8.1 and 8.2 |
| WPA format differs by file | MiLR S13 | `Batter WPA` and `Pitcher WPA` are decimals like `0.0812`, while every other season uses percent strings like `"9.21%"` | A Google Sheets formatting difference. No file mixes the two as of 2026-12-03 (MiLR S4 and S5 used to). A parser has to check for `%` before dividing by 100 |

## 3. Missing swing, pitch or diff (data lost, not fixable)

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

MiLR S6 game 139 row 6860 was also missing `Diff`. That one could be reconstructed (`Diff` 132 from swing 867 and pitch 999) and was fixed.

`Diff` is the circular distance between swing and pitch on a 0–1000 wheel (the smaller of |swing - pitch| and 1000 minus it). It matches every MiLR S6 row that has all three values.

## 4. Known bad data from older audits (WPA)

These came out of `audit_all_wpa.py` (see `data/wpa_audit_flagged_rows.csv`) before the 2026-12 recompute. A recompute replaces the WPA values, so check these after it.

| League / season | Game | Row(s) | What it looks like |
|---|---|---|---|
| MLR S2 | 112 | Zed Leona, T3 | -92.53% WPA for an ordinary single |
| MLR S2 | 6 | Three rows at the T6/B6 boundary | The sign is inverted on the outs and on Ted James III's hit |
| MiLR S3 | 31 | About 25 rows | Oscillating ±95–99% values from an `Inning ID` that increments mid-half. The WPA code now compares `Inning` and the corrected file was regenerated |
