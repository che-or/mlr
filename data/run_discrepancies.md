# Run discrepancies

Found 2026-11-30 by comparing, for every half-inning of every game with a box score, the change in the gamelog score columns with the total of the `Run` column.

`Game` is the sheet's `Game ID`. `Row` numbers are sheet rows (header = row 1) in that season's tab, as of the download in this repo.

The suggested fixes come from simulating the baserunners. Each closes its half-inning gap exactly, but check against the game thread where you can. A run credited to the wrong player is not listed if the inning total is still right.

These are finished seasons, so the nightly build will not re-download them: after editing, each season needs a re-download and recalculation. Every season changed here will probably need its WPA recalculated as well (see `scripts/backfill_wpa.py`).

## 1. Wrong `Run` column: fix in the sheets (76 games, 82 half-innings)

### MLR S1

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 28 | T6 | 1 | 0 | Add `Run`: C.J. Bastian (row 1411) |
| [x] | 29 | B6 | 0 | 1 | Remove `Run`: Osmosis Jones (row 1464) |

### MLR S2

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 5 | T1 | 0 | 1 | Remove `Run`: H.B. Boink (row 198) |
| [x] | 5 | T3 | 0 | 2 | Remove `Run`: Trey Rangers (row 212); H.B. Boink (row 213) |
| [x] | 5 | T5 | 3 | 0 | Add `Run`: Charles Lindberg (row 229); Trey Rangers (row 230); Jake Blee (row 232) |
| [x] | 34 | B5 | 1 | 2 | Remove `Run`: G.H. Morello (row 1715) |
| [x] | 43 | T5 | 0 | 1 | Remove `Run`: Kyle Corbett (row 2166) |
| [x] | 43 | B5 | 8 | 7 | Add `Run`: S.M. Brody (row 2174) |
| [x] | 118 | T7 | 2 | 1 | Add `Run`: Hans Ali (row 6033) |
| [x] | 132 | B6 | 2 | 1 | Add `Run`: Charles Magnus (row 6670) |
| [x] | 165 | B2 | 1 | 2 | Remove `Run`: Phoenix McDouglas (row 8235) |
| [x] | 165 | T3 | 3 | 2 | Add `Run`: Marcus Hammond (row 8238) |
| [x] | 182 | B4 | 1 | 0 | Add `Run`: Ty Johnson (row 9101) |

### MLR S3

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 21 | T1 | 2 | 1 | Add `Run`: J.J. Guemes (row 941) |
| [x] | 42 | B6 | 1 | 0 | Add `Run`: Merodach Baladan (row 1962) |
| [x] | 62 | B6 | 4 | 2 | Add `Run`: Reimer Gonzalez (row 2968); Xavier Quinn Jr. (row 2969) |
| [x] | 63 | T6 | 1 | 0 | Add `Run`: Erin Pickles (row 3016) |
| [x] | 88 | B2 | 4 | 5 | Remove `Run`: Myler Kurray (row 4251) |
| [x] | 92 | T7 | 1 | 2 | Remove `Run`: Buckeye Logan II (row 4488) |
| [x] | 118 | B9 | 3 | 2 | Add `Run`: Aaron Icecream (row 5830) |
| [x] | 128 | B6 | 2 | 0 | Add `Run`: Rich Poorman (row 6327); Richard Humongous (row 6328) |
| [x] | 134 | T5 | 1 | 0 | Add `Run`: Kenneth Moore (row 6616) |
| [x] | 140 | B2 | 1 | 0 | Add `Run`: Babatunde Oladotun (row 6900) |
| [x] | 144 | T6 | 3 | 4 | Remove `Run`: Cannibal Johnson (row 7124) |
| [x] | 147 | T7 | 2 | 3 | Remove `Run`: Rabbi Chase (row 7259) |
| [x] | 166 | T7 | 1 | 2 | Remove `Run`: Jackson Sanchez (row 8186) |
| [x] | 178 | T7 | 5 | 4 | Add `Run`: Gottlieb Giannopolous (row 8771) |

