"""Per-player report of remaining log problems: what the log says, what the gamelogs and the sheet's own
summary tab (data/sheet_all_players.csv) show, and a best guess at what actually happened.
Reads data/transaction_log.csv + data/transaction_log_audit.csv (run audit_transaction_log.py first).
Writes data/transaction_log_problem_players.csv (one row per finding) and ..._problem_players.md (by player).
Confidence: high = gamelog AND summary tab agree against the log; medium = gamelog only; low = can't tell.
"""
import collections, csv, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REM = {"release", "retirement"}


def lab(tl):
    tl = float(tl)
    n, fr = int(tl), round(tl - int(tl), 4)
    if abs(fr - 0.4) < 0.01 or abs(fr - 0.6) < 0.01: return f"S{n + 1} draft"
    if 0.49 < fr < 0.53: return f"S{n} offseason"
    if abs(fr - 0.65) < 0.01: return f"S{n + 1} preseason"
    s = fr * 100
    if s < 1:
        return f"S{n} preseason"
    r = round(s)
    return f"S{n} s{r}" if abs(s - r) < 0.01 else f"S{n} after s{int(s)}"


def main():
    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))

    def fr_of(ab, sn):
        c = [k for k, eras in hist.items() for e in eras if e["abbr"] == ab and e["start"] <= sn <= e["end"]]
        return c[0] if c else ab

    G = collections.defaultdict(dict)      # pid -> {(season, session): franchise}
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1))
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, tm in ((r["Hitter ID"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    G[pid].setdefault((sn, int(r["Session"])), fr_of(tm.upper(), sn))
    tab = collections.defaultdict(list)
    for x in list(csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")))[2:]:
        if x and x[0].isdigit() and len(x) > 7 and x[5].isdigit() and x[7].isdigit():
            tab[x[0]].append((x[2].strip().upper(), int(x[5]), int(x[7])))
    log = list(csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")))
    ev = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] != "":
            t["_tl"] = float(t["timeline"]); t["_id"] = int(t["transaction_id"])
            ev[t["player_id"]].append(t)
    for v in ev.values():
        v.sort(key=lambda e: (e["_tl"], e["_id"]))
    audit = list(csv.DictReader(open(ROOT / "data/transaction_log_audit.csv", encoding="utf-8")))
    by = collections.defaultdict(list)
    for a in audit:
        by[a["player_id"]].append(a)

    def etxt(e):
        voided = " (VOIDED)" if e.get("status") == "void" else ""
        t = e["transaction_type"]
        if t == "draft":
            return f"{lab(e['_tl'])} drafted by {e['to_team']}{voided}"
        if t in REM:
            return f"{lab(e['_tl'])} {t} from {e['from_team'] or '?'}{voided}"
        frm = e["from_team"] or (("via " + e["prev_team"]) if e.get("prev_team") else "")
        return f"{lab(e['_tl'])} {t} {frm + '>' if frm else ''}{e['to_team'] or ''}{voided}".strip()

    undated = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] == "":
            undated[t["player_id"]].append(f"{t['transaction_type']} from {t['from_team'] or '?'} (sheet row has no date)")

    def log_line(pid):
        return "; ".join([etxt(e) for e in ev[pid]] + undated.get(pid, [])) or "(no rows)"

    def gl_line(pid):
        runs, cur = [], None
        for (sn, n), t in sorted(G[pid].items()):
            if cur and cur[0] == sn and cur[1] == t:
                cur[3] = n
            else:
                cur = [sn, t, n, n]; runs.append(cur)
        merged = []
        for sn, t, a, b in runs:
            if merged and merged[-1][1] == t and merged[-1][4] == sn - 1 and a <= 2 and merged[-1][3] >= 15:
                merged[-1][4] = sn; merged[-1][3] = b
            elif merged and merged[-1][1] == t and merged[-1][4] == sn:
                merged[-1][3] = b
            else:
                merged.append([sn, t, a, b, sn])
        return "; ".join(f"{t} S{sn}" + (f"-S{e}" if e != sn else f" s{a}-{b}") for sn, t, a, b, e in merged) or "(never played)"

    def tab_line(pid):
        return "; ".join(f"{f} S{a}" + (f"-S{b}" if b != a else "") for f, a, b in tab.get(pid, [])) or "(not in tab)"

    def tab_has(pid, fr, s):
        return any(f == fr.upper() and a <= s <= b for f, a, b in tab.get(pid, []))

    def gl_before(pid, tl):
        g = [(k, v) for k, v in sorted(G[pid].items()) if k[0] + k[1] / 100 <= tl + 1e-9]
        return g[-1] if g else None

    def state_event(pid, tl):
        """last log event on or before tl that sets/clears the team"""
        last = None
        for e in ev[pid]:
            if e["_tl"] > tl + 1e-9:
                break
            if e.get("status") != "void" and (e["to_team"] or e["transaction_type"] in REM):
                last = e
        return last

    out = []

    def add(pid, name, kind, when, log_says, gl_says, tab_says, guess, conf):
        out.append(dict(player_id=pid, player_name=name, issue=kind, when=when, log_says=log_says,
                        gamelog_says=gl_says, summary_tab_says=tab_says, my_guess=guess, confidence=conf))

    for pid, fs in by.items():
        name = fs[0]["player_name"] or (ev[pid][0]["player_name"] if ev[pid] else "")
        for f in fs:
            d, k = f["detail"], f["check"]
            if k == "teams":
                m = re.match(r"S(\d+) sessions (\d+)-(\d+) \((\d+)\): gamelog (\S+), log says (.+)", d)
                s, lo, hi, n, gab, L = int(m[1]), int(m[2]), int(m[3]), int(m[4]), m[5], m[6]
                Gf = fr_of(gab, s)
                tl0 = s + lo / 100
                lev = state_event(pid, tl0)
                tabok = tab_has(pid, Gf, s)
                later = [e for e in ev[pid] if e["_tl"] > tl0 and e["to_team"] == Gf]
                earlier = [e for e in ev[pid] if e["_tl"] <= tl0 and e["to_team"] == Gf]
                says = f"on {L} for S{s} s{lo}-{hi}" + (f" (after: {etxt(lev)})" if lev else "")
                gls = f"played for {Gf} in S{s} s{lo}-{hi} ({n} sessions)"
                if L == "off roster":
                    if lev and lev["from_team"] == Gf:
                        g = (f"The {lev['transaction_type']} at {lab(lev['_tl'])} is probably logged too early (he kept playing "
                             f"for {Gf}), or he came back and the return wasn't recorded.")
                    else:
                        g = (f"He was on {Gf} while the log has him gone ({lev['transaction_type'] if lev else 'no row'}"
                             f"{' from ' + lev['from_team'] if lev and lev['from_team'] else ''}); likely a missing re-signing/move into {Gf}"
                             f"{' or the removal row is for the wrong team' if lev else ''}.")
                    conf = "high" if tabok else "medium"
                elif tabok or earlier or later:
                    why = ("summary tab agrees with the gamelog; " if tabok else "") + \
                          (f"the log itself later moves him to {Gf} ({lab(later[0]['_tl'])}); " if later else "") + \
                          (f"the log earlier put him on {Gf} ({lab(earlier[-1]['_tl'])}); " if earlier and not later else "")
                    g = (f"{why}so the move to {L} ({etxt(lev) if lev else '?'}) is probably wrong, for a different team/player, "
                         f"or timed too early; he stayed on {Gf}." )
                    conf = "high" if tabok else "medium"
                else:
                    g = f"No record anywhere of {Gf} for him; a move into {Gf} is missing from the sheet, and/or the move to {L} is wrong."
                    conf = "medium"
                add(pid, name, "wrong team for games", f"S{s} s{lo}-{hi}", says, gls, tab_line(pid), g, conf)
            elif k == "chain":
                m = re.match(r"(\w+) @ ([\d.]+) says from (.+?) but log had them on (.+?) \(", d)
                typ, tl, X, Y = m[1], float(m[2]), m[3], m[4]
                prev = [e for e in ev[pid] if e["_tl"] < tl - 1e-9][-1:] or [None]
                gb = gl_before(pid, tl)
                row = next((e for e in ev[pid] if abs(e["_tl"] - tl) < 1e-6 and e["transaction_type"] == typ), None)
                tx = tab_has(pid, X, int(tl) + (1 if tl % 1 >= 0.5 else 0)) or tab_has(pid, X, int(tl))
                says = f"{etxt(row) if row else typ + ' @ ' + str(tl)} says he was on {X}, but the log had him on {Y} (since {etxt(prev[0]) if prev[0] else '?'})"
                if gb:
                    (gs, gn), gf = gb
                    gls = f"last game before it: S{gs} s{gn} for {gf}"
                else:
                    gf, gls = None, "no games before this"
                if gf == X:
                    g = (f"Gamelog and the row agree he was on {X}; the log is missing the move that put him on {X} "
                         f"(after {etxt(prev[0]) if prev[0] else 'his start'}), or that earlier row to {Y} is wrong.")
                    conf = "high" if tx else "medium"
                elif gf == Y:
                    g = f"Gamelog agrees with the log (he was on {Y}); the row's from-team {X} is probably wrong (should be {Y})."
                    conf = "medium"
                else:
                    g = f"Can't tell: no nearby games on either {X} or {Y}. Either this row's team or an earlier row in his history is wrong."
                    conf = "low"
                add(pid, name, "move doesn't chain", lab(tl), says, gls, tab_line(pid), g, conf)
            elif k == "exit":
                m = re.match(r"last played S(\d+), log still has them on (.+?) \(last record: (\w+) @ ([\d.]+)\)", d)
                s, T, rt, rtl = int(m[1]), m[2], m[3], float(m[4])
                g = (f"He stopped playing after S{s} but nothing records him leaving {T}. Most likely released/retired after S{s} "
                     f"(the sheet is missing that row)" +
                     (", or the last signing/trade in the log didn't actually happen." if rt in ("free_agent", "trade", "claim") and int(rtl) >= s else "."))
                add(pid, name, "no exit recorded", f"after S{s}", f"last record: {etxt(ev[pid][-1])}",
                    f"last game S{s} (for {gl_line(pid).split(';')[-1].strip()})", tab_line(pid), g, "medium")
            elif k == "entry":
                if d.startswith("no transactions"):
                    first = min(G[pid]) if G[pid] else None
                    g = ("No rows anywhere in the sheet; first game " + (f"S{first[0]} s{first[1]} for {G[pid][first]}" if first else "?") +
                         ". Probably a very recent addition (S13 draftee/signing) that the sheet hasn't recorded yet.")
                    add(pid, name, "no entry record", "-", "(no rows)", gl_line(pid), tab_line(pid), g, "medium")
                else:
                    m = re.match(r"no inbound record before first game S(\d+)\.(\d+); first log event: (\w+) @ ([\d.]+)", d)
                    g = (f"First log row ({m[3]} at {lab(m[4])}) comes after he already played S{m[1]} s{m[2]}; "
                         f"that row is probably logged a session or two late (or his first signing is missing).")
                    add(pid, name, "entry after first game", f"S{m[1]} s{m[2]}", log_line(pid), gl_line(pid), tab_line(pid), g, "medium")
            elif k in ("exit_gap", "active_gap"):
                add(pid, name, "S13 data gap", "S12-S13", log_line(pid)[-120:], gl_line(pid), tab_line(pid),
                    "The sheet has no S13 in-season transactions, so this can't be checked.", "n/a")

    out.sort(key=lambda r: (r["issue"] == "S13 data gap", r["player_name"], r["when"]))
    cols = ["player_id", "player_name", "issue", "when", "log_says", "gamelog_says", "summary_tab_says", "my_guess", "confidence"]
    with open(ROOT / "data/transaction_log_problem_players.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(out)

    # markdown by player
    byp = collections.OrderedDict()
    for r in out:
        byp.setdefault((r["player_name"], r["player_id"]), []).append(r)
    md = ["# Transaction log: players with remaining problems", "",
          f"{len({r['player_id'] for r in out if r['issue'] != 'S13 data gap'})} players with a checkable problem "
          f"({sum(1 for r in out if r['issue'] != 'S13 data gap')} findings); S13 data-gap players are listed at the end.",
          "Confidence: **high** = gamelog and the sheet's summary tab agree against the log; **medium** = gamelog only; **low** = can't tell.", ""]
    gap = []
    for (nm, pid), rs in byp.items():
        if all(r["issue"] == "S13 data gap" for r in rs):
            gap.append(f"{nm} ({pid})"); continue
        md += [f"## {nm} (id {pid})", f"- **Full log:** {log_line(pid)}", f"- **Gamelogs:** {gl_line(pid)}",
               f"- **Sheet summary tab:** {tab_line(pid)}"]
        for r in rs:
            if r["issue"] == "S13 data gap":
                continue
            md += [f"- **{r['issue']} ({r['when']}, {r['confidence']}):** log: {r['log_says']}. gamelog: {r['gamelog_says']}.",
                   f"  - *My read:* {r['my_guess']}"]
        md.append("")
    md += ["## S13 data gap (cannot be checked)", ", ".join(gap)]
    (ROOT / "data/transaction_log_problem_players.md").write_text("\n".join(md), encoding="utf-8")
    c = collections.Counter((r["issue"], r["confidence"]) for r in out)
    print(len({r['player_id'] for r in out}), "players;", len(out), "findings")
    for k, v in sorted(c.items()): print(" ", k, v)


if __name__ == "__main__":
    main()
