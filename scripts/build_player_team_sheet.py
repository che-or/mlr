"""One row per player STINT (a run of games for one franchise), like the sheet's ALL PLAYERS tab:
which team, when, how the player got there, how they left, and flags wherever the data doesn't say.
Stints come from the gamelogs (where the player actually played); acquisition/departure come from
data/transaction_log.csv (voided rows ignored). Writes data/player_team_history.csv and .xlsx.
"""
import collections, csv, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INB = {"draft", "free_agent", "claim", "trade", "external_gm", "unretirement"}
REM = {"release", "retirement"}
LATEST_COVERED = 12     # sheet has no S13 in-season moves


def lab(tl):
    tl = float(tl); n = int(tl); fr = round(tl - n, 4)
    if abs(fr - 0.4) < 0.01 or abs(fr - 0.6) < 0.01: return f"S{n + 1} draft"
    if 0.49 < fr < 0.53: return f"S{n} offseason"
    if abs(fr - 0.65) < 0.01: return f"S{n + 1} preseason"
    s = fr * 100
    if s < 1: return f"S{n} preseason"
    r = round(s)
    return f"S{n} s{r}" if abs(s - r) < 0.01 else f"S{n} after s{int(s)}"


def main():
    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))

    def fr_of(ab, sn):
        c = [k for k, eras in hist.items() for e in eras if e["abbr"] == ab and e["start"] <= sn <= e["end"]]
        return c[0] if c else ab

    G, names, latest = collections.defaultdict(dict), {}, 0
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1)); latest = max(latest, sn)
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, nm, tm in ((r["Hitter ID"], r["Hitter"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    G[pid].setdefault((sn, int(r["Session"])), (fr_of(tm.upper(), sn), tm.upper()))
                    names[pid] = nm
    log = list(csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")))
    ev = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] != "" and t.get("status") != "void":
            t["_tl"] = float(t["timeline"]); t["_id"] = int(t["transaction_id"]); ev[t["player_id"]].append(t)
    for v in ev.values():
        v.sort(key=lambda e: (e["_tl"], e["_id"]))
    voided_pids = {t["player_id"] for t in log if t.get("status") == "void"}

    def tid(e):
        m = re.search(r"trade (\w+)", e["notes"]); return f" (trade {m.group(1)})" if m and e["transaction_type"] == "trade" else ""

    def how_in(e):
        t, frm = e["transaction_type"], e["from_team"]
        if t == "draft":
            return f"Draft" + (f" R{e['draft_round']}" if e["draft_round"] else "") + (f" #{e['draft_pick']}" if e["draft_pick"] else "")
        if t == "free_agent":
            return "Free agent signing"
        if t == "claim":
            return f"Waiver claim from {frm}" if frm else "Waiver claim"
        if t == "trade":
            return f"Trade from {frm}{tid(e)}" if frm else f"Trade{tid(e)}"
        if t == "external_gm":
            return "External GM" + (f" (from {frm})" if frm else "")
        return "Unretired" + (" (inferred from gamelog)" if e["timing"] == "inferred" else "")


    TAB = collections.defaultdict(list)       # pid -> [(franchise key, first season, last season, row)]
    for x in list(csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")))[2:]:
        if x and x[0].isdigit() and len(x) > 31 and x[5].isdigit() and x[7].isdigit():
            TAB[x[0]].append((x[2].strip().upper(), int(x[5]), int(x[7]), x))

    def tab_row(pid, fr, season, want_lost, want_first):
        c = [r for r in TAB.get(pid, []) if r[0] == fr.upper() and r[1] <= season <= r[2]]
        if want_first:
            c.sort(key=lambda r: (r[1] != season, ))
        else:
            c.sort(key=lambda r: (r[2] != season, not any(r[3][22:32])))
        return c[0][3] if c else None

    def tab_in(x):
        """(category, text, when, previous-team) from the tab's Acquired columns, or None."""
        if x[17]:
            m = re.match(r"(\d+)\.(\d+)\.(\d+)", x[17])
            return "draft", (f"Draft R{m.group(2)} pick {m.group(3)}" if m else "Draft"), f"S{m.group(1)} draft" if m else "", ""
        if x[18]: return "free_agent", "Free agent signing", x[18].replace("Signed ", ""), ""
        if x[19]: return "trade", "Trade (" + x[19].lower().replace("trade #", "trade ") + ")", "", ""
        if x[21]: return "claim", "Waiver claim", x[21].replace("Claimed ", ""), ""
        if x[20]: return "external_gm", "External GM (" + x[20] + ")", "", ""
        return None

    def tab_out(x):
        """(category, text, when, left-for) from the tab's Lost columns, or None."""
        if x[22]:
            return "free_agent", ("Became a free agent (unsigned at that point)" if x[22].upper() == "FA" else f"Left as free agent; signed with {x[22].upper()}"), "", ("" if x[22].upper() == "FA" else x[22].upper())
        if x[24]: return "trade", "Traded (" + x[24].lower().replace("trade #", "trade ") + ")", "", ""
        if x[25]: return "external_gm", "External GM (" + x[25] + ")", "", ""
        if x[26]: return "draft", f"Released into the {x[26]} draft pool", x[26], ""
        if x[27]: return "release", "Released", x[27].replace("Released ", ""), ""
        if x[28]: return "retirement", "Retired", x[28].replace("Retired ", ""), ""
        if x[23] or x[29]: return "gm", "GM stepdown", x[23] or x[29], ""
        return None

    rows = []
    for pid, sess in G.items():
        gm = sorted(sess.items())
        stints = []
        for (sn, n), (fr, ab) in gm:
            t = sn + n / 100
            cur = stints[-1] if stints else None
            if cur and cur["fr"] == fr:
                gap_removed = any(e["transaction_type"] in REM and e["from_team"] == fr and cur["last"] <= e["_tl"] < t for e in ev.get(pid, [])) and \
                              any(e["transaction_type"] in INB and e["to_team"] == fr and cur["last"] < e["_tl"] <= t + 1e-6 for e in ev.get(pid, []))
                if not gap_removed:
                    cur["last"] = t; cur["last_sn"] = sn; cur["abbrs"].add(ab); cur["n"] += 1; cur["seasons"].add(sn); continue
            stints.append(dict(fr=fr, first=t, last=t, first_sn=sn, last_sn=sn, abbrs={ab}, n=1, seasons={sn}))
        used = set()
        for i, s in enumerate(stints):
            lo = stints[i - 1]["last"] - 0.0101 if i else -1     # a signing can be logged for the session of his last game with the old team
            hi = stints[i + 1]["first"] if i + 1 < len(stints) else 99
            flags = []
            cands = [e for e in ev.get(pid, []) if e["transaction_type"] in INB and e["to_team"] == s["fr"] and lo < e["_tl"] <= s["first"] + 1e-6 and e["_id"] not in used]
            late = False
            if not cands:
                cands = [e for e in ev.get(pid, []) if e["transaction_type"] in INB and e["to_team"] == s["fr"] and s["first"] < e["_tl"] <= s["first"] + 0.2 and e["_id"] not in used]
                late = bool(cands)
            acq = (cands[-1] if late is False else cands[0]) if cands else None
            if acq:
                used.add(acq["_id"])
                how, when, src = how_in(acq), lab(acq["_tl"]), acq["notes"].split("]")[0][1:]
                prev = acq["from_team"] or acq["prev_team"]
                if late: flags.append(f"ACQUISITION LOGGED AFTER HIS FIRST GAME ({lab(acq['_tl'])})")
                if i and acq["from_team"] and acq["from_team"] != stints[i - 1]["fr"]:
                    flags.append(f"LOG SAYS HE CAME FROM {acq['from_team']} BUT HE LAST PLAYED FOR {stints[i - 1]['fr']}")
                if acq["timing"] and acq["timing"] not in ("inferred",):
                    pass
            else:
                how, when, src, prev = "UNKNOWN", "", "", ""
            trow = tab_row(pid, s["fr"], s["first_sn"], False, True)
            tin = tab_in(trow) if trow else None
            if acq and tin and tin[0] != acq["transaction_type"] and acq["transaction_type"] not in ("unretirement", "external_gm"):
                flags.append(f"ALL PLAYERS TAB DISAGREES ON ARRIVAL: tab says '{tin[1]}'")
            if not acq:
                if tin:
                    how, when, src = tin[1], tin[2], "ALL PLAYERS tab"
                    flags.append("FILLED FROM ALL PLAYERS TAB (log had no record of the arrival)")
                else:
                    flags.append("UNKNOWN: NO RECORD OF HOW HE GOT TO THIS TEAM (log or ALL PLAYERS tab)" + (" (a log record exists but was voided as contradicted)" if pid in voided_pids else ""))
                acq_src_unknown = not tin
            lsrc = "log"
            # departure
            outs = [e for e in ev.get(pid, []) if s["last"] - 1e-6 <= e["_tl"] < hi and e is not acq and
                    ((e["transaction_type"] in REM and e["from_team"] == s["fr"]) or
                     (e["transaction_type"] in ("trade", "claim", "external_gm") and e["from_team"] == s["fr"] and e["to_team"] != s["fr"]))]
            nxt = stints[i + 1] if i + 1 < len(stints) else None
            lsrc = "log"
            if outs:
                e = outs[0]; t = e["transaction_type"]
                left = {"release": "Released", "retirement": "Retired"}.get(t) or (f"Traded to {e['to_team']}{tid(e)}" if t == "trade" else f"Claimed off waivers by {e['to_team']}" if t == "claim" else f"External GM to {e['to_team']}")
                lwhen = lab(e["_tl"]); moved = e["to_team"] if t in ("trade", "claim", "external_gm") else ""
                tl_ = tab_row(pid, s["fr"], s["last_sn"], True, False); tout = tab_out(tl_) if tl_ else None
                if tout and tout[0] != t and not (tout[0] == "free_agent" and t == "release") and not (tout[0] == "draft" and t == "release"):
                    flags.append(f"ALL PLAYERS TAB DISAGREES ON DEPARTURE: tab says '{tout[1]}'")
                if nxt and moved and moved != nxt["fr"]:
                    flags.append(f"LOG SAYS HE LEFT FOR {moved} BUT HIS NEXT GAMES ARE FOR {nxt['fr']}")
            elif nxt:
                nacq = next((e for e in ev.get(pid, []) if e["transaction_type"] in INB and e["to_team"] == nxt["fr"] and s["last"] < e["_tl"] <= nxt["first"] + 1e-6), None)
                if nacq and nacq["prev_team"] == s["fr"]:
                    left, lwhen, moved = "Left as free agent (next signing says previously here)", lab(nacq["_tl"]), nxt["fr"]
                else:
                    left, lwhen, moved = "UNKNOWN", "", nxt["fr"]
                    tl_ = tab_row(pid, s["fr"], s["last_sn"], True, False); tout = tab_out(tl_) if tl_ else None
                    if tout:
                        left, lwhen, lsrc = tout[1], tout[2], "ALL PLAYERS tab"
                        flags.append("FILLED FROM ALL PLAYERS TAB (log had no record of the departure)")
                        if tout[3] and tout[3] != nxt["fr"].split(" ")[0]:
                            flags.append(f"TAB SAYS HE SIGNED WITH {tout[3]} BUT HIS NEXT GAMES ARE FOR {nxt['fr']}")
                    else:
                        flags.append("UNKNOWN: NO RECORD OF HOW HE LEFT THIS TEAM (next team: " + nxt["fr"] + "; ALL PLAYERS tab silent too)")
            else:
                if s["last_sn"] == latest:
                    left, lwhen, moved = "Still active (last played S%d)" % latest, "", ""
                    if s["last_sn"] > LATEST_COVERED:
                        flags.append("S13 NOTE: the source sheet has no S13 in-season moves, so S13 departures can't be known")
                else:
                    left, lwhen, moved = "UNKNOWN", "", ""
                    tl_ = tab_row(pid, s["fr"], s["last_sn"], True, False); tout = tab_out(tl_) if tl_ else None
                    if tout:
                        left, lwhen, lsrc = tout[1], tout[2], "ALL PLAYERS tab"
                        flags.append("FILLED FROM ALL PLAYERS TAB (log had no record of the departure)")
                    else:
                        flags.append(f"UNKNOWN: NO RECORD OF HOW HE LEFT (last played S{s['last_sn']}; log and ALL PLAYERS tab never record a release/retirement)")
            fs, ls = sorted(s["seasons"])[0], sorted(s["seasons"])[-1]
            def sl(t):
                sn = int(t + 1e-6); return f"S{sn} s{round((t - sn) * 100)}"
            rows.append({"_o": s["first"], "Player ID": pid, "Player Name": names.get(pid, ""), "Stint": f"{i + 1} of {len(stints)}", "Franchise": s["fr"],
                         "Played As": "/".join(sorted(s["abbrs"])), "Seasons": f"S{fs}" if fs == ls else f"S{fs}-S{ls}",
                         "First Game": sl(s["first"]), "Last Game": sl(s["last"]), "Sessions Played": s["n"],
                         "How Acquired": how, "Acquired When": when, "Previous Team (per log)": prev, "Acquired Source Tab": src,
                         "How Left": left, "Left When": lwhen, "Left For": moved, "Left Source": lsrc if (nxt or True) else "", "Flags": " | ".join(flags)})
    rows.sort(key=lambda r: (int(r["Player ID"]), r["_o"]))
    for r in rows: r.pop("_o")
    cols = list(rows[0])
    with open(ROOT / "data/player_team_history.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    n_pl = len({r["Player ID"] for r in rows}); fl = [r for r in rows if r["Flags"] and not r["Flags"].startswith("S13 NOTE")]
    print(f"{len(rows)} stints, {n_pl} players; stints with a flag: {len(fl)} ({len({r['Player ID'] for r in fl})} players)")
    print(collections.Counter(("acq unknown" if r["How Acquired"] == "UNKNOWN" else "") + (" left unknown" if r["How Left"] == "UNKNOWN" else "") for r in rows))
    try:
        import openpyxl
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError:
        return
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Player Team History"
    ws.append(cols)
    red, yel = PatternFill("solid", fgColor="F8CBAD"), PatternFill("solid", fgColor="FFF2CC")
    for r in rows:
        ws.append([r[c] for c in cols])
        i = ws.max_row
        for c in ("How Acquired", "How Left"):
            if r[c] == "UNKNOWN": ws.cell(i, cols.index(c) + 1).fill = red
        if r["Flags"] and any(k in r["Flags"] for k in ("LOG SAYS", "AFTER HIS", "DISAGREES", "TAB SAYS")): ws.cell(i, cols.index("Flags") + 1).fill = yel
        if "UNKNOWN" in r["Flags"]: ws.cell(i, cols.index("Flags") + 1).fill = red
        if "FILLED FROM" in r["Flags"]:
            for c in ("How Acquired", "How Left"):
                if r["Acquired Source Tab"] == "ALL PLAYERS tab" and c == "How Acquired" or r["Left Source"] == "ALL PLAYERS tab" and c == "How Left":
                    ws.cell(i, cols.index(c) + 1).fill = PatternFill("solid", fgColor="C6E0B4")
    for c in ws[1]: c.font = Font(bold=True)
    ws.freeze_panes = "C2"; ws.auto_filter.ref = ws.dimensions
    for col, wd in zip("ABCDEFGHIJKLMNOPQR", [9, 24, 8, 10, 12, 10, 11, 11, 9, 30, 15, 12, 14, 36, 15, 9, 12, 70]):
        ws.column_dimensions[col].width = wd
    w2 = wb.create_sheet("Flagged only"); w2.append(cols)
    for r in rows:
        if r["Flags"] and not r["Flags"].startswith("S13 NOTE"): w2.append([r[c] for c in cols])
    for c in w2[1]: c.font = Font(bold=True)
    w2.freeze_panes = "C2"; w2.auto_filter.ref = w2.dimensions
    for col, wd in zip("ABCDEFGHIJKLMNOPQR", [9, 24, 8, 10, 12, 10, 11, 11, 9, 30, 15, 12, 14, 36, 15, 9, 12, 70]):
        w2.column_dimensions[col].width = wd
    w3 = wb.create_sheet("Read me")
    for line in ["One row per stint: an unbroken run of games for one franchise (a return to a team later is a new stint).",
                 "Teams/dates come from the gamelogs (where he actually played). How Acquired / How Left come from the transaction log.",
                 "Green = filled in from the sheet's ALL PLAYERS tab because the transaction log had no record. Red / 'UNKNOWN': neither source has it. Yellow: the log disagrees with the gamelogs (wrong 'from' team, logged late).",
                 "Seasons are by franchise (e.g. a team that was renamed keeps one Franchise value; 'Played As' shows the era abbreviation).",
                 "The source sheet has no S13 in-season moves, so S13 departures are not knowable.",
                 "Some 'How Acquired' values are inferred from the gamelog (marked 'inferred'); trade ids are the source sheet's."]:
        w3.append([line])
    w3.column_dimensions["A"].width = 130
    wb.save(ROOT / "data/player_team_history.xlsx")


if __name__ == "__main__":
    main()
