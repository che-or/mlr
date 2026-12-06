"""Chronological transaction log built ONLY from the finished stint log (data/player_stint_times.csv, which carries
data/player_stint_history.csv plus each stint's start/end time). No sheet tab is read.

One row per player move. A trade or an external-GM move is one row (from_team -> to_team); every other join/leave of a
stint is its own row. Rows are sorted by time, and `transaction_id` is a fresh 1..N index in that order.

Columns
  transaction_id   1..N in chronological order (re-indexed; the old sheet-derived numbering is not used)
  season           season the move takes effect in (an offseason after S5 is season 6, the S6 draft is season 6)
  period           regular | offseason | draft | preseason
  session_num      in-season session (0 otherwise)
  window           offseason only: pre-FA (releases/retirements/elections) | free agency
  when_label       the stint log's own label: S2.9, S5 offseason (= after S5), S6 draft, S6 preseason
  timeline         numeric sort key (N+session/100; offseason after N = N+0.5/0.51; draft = N-1+0.6; preseason = N-1+0.65)
  transaction_type draft | free_agent | trade | claim | external_gm | release | retirement | free_agency | draft_entry |
                   gm_stepdown | memorial_roster
  player_id, player_name
  from_team, to_team   franchise keys exactly as in the stint log;  from_abbr, to_abbr = the abbreviation in use then
  trade_id         our own id T1..Tn in chronological order (one trade = several rows with the same id);
                   legacy_trade_id = the old sheet number where one existed
  draft_round, draft_pick, draft_season   (draft rows)
  is_resign        free_agent row: the player is signing again with the team he had just left
  after_retirement free_agent row: the player's previous stint ended in retirement
  detail           the stint log's join/leave wording; from_stint/to_stint = the player's stint numbers in
                   data/player_stint_history.csv
"""
import json, re, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
HIST = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))
PRIO = {"draft_entry": 0, "retirement": 1, "free_agency": 1, "gm_stepdown": 2, "release": 3, "external_gm": 4, "trade": 5,
        "claim": 6, "draft": 7, "free_agent": 8, "memorial_roster": 9}
LEAVE_TYPE = {"released": "release", "retired": "retirement", "free_agency": "free_agency", "draft_entry": "draft_entry",
              "gm_stepdown": "gm_stepdown", "memorial_roster": "memorial_roster", "trade": "trade", "external_gm": "external_gm"}


def abbr(franchise, season):
    for e in HIST.get(franchise, []):
        if e["start"] <= season <= e["end"]:
            return e["abbr"]
    eras = HIST.get(franchise, [])
    return eras[-1]["abbr"] if eras else franchise


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def when(row, side):
    """(season, period, session_num, window, label, tl) of a stint start/end."""
    ph, tl, lab = row[f"{side}_phase"], f(row[f"{side}_tl"]), row[f"{side}_label"]
    if tl is None:
        return None
    ses = int(f(row[f"{side}_session"]) or 0)
    sea = int(f(row[f"{side}_season"]))
    period = {"in-season": "regular"}.get(ph, ph)
    win = ""
    if ph == "offseason":
        frac = round(tl - int(tl), 3)
        win = "free agency" if abs(frac - 0.51) < 0.002 else "pre-FA"
        if abs(frac - 0.505) < 0.002:
            win = "declaration"
    return sea, period, ses if ph == "in-season" else 0, win, lab, tl


def tid(detail):
    m = re.search(r"#(\w+)", str(detail))
    return m.group(1) if m else ""


