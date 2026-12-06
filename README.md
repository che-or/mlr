# MLR Reference

This repository contains a suite of Python scripts designed for analyzing and viewing statistics from the MLR (Major League Redditball). It allows users to load game data from Google Sheets, process it, and generate detailed player statistics, leaderboards, team stats, and a glossary of terms.

## Web Application Interface

This project now includes a web-based interface to view all player stats, leaderboards, team statistics, and a glossary in a user-friendly format.

### Features:
- **Player Stats:** Comprehensive hitting and pitching statistics for individual players, including career and seasonal breakdowns.
- **Team Stats:** View team standings and individual player statistics per team for each season.
- **Leaderboards:** Dynamic leaderboards for various batting and pitching statistics, with filters for season and team.
- **Glossary:** Definitions and explanations for various baseball statistics and terms, including run expectancy matrices.

### Application Pages
The web application provides several pages to explore the data:
- **Home (`#/home`):** A landing page that welcomes users and showcases featured players and teams.
- **Player Stats (`#/stats`):** A searchable page for individual player statistics, showing detailed batting and pitching data.
- **Team Stats (`#/team-stats`):** Displays season-by-season standings and allows drilling down into team-specific stats.
- **Leaderboards (`#/leaderboards`):** Provides all-time and single-season leaderboards for a wide variety of statistical categories.
- **Awards (`#/awards`):** A page to view season-by-season award winners.
- **Hall of Fame (`#/hof`):** View the members of the Hall of Fame.
- **Draft History (`#/draft`):** Season-by-season draft picks for MLR.
- **Transactions (`#/transactions`):** Every draft pick, signing, trade, release, retirement and more, in chronological order, built from `data/transaction_log.csv`. `#/transactions?season=12&session=3&type=trade` shows one season, session (`offseason`, `draft`, `preseason` or `1`-`N`) and move type (`draft`, `signing`, `trade`, `release`, `retirement`, `free_agency`, `draft_entry`, `gm`, `memorial`); every part is optional. The same moves also appear at the bottom of a player's MLR stats page.
- **Single-Game Records (`#/single-game-records`):** All-time single-game record holders for batting and pitching stats for all leagues.
- **Streaks (`#/streaks`):** MLR all-time and active streak records for hitting, on-base, scoreless innings, and more.
- **Scores (`#/scores`):** Box scores, built by `scripts/generate_box_scores.py`. `#/scores?league=mlr&season=S12&session=3` lists one session's games (the latest session if `session` is omitted, or `session=first` for the earliest). `#/scores?league=mlr&season=S12&game=12001` shows a single game. `league` is one of `mlr`, `mlr_playoff`, `milr`, `milr_playoff`, `fcb`, `gib`, `eco`, `npr`, `llr` or `wbc`.
- **Player Comparison (`#/compare`):** Compare up to 4 players.
- **Glossary (`#/glossary`):** A reference for advanced stats and terminology used in the application.

### Running the Web App

1.  **Generate the Data:**
    First, run the data generation script from the root directory. This script processes all the raw data and creates the JSON files needed by the web app.
    ```bash
    python scripts/generate_web_data.py
    ```

2.  **Start the Web Server:**
    Navigate to the `docs` directory and start a local web server. The simplest way is to use Python's built-in module.
    ```bash
    cd docs
    python -m http.server
    ```

3.  **View the App:**
    Open your web browser and navigate to `http://localhost:8000` (or the address shown in your terminal).

### Lineup Entry App (local only)

A separate local app for entering and checking game lineups (positions, substitution innings and batting-order slots). It is not part of the deployed site. Start it from the root directory and open `http://127.0.0.1:8777` (pass a port number as an argument to change it):

```bash
python scripts/lineup_entry/server.py
```

It pre-fills everything it can from `data/raw_gamelogs/` and saves one file per league-season to `data/game_lineups/{league}_S{season}.csv`. Before each save replaces a file, it copies the old version to `data/lineup_backups/{league}_S{season}/` (git-ignored, newest 30 kept). On startup it also refreshes the Reddit game-thread links and the game-played adjustments sheet.

