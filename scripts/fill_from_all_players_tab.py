"""Step 2: fill how each stint began / ended using ONLY the ALL PLAYERS tab of the community sheet
(data/sheet_all_players.csv = gid 1243447085, the final 'Acquired'/'Lost' column blocks, which already include the
sheet's OVERRIDE columns).
Input : data/player_stint_joins.csv (gamelog stints + draft-history joins; from assign_stint_joins.py)
Output: data/player_stint_history.csv, data/player_stint_sheet_issues.csv
Sheet rows are aligned to gamelog stints by player + franchise key + season range. A sheet row with no gamelog stint
becomes a stint with no games (from_gamelog=False). A gamelog stint covered by several sheet rows is split by season
when the seasons separate cleanly. Existing draft-history joins are never overwritten; disagreements are flagged."""
import csv, collections, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ACQ = {47: "draft", 48: "free_agent", 49: "trade", 50: "external_gm", 51: "waiver_claim"}
LOST = {52: "free_agency", 53: "gm_stepdown", 54: "trade", 55: "external_gm", 56: "draft_entry", 57: "released",
        58: "retired", 59: "gm_stepdown", 60: "memorial_roster"}


def cells(row, spec):
    row = row + [""] * (61 - len(row))
    return [(k, row[i].strip()) for i, k in spec.items() if row[i].strip()]


def fmt(found):
    return ("", "") if not found else (" + ".join(k for k, _ in found), " + ".join(v for _, v in found))