### MLR S6

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 138 | T4 | 1 | 0 | Add `Run`: Theodore Charmsek (row 7135) |
| [x] | 143 | T1 | 1 | 0 | Add `Run`: Haloick Oasis (row 7359) |
| [x] | 160 | B3 | 0 | 1 | Remove `Run`: Tyrone Jennings (row 8241) |
| [x] | 172 | B4 | 1 | 0 | Add `Run`: Juni Panda (row 8799) |
| [x] | 184 | T6 | 1 | 2 | Remove `Run`: Cam'ron Simmons (row 9412) |
| [x] | 190 | T6 | 2 | 1 | Add `Run`: Jacky Wacky (row 9697) |
| [x] | 200 | T2 | 1 | 2 | Remove `Run`: Boots Poffenberger (row 10173) |
| [x] | 227 | B5 | 1 | 0 | Add `Run`: Nikola Tefla (row 11549) |

### MLR S7

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 6 | B5 | 1 | 0 | Add `Run`: Iosef Mere (row 294) |
| [x] | 10 | B1 | 0 | 1 | Remove `Run`: Herderber Derperger III (row 493) |
| [x] | 31 | T5 | 1 | 2 | Remove `Run`: Joe Watson (row 1585) |
| [x] | 37 | B5 | 0 | 1 | Remove `Run`: Cybeast Falzar (row 1883) |
| [x] | 45 | B4 | 1 | 2 | Remove `Run`: Skippy Gustafsson (row 2311) |
| [x] | 52 | T2 | 2 | 3 | Remove `Run`: Stu PunDous (row 2624) |
| [x] | 105 | B5 | 3 | 4 | Remove `Run`: Garfield Chubbs (row 5377) |
| [x] | 127 | T4 | 2 | 1 | Add `Run`: Chuck Tingle (row 6501) |
| [x] | 131 | T1 | 2 | 3 | Remove `Run`: Francis X. Clampazzo (row 6690) |
| [x] | 140 | T2 | 3 | 4 | Remove `Run`: Rabbi Chase (row 7173) |
| [x] | 141 | B3 | 1 | 2 | Remove `Run`: Penny Pupton (row 7229) |
| [x] | 154 | B5 | 0 | 1 | Remove `Run`: Dutch Boggs (row 7886) |
| [x] | 159 | B3 | 0 | 1 | Remove `Run`: Captain Harry C Legs (row 8104) |
| [x] | 159 | T5 | 2 | 3 | Remove `Run`: Stumpy Malone (row 8117) |
| [x] | 163 | T6 | 1 | 0 | Add `Run`: Erin Pickles (row 8334) |
| [x] | 188 | T2 | 3 | 4 | Remove `Run`: Red Fox (row 9556) |
| [x] | 200 | T5 | 0 | 1 | Remove `Run`: Tyler Phoenix (row 10193) |
| [x] | 208 | T2 | 1 | 0 | Add `Run`: Haachama (row 10571) |
| [x] | 221 | T1 | 0 | 1 | Remove `Run`: Gottlieb Giannopolous (row 11231) |
| [x] | 228 | B5 | 1 | 2 | Remove `Run`: Andrew REDACTED Nova (row 11597) |

### MLR S8

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 3 | T3 | 1 | 0 | Add `Run`: Neddy Edgewise (row 118) |
| [x] | 3 | B3 | 3 | 1 | Add `Run`: Makesiondon Kelkboom (row 123); Phillip Mahooters (row 127) |
| [x] | 67 | T2 | 6 | 7 | Remove `Run`: Grover Grimes (row 3421) |
| [x] | 91 | T5 | 5 | 6 | Remove `Run`: Shorty McDougall (row 4700) |
| [x] | 143 | T2 | 5 | 6 | Remove `Run`: Teddy Bigstick (row 7381) |

### MLR S9

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 52 | B6 | 3 | 2 | Add `Run`: Skye McDowell (row 2782) |
| [x] | 129 | B3 | 7 | 8 | Remove `Run`: Joe Jam (row 6808) |