def main():
    t = pd.read_csv(ROOT / "data/player_stint_times.csv", dtype=str).fillna("")
    rows = []

    def emit(pid, name, typ, tm, frm="", to="", frm_fr_season=None, to_fr_season=None, **kw):
        sea, per, ses, win, lab, tl = tm if tm else (None, "", 0, "", "", None)
        rows.append(dict(season=sea, period=per, session_num=ses, window=win, when_label=lab, timeline=tl, transaction_type=typ,
                         player_id=pid, player_name=name, from_team=frm, to_team=to,
                         from_abbr=abbr(frm, frm_fr_season) if frm else "", to_abbr=abbr(to, to_fr_season) if to else "", **kw))

    for pid, g in t.groupby("player_id", sort=False):
        L = g.to_dict("records")
        for i, s in enumerate(L):
            prev = L[i - 1] if i else None
            st_tm, st_tl = when(s, "start"), f(s["start_tl"])
            pe_tl = f(prev["end_tl"]) if prev else None
            fs, ls = int(s["first_season"]), int(s["last_season"])
            pls = int(prev["last_season"]) if prev else None
            paired = (prev is not None and prev["leave_reason"] in ("trade", "external_gm") and s["join_reason"] == prev["leave_reason"]
                      and pe_tl is not None and st_tl is not None and abs(pe_tl - st_tl) < 1e-6)
            if paired:
                typ = prev["leave_reason"]
                emit(pid, s["player_name"], typ, st_tm, prev["franchise"], s["franchise"], pls, fs, trade_id=tid(s["join_detail"]) or tid(prev["leave_detail"]),
                     detail=f"{prev['leave_detail']} | {s['join_detail']}", from_stint=prev["stint"], to_stint=s["stint"])
            else:
                if prev is not None and prev["leave_reason"]:
                    lt = LEAVE_TYPE[prev["leave_reason"]]
                    emit(pid, prev["player_name"], lt, when(prev, "end"), prev["franchise"], "", pls, None,
                         trade_id=tid(prev["leave_detail"]) if lt == "trade" else "", detail=prev["leave_detail"], from_stint=prev["stint"])
                jr = s["join_reason"]
                kw = dict(detail=s["join_detail"], to_stint=s["stint"])
                if jr == "draft":
                    m = re.match(r"S(\d+) R(\d+) #(\d+)", s["join_detail"])
                    emit(pid, s["player_name"], "draft", st_tm, "", s["franchise"], None, fs, draft_season=m.group(1) if m else "",
                         draft_round=m.group(2) if m else "", draft_pick=m.group(3) if m else "", **kw)
                elif jr == "free_agent":
                    emit(pid, s["player_name"], "free_agent", st_tm, "", s["franchise"], None, fs,
                         is_resign=bool(prev and prev["franchise"] == s["franchise"]),
                         after_retirement=bool(prev and prev["leave_reason"] == "retired"), **kw)
                elif jr == "trade":
                    m = re.search(r"from (\w+)", s["join_detail"])
                    emit(pid, s["player_name"], "trade", st_tm, "", s["franchise"], None, fs, trade_id=tid(s["join_detail"]),
                         note=f"unpaired trade join; came from {m.group(1)}" if m else "unpaired trade join", **kw)
                elif jr == "waiver_claim":
                    frm = prev["franchise"] if prev and prev["leave_reason"] == "released" and pe_tl is not None and st_tl is not None and abs(pe_tl - st_tl) < 1e-6 else ""
                    emit(pid, s["player_name"], "claim", st_tm, frm, s["franchise"], pls if frm else None, fs, **kw)
                elif jr == "external_gm":
                    emit(pid, s["player_name"], "external_gm", st_tm, "", s["franchise"], None, fs, note="hired as external GM; no previous team", **kw)
                else:
                    raise SystemExit(f"unknown join reason {jr!r} for {pid}")
        last = L[-1]
        if last["leave_reason"]:
            lt = LEAVE_TYPE[last["leave_reason"]]
            emit(pid, last["player_name"], lt, when(last, "end"), last["franchise"], "", int(last["last_season"]), None,
                 trade_id=tid(last["leave_detail"]) if lt == "trade" else "", detail=last["leave_detail"], from_stint=last["stint"],
                 note="date not recorded in the stint log" if lt == "memorial_roster" and not last["end_tl"] else "")

    d = pd.DataFrame(rows)
    for c in ("trade_id", "draft_round", "draft_pick", "draft_season", "note", "detail", "from_stint", "to_stint"):
        if c not in d:
            d[c] = ""
    for c in ("is_resign", "after_retirement"):
        d[c] = d[c].where(d[c].notna(), "")
    d["_prio"] = d.transaction_type.map(PRIO)
    d["_rank"] = d.groupby(["player_id", "timeline"], sort=False).cumcount()      # keep one player's own events in order
    d["_tl"] = d.timeline.fillna(1e9)                                              # undated rows go last
    d["_pid"] = d.player_id.astype(int)
    d["_tid"] = d.trade_id.astype(str)
    d = d.sort_values(["_tl", "_rank", "_prio", "_tid", "_pid"], kind="stable").reset_index(drop=True)
    d.insert(0, "transaction_id", range(1, len(d) + 1))
    # Our own trade ids, numbered T1.. in chronological order. Rows belong to one trade if they share a legacy trade number;
    # trades with no legacy number are grouped by moment + the two teams involved.
    d["legacy_trade_id"] = d.trade_id
    new, ids = {}, []
    for r in d.itertuples():
        if r.transaction_type != "trade":
            ids.append(""); continue
        key = ("L", r.legacy_trade_id) if r.legacy_trade_id else ("N", r.timeline, tuple(sorted([r.from_team, r.to_team])))
        if key not in new:
            new[key] = f"T{len(new) + 1}"
        ids.append(new[key])
    d["trade_id"] = ids
    cols = ["transaction_id", "season", "period", "session_num", "window", "when_label", "timeline", "transaction_type", "player_id",
            "player_name", "from_team", "to_team", "from_abbr", "to_abbr", "trade_id", "legacy_trade_id", "draft_season", "draft_round", "draft_pick",
            "is_resign", "after_retirement", "detail", "from_stint", "to_stint", "note"]
    d = d[cols]
    d["season"] = d.season.astype("Int64")
    out = ROOT / "data/transaction_log_final.csv"
    d.to_csv(out, index=False)
    print(len(d), "rows ->", out)
    print(d.transaction_type.value_counts().to_dict())


if __name__ == "__main__":
    main()
