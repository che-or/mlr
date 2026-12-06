"""Every place the transaction log disagrees with the sheet's ALL PLAYERS tab, judged against the gamelogs
(gamelogs > tab > log). Writes data/tab_disagreements.csv and data/tab_disagreements.md.
Kinds: team-season (tab has a franchise-season the log lacks, or the reverse), arrival/departure (how he got to / left a stint)."""
import collections, csv, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REM = {"release", "retirement"}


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
    fr_of = lambda ab, sn: next((k for k, es in hist.items() for e in es if e["abbr"] == ab and e["start"] <= sn <= e["end"]), ab)
    played = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))   # pid -> season -> franchise -> sessions
    names = {}
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1)); seen = set()
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, nm, tm in ((r["Hitter ID"], r["Hitter"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit() and (pid, r["Session"]) not in seen:
                    seen.add((pid, r["Session"])); played[pid][sn][fr_of(tm.upper(), sn).upper()] += 1; names[pid] = nm
    tab = collections.defaultdict(set); tabs = collections.defaultdict(list)
    for x in list(csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")))[2:]:
        if x and x[0].isdigit() and len(x) > 31 and x[5].isdigit() and x[7].isdigit():
            names[x[0]] = x[1]; tabs[x[0]].append(x)
            for s in range(int(x[5]), int(x[7]) + 1): tab[x[0]].add((x[2].strip().upper(), s))
    ev = collections.defaultdict(list); voided = collections.defaultdict(list)
    for t in csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")):
        if t["player_id"] and t["timeline"] != "":
            t["_tl"] = float(t["timeline"])
            (voided if t["status"] == "void" else ev)[t["player_id"]].append(t)

    def eff(tl): return int(tl) + (1 if tl % 1 >= 0.5 else 0)

    def implied(es):
        es = sorted(es, key=lambda e: e["_tl"]); out = {}; cur = start = None; src = None
        def close(end):
            nonlocal cur
            if cur is not None:
                for s in range(eff(start), max(eff(start), int(end)) + 1): out.setdefault((cur.upper(), s), src)
            cur = None
        for e in es:
            if e["transaction_type"] in REM or (e["transaction_type"] == "unretirement" and not e["to_team"]): close(e["_tl"])
            elif e["to_team"]:
                if cur: close(e["_tl"])
                cur, start, src = e["to_team"], e["_tl"], e
        if cur:
            for s in range(eff(start), 14): out.setdefault((cur.upper(), s), src)
        return out

    def logtxt(pid):
        return "; ".join(f"{lab(e['_tl'])} {e['transaction_type']} {e['from_team'] or ''}>{e['to_team'] or ''}".replace(" >", " ") for e in sorted(ev[pid], key=lambda e: e["_tl"]))

    def tabtxt(pid):
        return "; ".join(f"{x[2]} {x[4]}" for x in tabs[pid])

    def gltxt(pid):
        out = []
        for sn in sorted(played[pid]):
            c = played[pid][sn]
            out.append(f"S{sn} " + "/".join(f"{k}({v})" for k, v in c.items()))
        return "; ".join(out)

    raw = []
    for pid in sorted(set(ev) | set(tab), key=int):
        if pid not in played:
            continue            # never appeared in a gamelog -> not an MLR player for this purpose
        imp = implied(ev[pid]); tb = {x for x in tab[pid] if x[1] <= 12}; im = {k: v for k, v in imp.items() if k[1] <= 12}
        for (f, s) in sorted(tb - set(im), key=lambda k: k[1]):
            if (f, s - 1) in im or (f, s + 1) in im: continue
            raw.append((pid, f, s, "tab_only", None))
        for (f, s) in sorted(set(im) - tb, key=lambda k: k[1]):
            if (f, s - 1) in tb or (f, s + 1) in tb: continue
            raw.append((pid, f, s, "log_only", im[(f, s)]))
    groups = collections.OrderedDict()
    for pid, f, s, k, e in raw:
        groups.setdefault((pid, f, k), []).append((s, e))
    rows = []
    for (pid, f, k), v in groups.items():
        ss = [s for s, _ in v]; e = v[0][1]
        seas = f"S{ss[0]}" if len(ss) == 1 else f"S{ss[0]}-S{ss[-1]}"
        gp = sum(played[pid].get(s, {}).get(f, 0) for s in ss)
        other = {t for s in ss for t in played[pid].get(s, {}) if t != f}
        trows = [x for x in tabs[pid] if x[2].strip().upper() == f]
        texit = [c for x in trows for c in x[22:32] if c]
        if k == "tab_only":
            cat = "A. TAB + GAMELOG say he was there; the log lacks it" if gp else "A2. Tab says he was there; no gamelog games to confirm"
            act = "Fix/insert the log move into this team (gamelogs confirm the tab)" if gp else "Insert the move from the tab"
        elif gp:
            cat = "E. Gamelogs confirm the log; the tab lacks the stint"; act = "Keep the log (gamelog beats tab)"
        else:
            # a team the tab doesn't list and he never played for: legitimate if the log records BOTH how he got there and how he left
            ar = [x for x in ev[pid] if x["to_team"] == f]
            ar = [x for x in ar if 0 <= eff(x["_tl"]) - ss[0] + 1 <= 2] or ar
            a_ = ar[-1] if ar else e
            nx = next((x for x in sorted(ev[pid], key=lambda x: (x["_tl"], int(x["transaction_id"]))) if (x["_tl"], int(x["transaction_id"])) > (a_["_tl"], int(a_["transaction_id"]))), None)
            how_in = f"{a_['transaction_type']} {a_['from_team'] or a_['prev_team'] or '-'}>{f} {lab(a_['_tl'])} [{a_['notes'].split(']')[0][1:]}]"
            if nx is None:
                cat = "X2. PHANTOM TEAM, NO EXIT: log leaves him on the team forever"
                act = f"In: {how_in}. Out: none. " + (f"Tab exit: {texit[0]}" if texit else "Tab has no exit either")
            else:
                frm = nx["from_team"] or nx["prev_team"]
                if (nx["transaction_type"] in REM or frm) and frm == f or (nx["transaction_type"] in REM and nx["from_team"] == f):
                    cat = "X0. Phantom team, both ends recorded (OK)"
                    act = f"In: {how_in}. Out: {nx['transaction_type']} {lab(nx['_tl'])} -> {nx['to_team'] or 'removed'}"
                else:
                    cat = "X1. PHANTOM TEAM, EXIT MISSING: next record says he was on a different team"
                    act = (f"In: {how_in}. Next record: {nx['transaction_type']} {frm or '(no from-team)'}>{nx['to_team'] or ''} {lab(nx['_tl'])}"
                           f" - so how he left {f} is not recorded" + (f". Tab exit: {texit[0]}" if texit else ""))
        rows.append(dict(category=cat, player_id=pid, player_name=names.get(pid, ""), team=f, seasons=seas,
                         tab_says=tabtxt(pid), log_says=logtxt(pid), gamelog_says=gltxt(pid), suggested_action=act))
    rows.sort(key=lambda r: (r["category"], int(r["player_id"])))
    with open(ROOT / "data/tab_disagreements.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    with open(ROOT / "data/tab_disagreements.md", "w", encoding="utf-8") as f:
        f.write("# Log vs ALL PLAYERS tab disagreements (players with at least one gamelog game)\n" "\nGamelogs > tab > log.\n")
        cur = None
        for r in rows:
            if r["category"] != cur:
                cur = r["category"]; n = sum(1 for x in rows if x["category"] == cur)
                f.write(f"\n## {cur} ({n})\n\n")
            f.write(f"- **{r['player_name']}** (id {r['player_id']}) - {r['team']} {r['seasons']}\n"
                    f"  - tab: {r['tab_says']}\n  - log: {r['log_says']}\n  - gamelogs: {r['gamelog_says']}\n  - suggested: {r['suggested_action']}\n")
    c = collections.Counter(r["category"] for r in rows)
    print(len(rows), "team groups,", len({r["player_id"] for r in rows}), "players")
    for k, v in sorted(c.items()): print(f"  {v:4} {k}")


if __name__ == "__main__":
    main()