def main():
    sheet = collections.defaultdict(list)
    for r in list(csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")))[2:]:
        if r and r[0].isdigit():
            sheet[r[0]].append(dict(name=r[1], fr=r[2].strip(), f=int(r[5]) if r[5].isdigit() else None,
                                    l=int(r[7]) if r[7].isdigit() else None, acq=cells(r, ACQ), lost=cells(r, LOST)))
    st = pd.read_csv(ROOT / "data/player_stint_joins.csv", dtype={"player_id": str})
    ps = pd.read_csv(ROOT / "data/player_franchise_seasons.csv", dtype={"pid": str})
    for c in ("join_source", "leave_reason", "leave_source", "sheet_note"):
        st[c] = ""
    st["leave_detail"] = st["leave_detail"].fillna("")
    st["join_reason"] = st["join_reason"].fillna(""); st["join_detail"] = st["join_detail"].fillna("")
    st.loc[st.join_reason == "draft", "join_source"] = "draft history"
    st.loc[st.leave_detail != "", ["leave_reason", "leave_source"]] = ["draft_entry", "inferred from re-draft"]
    st["seasons"] = st["seasons"].fillna("").astype(str)
    issues, out, stats = [], [], collections.Counter()

    def yrs(r):
        return {int(y) for y in str(r.seasons).split()} if str(r.seasons).strip() else set(range(r.first_season, r.last_season + 1))

    def overlap(sr, m):
        if sr["f"] is None or sr["l"] is None: return False
        ys = yrs(m)
        return any(sr["f"] <= y <= sr["l"] for y in ys)

    def pick_mine(m):
        mm = re.match(r"S(\d+) R(\d+) #(\d+)", m["join_detail"]) if m["join_source"] == "draft history" else None
        return tuple(map(int, mm.groups())) if mm else None

    held = []   # draft-history picks the player's stints already hold

    def apply_acq(m, sr, rows_note=""):
        k, v = fmt(sr["acq"])
        if not k: return
        mm = re.match(r"(\d+)\.(\d+)\.(\d+) / (\w+)", v) if k == "draft" else None
        if mm and tuple(map(int, mm.groups()[:3])) in held and pick_mine(m) != tuple(map(int, mm.groups()[:3])):
            # draft history already puts this pick on another stint (a different team): this stint must have come
            # by an unrecorded move (e.g. draft-day trade)
            if m["join_reason"] == "":
                m["join_reason"], m["join_detail"], m["join_source"] = "trade", f"unrecorded; pick {v} was drafted by another team per draft history", "inferred: sheet lists this team as drafter, draft history lists another"
                issues.append((m["player_id"], m["player_name"], m["franchise"], "draft team differs", f"sheet {v}; draft history {sorted(held)}"))
            return
        if m["join_reason"] == "":
            m["join_reason"], m["join_detail"], m["join_source"] = k, v, "sheet"
        elif m["join_reason"] != k:
            m["sheet_note"] += f"; sheet says joined by {k} ({v}) vs {m['join_reason']}"
            issues.append((m["player_id"], m["player_name"], m["franchise"], "join disagrees", f"{m['join_reason']} [{m['join_detail']}] vs sheet {k} [{v}]"))
            stats["join disagreement"] += 1
        else:
            stats["join agrees with draft history"] += 1

    def apply_lost(m, sr):
        k, v = fmt(sr["lost"])
        if not k: return
        if m["leave_reason"] == "" or m["leave_source"].startswith("inferred"):
            m["leave_reason"], m["leave_detail"], m["leave_source"] = k, v, "sheet"

    for pid, g in st.groupby("player_id", sort=False):
        mine = [dict(r, _ix=i) for i, r in enumerate(g.to_dict("records"))]
        SR = []
        for sr in sheet.get(pid, []):   # a rename within a franchise (e.g. ATL -> MTL) is a new sheet row with no leave/join: not a move
            if SR and SR[-1]["fr"] == sr["fr"] and not SR[-1]["lost"] and not sr["acq"] and SR[-1]["l"] is not None                     and sr["f"] is not None and sr["f"] <= SR[-1]["l"] + 1:
                SR[-1] = dict(SR[-1], l=sr["l"], lost=sr["lost"]); stats["sheet rows merged (renames)"] += 1
            else:
                SR.append(sr)
        if not SR:
            out += mine; stats["players not in sheet"] += 1; continue
        def pick_sheet(sr):
            for k, v in sr["acq"]:
                mm = re.match(r"(\d+)\.(\d+)\.(\d+)", v) if k == "draft" else None
                if mm: return tuple(map(int, mm.groups()))
        for m in mine:
            pk = pick_mine(m)
            if pk and not any(pick_sheet(sr) == pk and sr["fr"] == m["franchise"] and sr["f"] is not None and
                              any(sr["f"] <= y <= sr["l"] for y in yrs(type("o", (), m))) for sr in SR)                     and any(pick_sheet(sr) == pk and sr["fr"] == m["franchise"] for sr in SR):
                m["join_reason"], m["join_detail"], m["join_source"] = "", "", ""; stats["draft join moved to sheet's stint"] += 1
        held[:] = [pick_mine(m) for m in mine if pick_mine(m)]
        used_sr, matched_m = set(), set()
        link = {j: [i for i, m in enumerate(mine) if m["franchise"] == sr["fr"] and overlap(sr, type("o", (), m))] for j, sr in enumerate(SR)}
        # components by (franchise): process each sheet row group per mine stint
        m_to_sr = collections.defaultdict(list)
        for j, ms in link.items():
            for i in ms: m_to_sr[i].append(j)
        done_sr = set(); new_rows = []
        for j, sr in enumerate(SR):
            if j in done_sr: continue
            comp_sr, comp_m, stack = set(), set(), [("s", j)]
            while stack:
                t, x = stack.pop()
                if t == "s" and x not in comp_sr:
                    comp_sr.add(x); stack += [("m", i) for i in link[x]]
                elif t == "m" and x not in comp_m:
                    comp_m.add(x); stack += [("s", jj) for jj in m_to_sr[x]]
            done_sr |= comp_sr; matched_m |= comp_m
            S = sorted(comp_sr); M = sorted(comp_m)
            if not M:                                   # sheet team the player never appeared for
                sr_ = SR[S[0]]
                m = dict(player_id=pid, player_name=sr_["name"], stint=0, franchise=sr_["fr"], played_as="", first_season=sr_["f"],
                         last_season=sr_["l"], seasons=" ".join(str(y) for y in range(sr_["f"], sr_["l"] + 1)) if sr_["f"] else "",
                         PA=0, BF=0, join_reason="", join_detail="", from_gamelog=False, leave_detail="", join_source="", leave_reason="",
                         leave_source="", sheet_note="stint from sheet only (no games)")
                apply_acq(m, SR[S[0]]); apply_lost(m, SR[S[-1]])
                new_rows.append(m); stats["sheet-only stints added"] += 1
                if len(S) > 1: m["sheet_note"] += f"; sheet shows {len(S)} stints here"
                continue
            if len(S) == 1:                             # one sheet row covers 1+ gamelog stints
                a_t, l_t = M[0], M[-1]
                if len(M) > 1:   # sheet rows are ordered by first season, so for a return to a team use the text itself:
                    j = S[0]; sr0 = SR[j]            # a leave/join that names the other team goes on the stint adjacent to that team
                    def other(kind, rows):          # franchise key of the other side of this move, if the cell names it
                        for k, v in rows:
                            t = re.search(r"Trade #\d+\w*", v)
                            if t:
                                for o in SR:
                                    if o is not sr0 and any(t.group(0) == vv.strip() for kk, vv in (o["acq"] if kind == "lost" else o["lost"]) if kk == "trade"):
                                        return {o["fr"]}
                            m3 = re.search(r"(?:[Ll]ost [Tt]o |[Jj]oined |[Ff]rom )?([A-Za-z]{3})$", v)
                            if m3 and k in ("free_agency", "external_gm", "gm_stepdown"):
                                ab = m3.group(1).upper()
                                return {x["fr"] for x in SR if x["fr"][:3] == ab} | {ab}
                        return None
                    tgt = other("lost", sr0["lost"]); src = other("acq", sr0["acq"])
                    def fr_ok(m, fs): return m is not None and (m["franchise"] in fs or str(m["played_as"]).upper() in fs or m["franchise"][:3] in fs)
                    lc = [i for i in M if tgt and i + 1 < len(mine) and fr_ok(mine[i + 1], tgt)]
                    ac = [i for i in M if src and i > 0 and fr_ok(mine[i - 1], src)]
                    if len(lc) == 1: l_t = lc[0]
                    if len(ac) == 1: a_t = ac[0]
                    stats["multi-stint sheet row: destination matched"] += int(len(lc) == 1) + int(len(ac) == 1)
                apply_acq(mine[a_t], SR[S[0]]); apply_lost(mine[l_t], SR[S[0]])
            elif len(M) == 1 and all(SR[a]["l"] is not None and SR[a]["l"] < SR[b]["f"] for a, b in zip(S, S[1:])):
                m0 = mine[M[0]]; ys = sorted(yrs(type("o", (), m0)))
                # assign each season to a sheet row (before first -> first, after last -> last)
                part = collections.defaultdict(list)
                for y in ys:
                    k = next((s for s in S if SR[s]["f"] <= y <= SR[s]["l"]), S[-1] if y > SR[S[-1]]["l"] else None)
                    if k is None: k = next((s for s in S if y < SR[s]["f"]), S[-1])
                    part[k].append(y)
                if len(part) == len(S):
                    q = ps[(ps.pid == pid) & (ps.franchise == m0["franchise"])]
                    pieces = []
                    for s in S:
                        p = dict(m0); qq = q[q.season.isin(part[s])]
                        if s != S[0]: p.update(join_reason="", join_detail="", join_source="")
                        if s != S[-1]: p.update(leave_reason="", leave_detail="", leave_source="")
                        p.update(first_season=min(part[s]), last_season=max(part[s]), seasons=" ".join(map(str, part[s])),
                                 PA=int(qq.PA.sum()), BF=int(qq.BF.sum()), sheet_note="split from one gamelog stint by sheet")
                        apply_acq(p, SR[s]); apply_lost(p, SR[s]); pieces.append(p)
                    mine[M[0]] = None; new_rows += pieces; stats["gamelog stints split by sheet"] += 1
                else:
                    apply_acq(m0, SR[S[0]]); apply_lost(m0, SR[S[-1]]); m0["sheet_note"] += f"; sheet shows {len(S)} stints, seasons don't separate"
                    stats["ambiguous (sheet splits)"] += 1
            elif len(S) == len(M):
                for s, i in zip(S, M): apply_acq(mine[i], SR[s]); apply_lost(mine[i], SR[s])
            else:
                apply_acq(mine[M[0]], SR[S[0]]); apply_lost(mine[M[-1]], SR[S[-1]])
                for i in M: mine[i]["sheet_note"] += f"; {len(S)} sheet rows vs {len(M)} stints"
                stats["ambiguous (many-to-many)"] += 1
        keep = [m for m in mine if m is not None]
        for i, m in enumerate(mine):
            if m is not None and i not in matched_m:
                m["sheet_note"] += "; no matching sheet row"; stats["gamelog stints with no sheet row"] += 1
        rows = keep + new_rows
        rows.sort(key=lambda m: (m["first_season"] if m["first_season"] == m["first_season"] else 99, 0 if not m["from_gamelog"] else 1))
        out += rows
    res = pd.DataFrame(out)
    res["stint"] = res.groupby("player_id", sort=False).cumcount() + 1
    res = res.drop(columns=["_ix"], errors="ignore")
    res["sheet_note"] = res["sheet_note"].str.lstrip("; ")
    # Inference: a blank join right after a stint that ended in a trade is that same trade.
    prev_leave = res.groupby("player_id", sort=False).leave_reason.shift()
    prev_det = res.groupby("player_id", sort=False).leave_detail.shift()
    tr = (res.join_reason == "") & (prev_leave == "trade")
    res.loc[tr, "join_reason"] = "trade"; res.loc[tr, "join_detail"] = prev_det[tr]
    res.loc[tr, "join_source"] = "inferred: previous stint ended by this trade"
    print(f"inferred trade joins: {int(tr.sum())}")
    # Inference (not from the sheet): a stint before S13 with no join reason, right after a stint that ended by release
    # or by electing free agency, is a free agent signing. (S13 is not covered by the sheet, so left alone.)
    prev_leave = res.groupby("player_id", sort=False).leave_reason.shift()
    prev_det = res.groupby("player_id", sort=False).leave_detail.shift().fillna("").astype(str).str.upper()
    names_other = (prev_leave == "free_agency") & prev_det.str.fullmatch(r"[A-Z]{3}") & (prev_det != res.franchise.str[:3]) & (prev_det != res.played_as.fillna("").astype(str))
    inf = (res.join_reason == "") & prev_leave.isin(["released", "free_agency", "retired"]) & (res.first_season < 13) & ~names_other
    print(f"free-agent join inferences skipped (previous free agency named another team): {int((names_other & (res.join_reason == '') & (res.first_season < 13)).sum())}")
    res.loc[inf, ["join_reason", "join_detail", "join_source"]] = ["free_agent", "", "inferred: previous stint ended by release/free agency/retirement"]
    print(f"inferred free agent joins: {int(inf.sum())}")
    # Inference: a stint with no leave reason, followed by a stint that joined as a free agent, must have ended by
    # release or by electing free agency (treated as the same thing; labelled 'released').
    nxt_join = res.groupby("player_id", sort=False).join_reason.shift(-1)
    fl = (res.leave_reason == "") & (nxt_join == "free_agent")
    res.loc[fl, ["leave_reason", "leave_detail", "leave_source"]] = ["released", "", "inferred: next stint joined as a free agent"]
    print(f"inferred release/free-agency leaves: {int(fl.sum())}")
    # Inference: a stint with no leave reason, followed by a stint that joined by a trade, ended in that trade.
    nxt_join = res.groupby("player_id", sort=False).join_reason.shift(-1)
    nxt_det = res.groupby("player_id", sort=False).join_detail.shift(-1)
    tl = (res.leave_reason == "") & (nxt_join == "trade")
    res.loc[tl, "leave_reason"] = "trade"; res.loc[tl, "leave_detail"] = nxt_det[tl]
    res.loc[tl, "leave_source"] = "inferred: next stint joined by this trade"
    print(f"inferred trade leaves: {int(tl.sum())}")
    # Inference: a stint with no leave reason, followed by a stint that joined by waiver claim, ended by release (onto waivers).
    nxt_join = res.groupby("player_id", sort=False).join_reason.shift(-1)
    wl = (res.leave_reason == "") & (nxt_join == "waiver_claim")
    res.loc[wl, ["leave_reason", "leave_detail", "leave_source"]] = ["released", "", "inferred: next stint joined by waiver claim"]
    print(f"inferred waiver releases: {int(wl.sum())}")
    res.to_csv(ROOT / "data/player_stint_history.csv", index=False)
    pd.DataFrame(issues, columns=["player_id", "player", "franchise", "issue", "detail"]).to_csv(ROOT / "data/player_stint_sheet_issues.csv", index=False)
    n = len(res)
    print(f"stints: {n}  players: {res.player_id.nunique()}")
    print(dict(stats))
    print("join_reason:", res.join_reason.replace("", "(none)").value_counts().to_dict())
    print("leave_reason:", res.leave_reason.replace("", "(none)").value_counts().to_dict())


if __name__ == "__main__":
    main()