The server only listens on `127.0.0.1`. Its endpoints:

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `/` | | The app page (`scripts/lineup_entry/index.html`) |
| GET | `/api/leagues` | | `{leagues, pos_names}`: the seasons available per league, and the position-code names |
| GET | `/api/games` | `league`, `season` | One entry per game: `game_id`, `session`, `away`, `home`, `saved`, `status` (`unsaved`, `ok`, `irregular` or `review`), `issues` and `has_thread` |
| GET | `/api/game` | `league`, `season`, `game_id` | Everything the editor needs for one game: the lineup pre-filled from the log, the saved lineup and the rosters |
| GET | `/api/sheet_problems` | `league`, `season` | Game-played adjustment rows for that season that match no game in the gamelog |
| GET | `/api/refresh_links` | | Re-downloads the Reddit links and game-played adjustments sheets. Returns `{error_message}`, empty on success |
| POST | `/api/check` | JSON game payload | Runs the lineup rule check without saving |
| POST | `/api/derive` | JSON `{league, season, game_id, side, anchors}` | Re-derives one team's batting slots from the log, given the positions you have confirmed (`anchors`) |
| POST | `/api/save` | JSON game payload | Validates, then saves. Returns `{ok, errors}`; nothing is written if there are errors |

Any other path returns 404, and a failed request returns `{error}` with status 500.

### Transaction Log

`data/transaction_log.csv` is the source of truth for MLR transactions. It is edited by hand; no script rebuilds it. `scripts/generate_transactions.py` (run by `generate_web_data.py`) turns it into `docs/generated/transactions.json` for the Transactions page and the player pages. One row is one move, in chronological order:

| Column | Meaning |
|---|---|
| `transaction_id` | 1 to N in order. Renumber when inserting rows. |
| `season`, `period`, `session_num`, `window` | When the move belongs. `season` is the season the move leads into (the offseason after S5 is season 6, and the S6 draft and preseason are season 6). `period` is `regular`, `offseason`, `draft` or `preseason`. `window` is `pre-FA`, `declaration` or `free agency` for offseason rows. |
| `when_label`, `timeline` | Display label (`S2.9`, `S5 offseason` = after S5, `S6 draft`) and a numeric sort key. |
| `transaction_type` | `draft`, `free_agent`, `claim`, `trade`, `external_gm`, `release`, `retirement`, `free_agency`, `draft_entry`, `gm_stepdown`, `memorial_roster`, `trade_asset` or `trade_note`. |
| `player_id`, `player_name` | The player. Blank on `trade_asset` and `trade_note` rows. |
| `from_team`, `to_team`, `from_abbr`, `to_abbr` | Franchise keys from `docs/data/mlr_team_history.json`, and the abbreviation in use that season. |
| `trade_id` | One trade is every `trade`, `trade_asset` and `trade_note` row sharing an id (`T1`, `T2`, ...). `legacy_trade_id` is the old sheet number. |
| `draft_season`, `draft_round`, `draft_pick`, `overall_pick` | Draft rows. |
| `is_resign`, `after_retirement` | `free_agent` rows: signing again with the team just left, or coming out of retirement. |
| `asset` | Text of a `trade_asset` (a draft pick, considerations or PTBNL changing hands, with `from_team` and `to_team`) or a `trade_note`. A linked player is written `[[player_id|Name]]`. |

A `trade_note` starting "Fulfills the ... from the ..." makes its trade read as "A sends X to B to complete ...". Regenerate the page data after editing with `python scripts/generate_transactions.py`.

### Deploying to GitHub Pages

Since the web application is built with static files (HTML, CSS, JS), it can be easily hosted on GitHub Pages.

Deployment is automated via `.github/workflows/deploy-pages.yml`: any push to `main` that changes files under `docs/` (including the nightly automated data update) triggers a GitHub Actions build/deploy of the `docs/` folder. It can also be run manually from the Actions tab ("Deploy Pages" → "Run workflow").

