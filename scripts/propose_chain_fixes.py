"""Export chain breaks (S4+ by default) with context and a proposed fix.

For each break (a move whose from_team != the team the log already had the player on) try, one at a time:
  retime      - move the row to another point in the player's sequence
  fix_from    - change the row's from_team to the team the log has them on
  insert      - add the missing move into from_team just before the row
and score each by (chain breaks + wrong-team gamelog sessions) for that player. The proposal is the
cheapest option (with a small penalty for edits that invent or alter data).
Writes data/transaction_log_chain_breaks.csv. Usage: python scripts/propose_chain_fixes.py [--min-season 4]
"""
import argparse, collections, csv, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REM = {"release", "retirement"}
PENALTY = {"retime": 0.0, "fix_from": 0.25, "insert": 0.5}


def state_after(cur, e):
    if e["transaction_type"] in REM or (e["transaction_type"] == "unretirement" and not e["to_team"]):
        return ""
    return e["to_team"] if e["to_team"] else cur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-season", type=int, default=4)
    a = ap.parse_args()
    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))
    games = collections.defaultdict(dict)
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1))
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, tm in ((r["Hitter ID"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    games[pid].setdefault((sn, int(r["Session"])), tm.upper())
    log = list(csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")))
    ev = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] != "" and t.get("status") != "void":
            t["_tl"] = float(t["timeline"]); t["_id"] = int(t["transaction_id"]); t["from_team"] = t["from_team"] or t.get("prev_team", "")
            ev[t["player_id"]].append(t)

    def abbr_ok(fr, sn, ab):
        return any(e["abbr"] == ab and e["start"] <= sn <= e["end"] for e in hist.get(fr, []))

    def cost(pid, es):
        es = sorted(es, key=lambda e: (e["_tl"], e["_id"]))
        chain, cur, timeline = 0, None, []
        for e in es:
            if e["from_team"] and cur and e["from_team"] != cur:
                chain += 1
            cur = state_after(cur, e)
            timeline.append((e["_tl"], cur))
        bad = 0
        for (sn, n), ab in games[pid].items():
            if sn > 12:
                continue
            t = sn + n / 100
            st = None
            for tl, c in timeline:
                if tl > t + 1e-9:
                    break
                st = c
            if st is not None and not (st and (abbr_ok(st, sn, ab) or st == ab)):
                bad += 1
        return chain, bad

    def stretches(pid, lo, hi):
        out, cur = [], None
        for (sn, n), ab in sorted(games[pid].items()):
            if not lo <= sn <= hi:
                continue
            if cur and cur[0] == sn and cur[1] == ab:
                cur[3] = n
            else:
                cur = [sn, ab, n, n]; out.append(cur)
        return "; ".join(f"S{s} {ab} s{a_}-{b_}" for s, ab, a_, b_ in out) or "no games"

    def fmt(e):
        return f"{e['timeline']} {e['transaction_type']} {e['from_team'] or '-'}>{e['to_team'] or '-'} [{e['notes'].split(']')[0][1:]}]"

    rows = []
    for pid, es in ev.items():
        es.sort(key=lambda e: (e["_tl"], e["_id"]))
        cur, prev = None, None
        for i, e in enumerate(es):
            if e["from_team"] and cur and e["from_team"] != cur and int(e["_tl"]) >= a.min_season:
                base = sum(cost(pid, es))
                opts = []
                others = [x for x in es if x is not e]
                # retime
                cands = {round(x["_tl"] + 0.0005, 4) for x in others} | {round(min(x["_tl"] for x in others) - 0.0005, 4)}
                for c in sorted(cands):
                    if abs(c - e["_tl"]) < 1e-9:
                        continue
                    old = e["_tl"]; e["_tl"] = c
                    ch, bd = cost(pid, es); e["_tl"] = old
                    opts.append(("retime", ch + bd + PENALTY["retime"], f"move row from {e['timeline']} to {c}", ch, bd, abs(c - e["_tl"])))
                # fix_from
                old = e["from_team"]; e["from_team"] = cur
                ch, bd = cost(pid, es); e["from_team"] = old
                opts.append(("fix_from", ch + bd + PENALTY["fix_from"], f"change from_team {old} -> {cur}", ch, bd, 0.0))
                # insert missing move into from_team
                fake = dict(player_id=pid, transaction_type="trade", from_team="", to_team=e["from_team"], notes="[proposed]",
                            _tl=round(e["_tl"] - 0.0005, 4), _id=10**9, timeline="")
                es.append(fake); ch, bd = cost(pid, es); es.remove(fake)
                opts.append(("insert", ch + bd + PENALTY["insert"], f"insert move into {e['from_team']} just before row", ch, bd, 0.0))
                kind, score, detail, ch, bd, dist = min(opts, key=lambda o: (round(o[1], 3), o[5]))
                nxt = next((g for g in sorted(games[pid].items()) if g[0][0] + g[0][1] / 100 > e["_tl"]), None)
                rows.append({
                    "player_id": pid, "player_name": e["player_name"],
                    "season": int(e["_tl"]),
                    "row_with_break": fmt(e),
                    "log_had_player_on": cur,
                    "row_claims_from": e["from_team"],
                    "previous_log_row": fmt(prev) if prev else "",
                    "gamelog_around": stretches(pid, int(e["_tl"]) - 1, int(e["_tl"]) + 1),
                    "problems_before": round(base, 1),
                    "proposal": kind, "proposal_detail": detail,
                    "problems_after": ch + bd, "chain_after": ch, "wrong_team_sessions_after": bd,
                    "plausibility": ("near" if dist <= 1.0 else "FAR (moved more than a season)") if kind == "retime" else "in place",
                    "all_options": " | ".join(f"{o[0]}:{o[1]:.1f}" for o in sorted(opts, key=lambda o: o[1])[:3]),
                })
            cur = state_after(cur, e)
            prev = e
    rows.sort(key=lambda r: (r["season"], int(r["player_id"])))
    out = ROOT / "data/transaction_log_chain_breaks.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print(len(rows), "breaks;", dict(collections.Counter(r["proposal"] for r in rows)))
    print("fully resolved by proposal:", sum(1 for r in rows if r["problems_after"] == 0))


if __name__ == "__main__":
    main()
