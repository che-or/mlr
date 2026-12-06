"""Franchises each player appeared for, using ONLY the MLR gamelogs (regular season + playoffs).
A player 'appears' for a team when they bat (Hitter ID / Batter Team) or pitch (Pitcher ID / Pitcher Team).
Era abbreviations are translated to franchise keys via docs/data/mlr_team_history.json.
Writes data/player_franchises.csv (one row per player+franchise+stint) and data/player_franchises_summary.csv.
"""
import collections, glob, json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))


def franchise(ab, season):
    c = [k for k, eras in hist.items() for e in eras if e["abbr"] == ab and e["start"] <= season <= e["end"]]
    if len(c) != 1:
        return None, c
    return c[0], c


def main():
    rows = []
    for kind in ("mlr", "mlr_playoff"):
        for f in glob.glob(str(ROOT / f"data/raw_gamelogs/{kind}_raw_gamelog_S*.csv")):
            sn = int(re.search(r"_S(\d+)\.csv$", f).group(1))
            df = pd.read_csv(f, dtype=str)
            if df.empty:
                continue
            for role, id_c, nm_c, tm_c in (("bat", "Hitter ID", "Hitter", "Batter Team"), ("pit", "Pitcher ID", "Pitcher", "Pitcher Team")):
                s = df[[id_c, nm_c, tm_c, "Session"]].dropna(subset=[id_c, tm_c]).copy()
                s.columns = ["pid", "name", "team", "sess"]
                s["sess"] = pd.to_numeric(s["sess"], errors="coerce").fillna(0)
                s["season"], s["role"], s["post"] = sn, role, kind == "mlr_playoff"
                rows.append(s)
    d = pd.concat(rows)
    d["team"] = d["team"].str.upper().str.strip()
    d["pid"] = d["pid"].str.strip()
    d["order"] = d["post"].astype(int) * 10000 + d["sess"]  # playoffs follow the regular season
    bad = d[~d["pid"].str.fullmatch(r"\d+")]
    if len(bad):
        print("non-numeric player IDs (skipped):", bad.groupby(["pid", "name"]).size().to_dict())
    d = d[d["pid"].str.fullmatch(r"\d+")]

    keys = {}
    for (ab, sn) in d[["team", "season"]].drop_duplicates().itertuples(index=False):
        fr, c = franchise(ab, sn)
        if fr is None:
            print(f"UNMAPPED/AMBIGUOUS team {ab} S{sn}: {c}")
        keys[(ab, sn)] = fr or f"?{ab}"
    d["franchise"] = [keys[(a, s)] for a, s in zip(d["team"], d["season"])]

    names = d.groupby("pid")["name"].agg(lambda x: x.value_counts().index[0])

    # A "visit" is an unbroken run of sessions with one franchise inside one season. A player who goes A -> B -> A in a
    # single season has two visits to A (so the return becomes its own stint). If two franchises appear in the same
    # session the one he is already with wins; the other's rows are attached to its nearest visit.
    seq = d[["pid", "season", "order", "franchise"]].drop_duplicates().sort_values(["pid", "season", "order", "franchise"])
    visit_of, runs = {}, {}
    for (pid, sn), g in seq.groupby(["pid", "season"], sort=False):
        cur, ties = None, []
        for o, grp in g.groupby("order", sort=True):
            frs = list(grp["franchise"])
            if cur is not None and cur[0] in frs:
                head = cur[0]
            else:
                head = frs[0]
                n = sum(1 for k in runs.get((pid, sn, head), []))
                runs.setdefault((pid, sn, head), []).append([o, o])
                cur = (head, len(runs[(pid, sn, head)]) - 1)
            runs[(pid, sn, head)][cur[1]][1] = o
            visit_of[(pid, sn, o, head)] = cur[1]
            ties += [(o, f) for f in frs if f != head]
        for o, f in ties:
            rl = runs.setdefault((pid, sn, f), [[o, o]])
            k = min(range(len(rl)), key=lambda i: 0 if rl[i][0] <= o <= rl[i][1] else min(abs(o - rl[i][0]), abs(o - rl[i][1])))
            visit_of[(pid, sn, o, f)] = k
    d["visit"] = [visit_of[(a, b, c, e)] for a, b, c, e in zip(d["pid"], d["season"], d["order"], d["franchise"])]
    ps = (d.groupby(["pid", "season", "franchise", "visit"])
            .agg(PA=("role", lambda x: (x == "bat").sum()), BF=("role", lambda x: (x == "pit").sum()),
                 abbr=("team", lambda x: "/".join(sorted(set(x)))), first_ord=("order", "min"), last_ord=("order", "max"))
            .reset_index())
    n_ret = int((ps.visit > 0).sum())
    print(f"visits that are a return to a team within the same season: {n_ret}")
    ps.to_csv(ROOT / "data/player_franchise_seasons.csv", index=False)  # per player-season-franchise-visit tallies
    out, summ = [], []
    for pid, g in ps.groupby("pid"):
        g = g.sort_values(["season", "first_ord"])
        # stints = consecutive runs on the same franchise ordered by season (mid-season moves keep one season in both teams)
        stints = []
        for r in g.itertuples():
            if stints and stints[-1]["fr"] == r.franchise:
                s = stints[-1]; s["last"] = r.season; s["seasons"].append(r.season)
                s["PA"] += r.PA; s["BF"] += r.BF
            else:
                stints.append(dict(fr=r.franchise, first=r.season, last=r.season, seasons=[r.season], PA=r.PA, BF=r.BF, abbr=r.abbr))
        for i, s in enumerate(stints, 1):
            out.append(dict(player_id=pid, player_name=names[pid], stint=i, franchise=s["fr"], played_as=s["abbr"],
                            first_season=s["first"], last_season=s["last"], seasons=" ".join(map(str, sorted(set(s["seasons"])))),
                            PA=s["PA"], BF=s["BF"]))
        summ.append(dict(player_id=pid, player_name=names[pid], n_franchises=len({s["fr"] for s in stints}), n_stints=len(stints),
                         path=" > ".join(f"{s['fr']} (S{s['first']}" + (f"-S{s['last']}" if s['last'] != s['first'] else "") + ")" for s in stints)))
    pd.DataFrame(out).to_csv(ROOT / "data/player_franchises.csv", index=False)
    sm = pd.DataFrame(summ)
    sm["_i"] = sm["player_id"].astype(int)
    sm.sort_values("_i").drop(columns="_i").to_csv(ROOT / "data/player_franchises_summary.csv", index=False)
    print(len(sm), "players;", sm["n_franchises"].value_counts().sort_index().to_dict(), "(franchises per player)")


if __name__ == "__main__":
    main()
