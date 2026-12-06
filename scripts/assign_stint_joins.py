"""Step 1 of the join/leave-reason build: mark which gamelog stints (data/player_franchises.csv) began with an
MLR draft pick (docs/data/draft_history.json). A pick matches a stint when the drafted team (era abbreviation in the
draft season) is the stint's franchise and the stint starts in/after the draft season (earliest such stint).
Writes data/player_stint_joins.csv: all stints plus join_reason / join_detail (blank = not yet explained)."""
import json, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from player_franchises_from_gamelogs import franchise

ROOT = Path(__file__).resolve().parent.parent
draft = json.loads((ROOT / "docs/data/draft_history.json").read_text(encoding="utf-8"))
st = pd.read_csv(ROOT / "data/player_franchises.csv", dtype={"player_id": str})
st["join_reason"] = ""; st["join_detail"] = ""; st["leave_detail"] = ""; st["from_gamelog"] = True
unm = []; synth = []; redraft = []
for s, rounds in draft.items():
    s = int(s)
    for rd, picks in rounds.items():
        for i, p in enumerate(picks, 1):
            pid = str(p["id"]); fr = {franchise(p["team"], y)[0] for y in (s, s + 1)} - {None}
            m = st[(st.player_id == pid) & st.franchise.isin(fr) & (st.last_season >= s) & (st.join_reason == "")]  # includes a stint already running in the draft season (re-draft)
            if m.empty:
                unm.append((s, rd, i, p["team"], pid))
                # drafted team never appears in the player's gamelog stints after the draft (or no gamelog at all):
                # keep the drafted team as a stint with no games; how he left it still has to be found
                prior = st[(st.player_id == pid) & (st.first_season < s) & st.franchise.isin(fr)]
                if prior.empty:
                    synth.append((s, rd, i, p["team"], pid, sorted(fr)[0] if len(fr) == 1 else franchise(p["team"], s)[0] or sorted(fr)[0]))
                else:
                    redraft.append((s, rd, i, p["team"], pid, prior.index[-1]))
                continue
            ix = m.sort_values("first_season").index[0]
            if st.loc[ix, "first_season"] < s:   # already on the team when drafted: re-draft, split below
                redraft.append((s, rd, i, p["team"], pid, ix)); continue
            st.loc[ix, ["join_reason", "join_detail"]] = ["draft", f"S{s} R{rd} #{i} ({p['team']})"]
# Re-drafts: the player had already played for the drafting franchise. He must have left (retired / entered the draft
# again) and been re-selected, so split that stint: seasons before the draft stay as the earlier stint, the draft
# season onward is a new stint that joined by draft.
ps = pd.read_csv(ROOT / "data/player_franchise_seasons.csv", dtype={"pid": str})
extra = []
for s, rd, i, ab, pid, ix in redraft:
    row = st.loc[ix]; fr = row.franchise
    per = ps[(ps.pid == pid) & (ps.franchise == fr)]
    yrs = [int(y) for y in str(row.seasons).split()]
    old = [y for y in yrs if y < s]; new = [y for y in yrs if y >= s]
    def tally(ys): q = per[per.season.isin(ys)]; return int(q.PA.sum()), int(q.BF.sum())
    st.loc[ix, ["last_season", "seasons", "PA", "BF"]] = [max(old), " ".join(map(str, old)), *tally(old)]
    st.loc[ix, "leave_detail"] = f"left before S{s} re-draft (inferred)"
    d = row.to_dict(); d.update(join_reason="draft", join_detail=f"S{s} R{rd} #{i} ({ab}) re-draft", leave_detail="")
    if new:
        d.update(first_season=min(new), last_season=max(new), seasons=" ".join(map(str, new)), PA=tally(new)[0], BF=tally(new)[1])
    else:  # re-drafted but never played for them again
        d.update(first_season=s, last_season=s, seasons=str(s), PA=0, BF=0, from_gamelog=False)
    extra.append(d)
st = pd.concat([st, pd.DataFrame(extra)], ignore_index=True)
names = {str(a["ID"]): a["Name"] for a in json.loads((ROOT / "docs/generated/all_players.json").read_text(encoding="utf-8"))}
new = [dict(player_id=pid, player_name=names.get(pid, ""), franchise=fr, played_as=ab, first_season=s, last_season=s, seasons=str(s),
            PA=0, BF=0, join_reason="draft", join_detail=f"S{s} R{rd} #{i} ({ab})", leave_detail="", from_gamelog=False)
       for s, rd, i, ab, pid, fr in synth]
st = pd.concat([st, pd.DataFrame(new)], ignore_index=True)
st["_o"] = st.first_season + (~st.from_gamelog) * -0.5 + st.join_detail.str.contains("re-draft") * -0.0  # stable order  # undrafted-onto-gamelog draft stints sort ahead of games that season
st["_i"] = st.player_id.astype(int)
st = st.sort_values(["_i", "_o", "last_season"], kind="stable").drop(columns=["_o", "_i"]).reset_index(drop=True)
st["stint"] = st.groupby("player_id").cumcount() + 1
st.to_csv(ROOT / "data/player_stint_joins.csv", index=False)
pd.DataFrame(unm, columns=["season", "round", "pick", "team", "player_id"]).to_csv(ROOT / "data/draft_picks_unmatched.csv", index=False)
d = st[st.join_reason == "draft"]
print(f"stints explained by draft: {len(d)} of {len(st)}")
print(f"players with >=1 drafted stint: {d.player_id.nunique()} of {st.player_id.nunique()}")
print(f"players whose FIRST stint is the draft: {d[d.stint == 1].player_id.nunique()}")
print(f"re-draft splits: {len(redraft)}")
print(f"draft stints added with no games: {(~st.from_gamelog).sum()} ({st[~st.from_gamelog].player_id.nunique()} players, {len(set(st.player_id) - set(pd.read_csv(ROOT / 'data/player_franchises.csv', dtype=str).player_id))} not in gamelogs at all)")
print(f"unmatched picks: {len(unm)} of {sum(len(v) for r in draft.values() for v in r.values())}")