In the repository's settings, under the "Pages" section, the source must be set to "GitHub Actions" (not "Deploy from a branch").

## Scripts Overview
- **`scripts/add_re_column.py`**: Adds a Run Expectancy to the gamelogs based on a season's RE Matrix.
- **`scripts/add_war_columns.py`**: Adds batter WAR and pitcher WAR columns to the gamelogs.
- **`scripts/calculate_fip_constant.py`**: Calculates season FIP Constants.
- **`scripts/calculate_pitching_neutrals.py`**: Calculates nER, nIP, lgnER, and lgnIP.
- **`scripts/calculate_re_matrix.py`**: Calculate the Run Expectancy Matrix for a season.
- **`scripts/create_subrows.py`**: Creates combined season stats for players that played for multiple teams in a single season.
- **`scripts/determine_pitcher_decisions.py`**: Determines W, L, SV, BS, HLD, GS, GF, CG, and SHO for each game.
- **`scripts/download_gamelogs.py`**: Downloads gamelogs from Google Sheets.
- **`scripts/generate_box_scores.py`**: Generates the box score data used by the Scores page.
- **`scripts/generate_draft_history.py`**: Fetches MLR Draft History from Google Sheets and writes `docs/data/draft_history.json`.
- **`scripts/generate_playoff_brackets.py`**: Generates the playoff bracket data used on the team stats page.
- **`scripts/generate_transactions.py`**: Generates `docs/generated/transactions.json` from `data/transaction_log.csv` for the Transactions page.
- **`scripts/generate_web_data.py`**: Generates the JSON statistic content the site uses. This script runs automatically every night to keep the site up to date.
- **`scripts/get_hitting_stats.py`**: Calculates hitting stats.
- **`scripts/get_pitching_stats.py`**: Calculates pitching stats.
- **`scripts/get_player_names.py`**: Creates a list of players and their basic player info.
- **`scripts/get_single_game_achievements.py`**: Finds single-game achievements (no-hitters, cycles, triangles, multi-HR games).
- **`scripts/get_single_game_stats.py`**: Calculates single-game and single-season record stats for batting and pitching.
- **`scripts/get_streak_records.py`**: Calculates all-time and active streak records for hitting, on-base, scoreless innings, and more.
- **`scripts/lineup_entry/server.py`**: Local lineup entry app (see above).
- **`scripts/load_gamelogs.py`**: Loads gamelogs
- **`scripts/runner_attribution.py`**: Adds Manfred runners and trailing runner stolen bases to the gamelogs for easier stat calculations
- **`scripts/simulate_inning.py`**: Simulates a gamelog inning.
- **`scripts/simulate_runners.py`**: Simulates a single play.
- **`scripts/update_glossary_re_matrix.py`**: Updates the RE24 glossary entry with the latest MLR RE matrix.

## Maintenance Information

The site requires maintenance, mostly at the beginning of seasons.

- **`data/gamelog_links.csv`** needs to be updated for the new seaons. Make sure to updated the 'Active' column for newly inactive seasons. It's not required, but it is good practice to move the source of gamelogs and player types for completed seasons to an archive.
- **`docs/data/mlr_awards.json`** needs to be updated to include the previous season's MLR awards, all-stars, and Hall of Famers.
- **`docs/data/milr_awards.json`** needs to be updated with the season's MiLR All-Star/GM picks.
- **`docs/data/draft_history.json`** needs to be updated with the season's draft picks by running `scripts/generate_draft_history.py`.
- **`docs/data/*_divisions`** needs to be updated with season division structure
- **`docs/data/*_team_history`** needs to be updated with the season's teams, abbreviation, and logo
- **`docs/img/*`** needs to be updated with any new logos as `.svg.` files. MLR league logos live in `docs/img/mlb_logos/` (real-life MLB) and `docs/img/mlr_logos/` (MLR's own, versioned `ABBR<N>`); `mlr_team_history.json` eras carry `logo_*` (MLB) and optional `mlr_logo_*` fields.