"""How do our changes (retiming, voids, fix stage) change agreement with the sheet's ALL PLAYERS tab?
Compares team-seasons implied by two logs vs the tab's stints. Usage:
  MLR_RAW=1 MLR_OUT=raw.csv python scripts/build_transaction_log.py --cache DIR   # log WITHOUT our changes
  python scripts/compare_log_to_tab.py raw.csv [data/transaction_log.csv]
Lists players who agree with the tab LESS after our changes."""
import collections, csv, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REM = {"release", "retirement"}


def main():
    raw_p = sys.argv[1]; cur_p = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "data/transaction_log.csv")
    tab, tname = collections.defaultdict(set), {}
    for x in list(csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")))[2:]:
        if x and x[0].isdigit() and len(x) > 31:
            tname[x[0]] = x[1]
            if x[5].isdigit() and x[7].isdigit():
                for s in range(int(x[5]), int(x[7]) + 1): tab[x[0]].add((x[2].strip().upper(), s))

    def load(p):
        ev = collections.defaultdict(list)
        for t in csv.DictReader(open(p, encoding="utf-8")):
            if t["player_id"] and t["timeline"] != "" and t["status"] != "void":
                t["_tl"] = float(t["timeline"]); ev[t["player_id"]].append(t)
        return ev

    def implied(es):
        es = sorted(es, key=lambda e: e["_tl"]); out = set(); cur = start = None
        eff = lambda tl: int(tl) + (1 if tl % 1 >= 0.5 else 0)
        def close(end):
            nonlocal cur
            if cur is not None:
                for s in range(eff(start), max(eff(start), int(end)) + 1): out.add((cur.upper(), s))
            cur = None
        for e in es:
            if e["transaction_type"] in REM or (e["transaction_type"] == "unretirement" and not e["to_team"]): close(e["_tl"])
            elif e["to_team"]:
                if cur: close(e["_tl"])
                cur, start = e["to_team"], e["_tl"]
        if cur:
            for s in range(eff(start), 13): out.add((cur.upper(), s))
        return out

    def dis(es, pid):
        tb = {(f, s) for f, s in tab.get(pid, set()) if s <= 12}; im = {(f, s) for f, s in implied(es) if s <= 12}
        m = [x for x in tb - im if (x[0], x[1] - 1) not in im and (x[0], x[1] + 1) not in im]
        e = [x for x in im - tb if (x[0], x[1] - 1) not in tb and (x[0], x[1] + 1) not in tb]
        return m, e

    raw, cur = load(raw_p), load(cur_p)
    worse, better, same = [], 0, 0
    tot = [0, 0]
    for pid in set(raw) | set(cur):
        a, b = dis(raw[pid], pid), dis(cur[pid], pid)
        na, nb = len(a[0]) + len(a[1]), len(b[0]) + len(b[1]); tot[0] += na; tot[1] += nb
        if nb > na: worse.append((pid, na, nb, a, b))
        elif nb < na: better += 1
        else: same += 1
    print(f"{better} players agree with the tab MORE after our changes, {len(worse)} LESS, {same} unchanged; "
          f"total team-season disagreements {tot[0]} -> {tot[1]}")
    for pid, na, nb, a, b in sorted(worse, key=lambda w: -(w[2] - w[1])):
        print(f"  {tname.get(pid, '?')} (id {pid}): {na} -> {nb}; new log-has-but-tab-lacks {sorted(set(b[1]) - set(a[1]))[:4]}; "
              f"new tab-has-but-log-lacks {sorted(set(b[0]) - set(a[0]))[:3]}")


if __name__ == "__main__":
    main()
