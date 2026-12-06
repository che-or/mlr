"""Find logged transactions that the data doesn't support actually happening.

Two independent checks per inbound transaction (trade, signing, claim, external GM, unretirement, draft):
  gamelog  - after the move and before the player's next team change, did the player play for the
             destination team?  (False only if he played, but never for that team; no games = untestable)
  summary  - for trades: does the sheet's own ALL PLAYERS summary tab (data/sheet_all_players.csv) reference
             the trade id ("Trade #60004") at all?
Writes data/transaction_log_unsupported.csv. Seasons after S12 are ignored (the sheet has no S13 moves).
"""
import collections, csv, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOUND = {"trade", "free_agent", "claim", "external_gm", "unretirement", "draft"}
REMOVAL = {"release", "retirement"}


def main():
    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))
    games = collections.defaultdict(list)
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1))
        if sn > 12:
            continue
        seen = {}
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, tm in ((r["Hitter ID"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    seen.setdefault((pid, int(r["Session"])), tm.upper())
        for (pid, n), tm in seen.items():
            games[pid].append((sn + n / 100, sn, tm))
    for v in games.values():
        v.sort()

    tab_trades = set()
    stints = collections.defaultdict(list)     # pid -> [(franchise key, first season, last season)]
    for row in csv.reader(open(ROOT / "data/sheet_all_players.csv", encoding="utf-8")):
        for c in row:
            tab_trades.update(re.findall(r"Trade #(\w+)", c))
        if row and row[0].isdigit() and len(row) > 7 and row[5].isdigit() and row[7].isdigit():
            stints[row[0]].append((row[2].strip().upper(), int(row[5]), int(row[7])))

    def tab_has(pid, team, tl):
        sn = int(tl) + (1 if tl % 1 >= 0.5 else 0)     # season the move takes effect for
        return any(f == team and a - 1 <= sn <= b + 1 for f, a, b in stints.get(pid, []))

    log = list(csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")))
    ev = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] != "" and t.get("status") != "void":
            t["_tl"] = float(t["timeline"]); t["_id"] = int(t["transaction_id"])
            ev[t["player_id"]].append(t)

    def on(team, sn, ab):
        return any(e["abbr"] == ab and e["start"] <= sn <= e["end"] for e in hist.get(team, [])) or team == ab

    results = []      # (event, verdict, detail)
    for pid, es in ev.items():
        es.sort(key=lambda e: (e["_tl"], e["_id"]))
        for i, e in enumerate(es):
            if e["transaction_type"] not in INBOUND or not e["to_team"] or e["_tl"] >= 13:
                continue
            nxt = next((x for x in es[i + 1:]
                        if x["transaction_type"] in REMOVAL or (x["to_team"] and x["to_team"] != e["to_team"])), None)
            end = nxt["_tl"] if nxt else 13.0
            win = [g for g in games.get(pid, []) if e["_tl"] < g[0] < end]
            if not win:   # includes pass-through moves (A>B then B>C at the same time): B is never played for
                results.append((e, None, "no games before next team change"))
                continue
            ok = any(on(e["to_team"], sn, tm) for _, sn, tm in win)
            tc = collections.Counter(f"S{sn} {tm}" for _, sn, tm in win)
            results.append((e, ok, f"{len(win)} games before next change; teams: " +
                            ", ".join(f"{k} x{v}" for k, v in sorted(tc.items())[:4])))

    by_type = collections.defaultdict(collections.Counter)
    for e, ok, _ in results:
        by_type[e["transaction_type"]]["untestable" if ok is None else "supported" if ok else "UNSUPPORTED"] += 1
    print("event-level gamelog support:")
    for k, v in sorted(by_type.items()):
        print(f"  {k:12} {dict(v)}")

    rows = []
    for e, ok, d in results:
        if ok is False:
            m = re.search(r"trade (\w+)", e["notes"]) if e["transaction_type"] == "trade" else None
            tid = m.group(1) if m else ""
            ack = ("yes" if tid in tab_trades else "NO") if tid else ""
            rows.append(dict(kind="unsupported " + e["transaction_type"], player_id=e["player_id"],
                             player_name=e["player_name"], timeline=e["timeline"],
                             move=f"{e['from_team'] or e['prev_team'] or '-'} > {e['to_team']}",
                             source=e["notes"].split("]")[0][1:], trade_id=tid, summary_tab_mentions_trade=ack,
                             summary_tab_has_stint="yes" if tab_has(e["player_id"], e["to_team"].upper(), e["_tl"]) else "NO",
                             evidence=d))

    # trade-level: ids in the log that the summary tab never mentions
    tr = collections.defaultdict(list)
    for t in log:
        m = re.search(r"\[trade\][^|]*?trade (\w+)", t["notes"])
        if m and t["transaction_type"] == "trade" and t.get("status") != "void":
            tr[m.group(1)].append(t)
    with_players = {k: v for k, v in tr.items() if any(x["player_id"] for x in v)}
    missing = sorted(k for k in with_players if k not in tab_trades)
    print(f"trades with players: {len(with_players)}; referenced by the summary tab: {len(with_players) - len(missing)}; "
          f"NOT referenced: {len(missing)}")
    uns_tr = {r["trade_id"] for r in rows if r["trade_id"]}
    print("  of the unreferenced trades, also gamelog-unsupported:", sorted(set(missing) & uns_tr))
    print("  gamelog-unsupported trades the tab DOES mention:", len(uns_tr - set(missing)))
    for k in missing:
        if k not in uns_tr:
            for x in with_players[k]:
                if x["player_id"]:
                    rows.append(dict(kind="trade not in summary tab", player_id=x["player_id"], player_name=x["player_name"],
                                     timeline=x["timeline"], move=f"{x['from_team']} > {x['to_team']}", source="trade",
                                     trade_id=k, summary_tab_mentions_trade="NO",
                                     summary_tab_has_stint="", evidence=""))
    rows.sort(key=lambda r: (r["kind"], float(r["timeline"] or 0)))
    out = ROOT / "data/transaction_log_unsupported.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows written;", dict(collections.Counter(r["kind"] for r in rows)))


if __name__ == "__main__":
    main()