### MLR S10

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 128 | T1 | 5 | 7 | Remove `Run`: Dick Shitfart (row 6827); Graham Grams (row 6828) |

### MiLR S5

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 64 | T1 | 6 | 5 | Add `Run`: Fik Seiko (row 3182) |
| [x] | 88 | B2 | 2 | 1 | Add `Run`: Fik Seiko (row 4428) |
| [x] | 99 | T5 | 6 | 5 | Add `Run`: Xavier Quinn Jr. (row 5034) |
| [x] | 114 | B4 | 1 | 0 | Add `Run`: Dirk Digglet (row 5805) |

### MiLR S6

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 136 | B2 | 2 | 1 | Add `Run`: Bobo Bones (row 6708) |
| [n] | 146 | B5 | 0 | 1 | Remove `Run`: Burg McTurdBerg (row 7193) |
| [x] | 181 | T1 | 3 | 4 | Remove `Run`: Homer Nocker (row 8837) |

### MiLR S7

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 28 | B5 | 1 | 2 | Remove `Run`: Homer Nocker (row 1360) |
| [x] | 40 | T3 | 1 | 2 | Remove `Run`: Barney Summers (row 1928) |
| [x] | 52 | T3 | 1 | 2 | Remove `Run`: Cole Schmole (row 2515) |
| [x] | 55 | B2 | 0 | 1 | Remove `Run`: Matthew Paul (row 2661) |
| [x] | 60 | T4 | 0 | 1 | Remove `Run`: Dermot Mulveiny (row 2925) |
| [x] | 81 | B5 | 2 | 3 | Remove `Run`: Mark Schihne (row 3966) |
| [x] | 87 | T1 | 4 | 3 | Add `Run`: Larold (row 4219) |

### MiLR S8A

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 20 | T5 | 6 | 5 | Add `Run`: Tucker Doubt (row 1038) |

### MiLR S10

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 16 | B6 | 4 | 3 | Add `Run`: Paulie Wag (row 907) |
| [x] | 25 | T3 | 2 | 1 | Add `Run`: Ross Ewage (row 1357) |

### MiLR Playoffs S7

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 5 | T3 | 1 | 0 | Add `Run`: WoodCutter Jones (row 227) |

### NPR S1

| Done | Game | Half | Score columns | Run column | Fix |
|---|---|---|---|---|---|
| [x] | 2 | T6 | 1 | 0 | Add `Run`: Triscutt Mesmer (row 97) |

## 2. Wrong score columns; `Run` column looks right (3 games)

| Done | League | Season | Game | Half | Sheet rows | Score columns | Run column |
|---|---|---|---|---|---|---|---|
| [x] | MLR | S3 | 118 | T7 | 5813-5816 | 1 | 0 |
| [x] | MiLR | S8A | 17 | T7 | 859-863 | 1 | 2 |
| [x] | FCB | S7 | 15 | B2 | 491-495 | 0 | 1 |

## 3. Code bug, now fixed: do NOT edit these gamelogs (7 runs)

When a pinch runner steals and later scores, the log correctly puts `Run` on the steal row. The pinch-runner step in `scripts/runner_attribution.py` used to overwrite it with the replaced runner's 0. Fixed 2026-11-30 and the affected seasons recalculated.

These are all 7 pinch-runner steal rows that carry a run, across all 67 raw gamelogs; every one was dropped. (Another 285 steal rows carry a run for a runner who batted earlier in the inning; those are counted correctly.)

| League | Season | Game | Half | Row | Pinch runner | Has box score |
|---|---|---|---|---|---|---|
| MLR | S5 | 73 | B6 | 3829 | Jonny Mac | yes |
| MLR | S5 | 192 | T6 | 10097 | Corey Scooter | yes |
| MLR | S6 | 14 | B6 | 753 | Rickey Tucker | yes |
| MLR | S6 | 97 | B4 | 5067 | Xavier Johnson | yes |
| MLR | S13 | 40 | T6 | 2018 | Sammy Scully | no (no lineups yet) |
| MiLR | S13 | 12 | T6 | 598 | Cormac Karona | no (no lineups yet) |
| MiLR Playoffs | S5 | 5 | T6 | 239 | Speedo Meter | yes |

