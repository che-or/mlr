"""Step 3b: use the resolved S13 Discord moves (data/s13_events.csv, from parse_s13_transactions.py) to fill joins/leaves
for stints in data/player_stint_history.csv (edits that file in place; safe to re-run after fill_from_all_players_tab.py).

  sign      -> the player's stint on that team that starts in S13 gets join = free_agent ("Discord S13"); if he has no such
               stint yet (signed but no game yet) a stint with no games is added.
  trade     -> join = trade on the receiving team, leave = trade on the sending team.
  release / retire / declares FA / draft-class election -> leave of his stint on that team (the last one that began by then).
Existing sheet-sourced values are never overwritten; disagreements go to data/s13_apply_report.csv.
A retirement/election listed AFTER he was already released or declared free agency has no team to leave and is only reported.
"""
import collections, sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import time_stints as T

ROOT = Path(__file__).resolve().parent.parent
LEAVE = {"release": "released", "retire": "retired", "declares_fa": "free_agency", "draft_entry": "draft_entry"}


def main():
    h = pd.read_csv(ROOT / "data/player_stint_history.csv", dtype={"player_id": str}).fillna("")
    ev = pd.read_csv(ROOT / "data/s13_events.csv", dtype={"player_id": str}).fillna("")
    ev = ev[ev.status.isin(["exact", "confirmed"])].sort_values("tl", kind="stable")
    rows = h.to_dict("records")
    byp = collections.defaultdict(list)
    for r in rows:
        byp[r["player_id"]].append(r)
    report, stats, new = [], collections.Counter(), []
    byp_order = list(dict.fromkeys(h.player_id))

    def rep(e, what, detail=""):
        report.append(dict(player_id=e["player_id"], name=e["name"], team=e["team"], kind=e["kind"], section=e["section"], result=what, detail=detail))
        stats[what] += 1

    def at_team(stints, team, season=13):
        return [s for s in stints if T.team_match(s["franchise"], team, season)]

    # A player who left a team (declared FA / released / elected into the draft) and RE-SIGNED with it shows up as one
    # unbroken gamelog stint across S12 and S13. Split it at the season boundary so the re-signing is its own stint.
    ps = pd.read_csv(ROOT / "data/player_franchise_seasons.csv", dtype={"pid": str})
    left = collections.defaultdict(list)
    for e in ev.to_dict("records"):
        if e["kind"] in ("declares_fa", "release", "draft_entry"):
            left[(e["player_id"], e["team"])].append(e["tl"])
    for e in ev[ev.kind == "fa_sign"].to_dict("records"):
        stints = byp[e["player_id"]]
        for i, st in enumerate(stints):
            ys = sorted(int(y) for y in str(st["seasons"]).split()) if str(st["seasons"]).strip() else []
            if (st["from_gamelog"] in (True, "True") and T.team_match(st["franchise"], e["team"], 13) and ys and ys[0] <= 12 < ys[-1]
                    and (any(t < e["tl"] for t in left[(e["player_id"], e["team"])]) or st["leave_reason"] == "retired")):
                gap_retired = st["leave_reason"] == "retired" and not any(t < e["tl"] for t in left[(e["player_id"], e["team"])])
                old, new_ = [y for y in ys if y <= 12], [y for y in ys if y >= 13]
                q = ps[(ps.pid == e["player_id"]) & (ps.franchise == st["franchise"])]
                tally = lambda yy: (int(q[q.season.isin(yy)].PA.sum()), int(q[q.season.isin(yy)].BF.sum()))
                b = dict(st)
                st.update(last_season=max(old), seasons=" ".join(map(str, old)), PA=tally(old)[0], BF=tally(old)[1])
                if not gap_retired:                 # he left and re-signed: the Discord leave fills the old part
                    st.update(leave_reason="", leave_detail="", leave_source="")
                b.update(first_season=min(new_), seasons=" ".join(map(str, new_)), PA=tally(new_)[0], BF=tally(new_)[1], join_reason="", join_detail="", join_source="",
                         sheet_note="split from one gamelog stint: left in the S12 offseason and re-signed (Discord S13)" if not gap_retired
                         else "split from one gamelog stint: retired, then signed again in S13 (Discord S13)")
                if gap_retired:                     # the sheet's retirement belongs to the earlier part only
                    b.update(leave_reason="", leave_detail="", leave_source="")
                stints.insert(i + 1, b); stats["stints split (left and re-signed)"] += 1
                break
    # A person told us a gamelog stint was really two (e.g. retired, then re-signed by the same team): split it between seasons.
    sp = ROOT / "data/manual_splits.csv"
    if sp.exists():
        for m in pd.read_csv(sp, dtype=str).fillna("").to_dict("records"):
            stints = byp[m["player_id"]]
            for i, st in enumerate(stints):
                ys = sorted(int(y) for y in str(st["seasons"]).split()) if str(st["seasons"]).strip() else []
                cut = int(m["split_after_season"])
                if st["franchise"] == m["franchise"] and str(st["first_season"]) == m["first_season"] and ys and ys[0] <= cut < ys[-1]:
                    old, new_ = [y for y in ys if y <= cut], [y for y in ys if y > cut]
                    q = ps[(ps.pid == m["player_id"]) & (ps.franchise == st["franchise"])]
                    tally = lambda yy: (int(q[q.season.isin(yy)].PA.sum()), int(q[q.season.isin(yy)].BF.sum()))
                    b = dict(st)
                    st.update(last_season=max(old), seasons=" ".join(map(str, old)), PA=tally(old)[0], BF=tally(old)[1])
                    b.update(first_season=min(new_), seasons=" ".join(map(str, new_)), PA=tally(new_)[0], BF=tally(new_)[1], join_reason="", join_detail="",
                             join_source="", sheet_note="split from one gamelog stint (user): " + m["note"])
                    st.update(leave_reason=st["leave_reason"])      # the original leave (e.g. the later draft entry) stays with the LAST part only
                    if m.get("old_leave"):
                        if not m.get("last_keeps_leave"):          # default: the later part's leave comes from elsewhere; 'yes' = the original leave belongs to it
                            b.update(leave_reason="", leave_detail="", leave_source="")
                        st.update(leave_reason=m["old_leave"], leave_detail=m["old_leave_detail"], leave_source="user")
                    stints.insert(i + 1, b); stats["stints split by hand"] += 1
                    break
    for e in ev.to_dict("records"):
        pid, stints = e["player_id"], byp[e["player_id"]]
        label = f"Discord: {e['section']}"
        if e["kind"] in ("fa_sign", "trade", "waiver_claim"):
            tm = e["team"]
            cand = [s for s in at_team(stints, tm) if s["first_season"] >= 13 or (s["first_season"] >= 12 and not s["from_gamelog"])]
            reason = {"fa_sign": "free_agent", "waiver_claim": "waiver_claim"}.get(e["kind"], "trade")
            detail = f"Signed S13 ({e['section']})" if e["kind"] == "fa_sign" else f"Claimed off waivers S13 ({e['section']})" if e["kind"] == "waiver_claim" else f"Trade S13 from {e['from_team']} ({e['section']})"
            s = next((c for c in cand if c["join_reason"] in ("", reason) and c["join_source"] in ("", "Discord S13")), None)
            if s is None and cand and any(c["join_reason"] == reason for c in cand):
                rep(e, "join already set (same reason)"); continue
            if s is None and cand:
                c = cand[0]
                rep(e, "join disagrees with existing", f"{c['franchise']} S{c['first_season']}: {c['join_reason']} ({c['join_detail']}) vs {reason}")
                s = None
            elif s is None:
                n = dict(player_id=pid, player_name=stints[0]["player_name"] if stints else e["name"], stint=0, franchise=_fr(tm), played_as=tm, first_season=13,
                         last_season=13, seasons="13", PA=0, BF=0, from_gamelog=False, join_reason=reason, join_detail=detail, join_source="Discord S13",
                         leave_reason="", leave_detail="", leave_source="", sheet_note="stint from Discord S13 only (no games yet)")
                for k in stints[0] if stints else {}:
                    n.setdefault(k, "")
                stints.append(n); new.append(n); rep(e, "stint added (no games yet)")
                s = n
                continue
            else:
                if s["join_reason"] == "":
                    s["join_reason"], s["join_detail"], s["join_source"] = reason, detail, "Discord S13"
                    rep(e, "join filled")
                else:
                    rep(e, "join already set (same reason)")
            if e["kind"] == "trade" and e["from_team"]:
                src = [c for c in at_team(stints, e["from_team"]) if c is not s]
                c = src[-1] if src else None
                if c is not None and c["leave_reason"] == "":
                    c["leave_reason"], c["leave_detail"], c["leave_source"] = "trade", detail, "Discord S13"
                    rep(dict(e, team=e["from_team"]), "leave filled (trade)")
        else:
            tm = e["team"]
            if tm == "FA":
                rep(e, "from free-agent pool: no team to leave"); continue
            limit = 12 if float(e["tl"]) < 12.6 else 13   # draft / spring training / in-season moves can end a stint that began with the S13 draft      # an offseason move ends a stint that began by S12, not a later S13 one
            cand = [s for s in at_team(stints, tm) if s["first_season"] <= limit]
            if not cand:
                rep(e, "no stint with that team", "; ".join(f"{s['franchise']} S{s['first_season']}-{s['last_season']}" for s in stints)); continue
            s = cand[-1]
            reason, detail = LEAVE[e["kind"]], {"release": f"Released S13 ({e['section']})", "retire": f"Retired S13 ({e['section']})",
                                                 "declares_fa": "declared free agency (S12 offseason)", "draft_entry": "elected to join the S13 draft class"}[e["kind"]]
            if s["leave_reason"] == "":
                s["leave_reason"], s["leave_detail"], s["leave_source"] = reason, detail, "Discord S13"
                rep(e, "leave filled")
            elif s["leave_source"] == "Discord S13":
                rep(e, "no team to leave", f"already left as {s['leave_reason']} ({s['leave_detail']}) earlier in the same offseason")
            elif s["leave_reason"] == reason:
                rep(e, "leave already set (same reason)")
            else:
                rep(e, "leave disagrees with existing", f"{s['franchise']} S{s['first_season']}-{s['last_season']}: {s['leave_reason']} ({s['leave_detail']}) vs {reason}")
    mj = ROOT / "data/manual_joins.csv"                   # joins a person told us directly (never overwrite existing values)
    if mj.exists():
        for m in pd.read_csv(mj, dtype=str).fillna("").to_dict("records"):
            for s in byp[m["player_id"]]:
                if s["franchise"] == m["franchise"] and str(s["first_season"]) == m["first_season"] and (s["join_reason"] == "" or m.get("overwrite"))                         and (not m.get("from_gamelog") or str(s["from_gamelog"]) == m["from_gamelog"])                         and (not m.get("stint") or str(s["stint"]) == m["stint"]):
                    s["join_reason"], s["join_detail"], s["join_source"] = m["join_reason"], m["join_detail"], "user"
                    stats["manual join filled"] += 1
    # A game-played adjustment (pinch hit / fielding replacement / pitcher who never batted) puts a player with a team in a
    # season with no gamelog PA. If his stint with that team ended the season before, it really ran into that season.
    ga = ROOT / "data/game_played_adjustments.csv"
    if ga.exists():
        import re
        for a in pd.read_csv(ga, dtype=str).fillna("").query("League == 'MLR'").to_dict("records"):
            sn = int(re.match(r"\d+", a["Season"]).group())
            st = byp.get(a["ID"], [])
            if any(T.team_match(x["franchise"], a["Team"], sn) and int(x["first_season"]) <= sn <= int(x["last_season"]) for x in st):
                continue
            prev = [x for x in st if T.team_match(x["franchise"], a["Team"], sn) and int(x["last_season"]) == sn - 1]
            if prev:
                x = prev[-1]
                x["last_season"] = sn
                x["seasons"] = " ".join(map(str, sorted({*map(int, str(x["seasons"]).split()), sn})))
                x["sheet_note"] = (str(x["sheet_note"]) + "; " if x["sheet_note"] else "") + f"extended to S{sn} (game-played adjustment, no PA)"
                stats["stint extended to a 0-PA season"] += 1
    mv = ROOT / "data/manual_moves.csv"                   # put one stint right after another (history stint numbers)
    if mv.exists():
        for m in pd.read_csv(mv, dtype=str).fillna("").to_dict("records"):
            st = byp[m["player_id"]]
            mine = next((x for x in st if str(x["stint"]) == m["stint"]), None)
            if mine is not None:
                st.remove(mine)
                k = next(i for i, x in enumerate(st) if str(x["stint"]) == m["after_stint"])
                st.insert(k + 1, mine); stats["stint moved"] += 1
    mr = ROOT / "data/manual_removed_stints.csv"           # stints that never happened (e.g. a player pulled from a trade)
    if mr.exists():
        for m in pd.read_csv(mr, dtype=str).fillna("").to_dict("records"):
            keep = [s for s in byp[m["player_id"]] if not (s["franchise"] == m["franchise"] and str(s["first_season"]) == m["first_season"])]
            stats["stint removed"] += len(byp[m["player_id"]]) - len(keep)
            byp[m["player_id"]] = keep
    ms = ROOT / "data/manual_stints.csv"                  # stints with no games (never in a gamelog); optional leave columns
    if ms.exists():
        cols = list(h.columns)
        for m in pd.read_csv(ms, dtype=str).fillna("").to_dict("records"):
            st = byp[m["player_id"]]
            if not m.get("force") and any(s["franchise"] == m["franchise"] and str(s["first_season"]) == m["first_season"] and (s["join_detail"] == m["join_detail"] or s["join_source"] != "user") for s in st):
                continue
            n = {k: "" for k in cols}
            n.update(player_id=m["player_id"], player_name=(st[0]["player_name"] if st else m.get("player_name", "")), franchise=m["franchise"],
                     played_as=m["franchise"], first_season=int(m["first_season"]), last_season=int(m["first_season"]), seasons=m["first_season"],
                     PA=0, BF=0, from_gamelog=False, join_reason=m["join_reason"], join_detail=m["join_detail"], join_source="user",
                     leave_reason=m.get("leave_reason", ""), leave_detail=m.get("leave_detail", ""), leave_source="user" if m.get("leave_reason") else "",
                     sheet_note=m["note"])
            ins = m.get("insert", "")
            if ins.startswith("after_stint:"):
                pos = next(i for i, x in enumerate(st) if str(x["stint"]) == ins.split(":")[1]) + 1
            else:
                pos = 0 if ins == "first" else next((i for i, x in enumerate(st) if int(x["first_season"]) > int(m["first_season"])), len(st))   # keep seasons in order
            st.insert(pos, n); stats["manual stint added"] += 1
            if m["player_id"] not in byp_order:
                byp_order.append(m["player_id"])
    ml = ROOT / "data/manual_leaves.csv"
    if ml.exists():
        for m in pd.read_csv(ml, dtype=str).fillna("").to_dict("records"):
            for s in byp[m["player_id"]]:
                if s["franchise"] == m["franchise"] and str(s["first_season"]) == m["first_season"] and (s["leave_reason"] == "" or m.get("overwrite"))                         and (not m.get("from_gamelog") or str(s["from_gamelog"]) == m["from_gamelog"])                         and (not m.get("stint") or str(s["stint"]) == m["stint"]):
                    s["leave_reason"], s["leave_detail"], s["leave_source"] = m["leave_reason"], m["leave_detail"], "user"
                    stats["manual leave filled"] += 1
    out = [r for p in byp_order for r in byp[p]]
    for p in {r["player_id"] for r in out}:
        pass
    res = pd.DataFrame(out)
    res["stint"] = res.groupby("player_id", sort=False).cumcount() + 1
    res.to_csv(ROOT / "data/player_stint_history.csv", index=False)
    pd.DataFrame(report).to_csv(ROOT / "data/s13_apply_report.csv", index=False)
    print(len(res), "stints", f"(+{len(new)} added)")
    for k, v in sorted(stats.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")


def _fr(team):
    for k, eras in T.HIST.items():
        for e in eras:
            if e["abbr"] == team and e["start"] <= 13 <= e["end"]:
                return k
    return team


if __name__ == "__main__":
    main()