## 4. Base-state mismatches (13 half innings)

Found 2026-11-30 while building inherited runners: replaying these half innings does not give the logged `OBC`. This is a different check from sections 1–3, and the `Run` column totals match the score columns in all 13. `Game` and `Row` work as above.

`OBC`: 0 empty, 1 = 1st, 2 = 2nd, 3 = 3rd, 4 = 1st+2nd, 5 = 1st+3rd, 6 = 2nd+3rd, 7 = loaded.

### 4a. `Exact Result` looks wrong (affects season stats and inherited runners)

With the suggested result, every later `OBC` in the half inning matches.

| Done | League | Season | Game | Half | Row | Batter | Logged | Likely | Why |
|---|---|---|---|---|---|---|---|---|---|
| [x] | MLR | S6 | 138 | B3 | 7131 | Revan Skywalker | HR | 3B | Bases loaded, only 3 runs and 3 RBI, batter has no `Run`, and the next play has a runner on 3rd |
| [x] | MLR | S6 | 150 | T5 | 7741 | Guthlac son of Romund | 1B | BB | Runner on 3rd with 2 outs does not score; next `OBC` is 5 |
| [x] | MLR | S6 | 152 | B6 | 7859 | Dylan Green | FO | BB | Outs do not go up; next `OBC` is 4 |

The box scores currently show one inherited runner too few for the reliever in each of these three.

### 4b. `OBC` looks wrong or needs checking (inherited runners not affected)

| Done | League | Season | Game | Half | Row | Logged `OBC` | Expected | Note |
|---|---|---|---|---|---|---|---|---|
| [x] | MLR | S6 | 127 | B5 | 6608, 6609 | 2 | 0 | Bases were just cleared by a HR |
| [x] | MiLR | S3 | 1 | B1 | 11 | 4 | 5 | 2-out single: log has the runner on 1st stopping at 2nd |
| [x] | MiLR | S3 | 34 | B4 | 1548 | 5 | 1 | Both runners scored on the single before |
| [x] | MiLR | S3 | 38 | B4 | 1728 | 4 | 5 | Same as the row above |
| [x] | MiLR | S3 | 38 | B4 | 1730 | 6 | 2 | All three scored on the double before |
| [x] | MiLR | S3 | 38 | B5 | 1742 | 7 | 5 | Only one runner can be on after the single before, plus the batter |
| [x] | MiLR | S3 | 47 | B1 | 2136 | 5 | 1 | Both runners scored on the single before |
| [x] | MiLR | S3 | 51 | T5 | 2350 | 5 | 1 | The runner on 2nd scored on the single before |
| [n] | MiLR | S11 | 93 | T6 | 4907 | 1 | 2 | After caught multisteal of home: did the trailing runner stay on 1st? |

### 4c. LLR fielding errors: rule question, not necessarily a log error (inherited runners not affected)

| Done | Season | Game | Half | Row | What happens |
|---|---|---|---|---|---|
| [x] | S1 | 4 | T5 | 200–201 | 2-out error with a runner on 1st: log then has 1st+3rd (5); the code assumes one base each (4) |
| [x] | S1 | 24 | T4 | 1145–1147 | Error on a RGO with a runner on 1st and 1 out: log then has only a runner on 2nd (2); the code assumes 1st+2nd (4), and no out was recorded |

## 5. Run on the wrong player (1)

The inning total is right, so sections 1–2 did not catch it.

| Done | League | Season | Game | Half | Fix |
|---|---|---|---|---|---|
| [x] | MLR | S2 | 107 | B1 | Graham Grams has `Run` on both the BB (row 5439) and the steal (row 5440) of one trip. Remove one, and add `Run` to Sven Jorgenson's 1B (row 5441), who scored on the following 3B |
