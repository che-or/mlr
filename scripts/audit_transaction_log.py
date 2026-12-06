"""Audit data/transaction_log.csv against MLR gamelogs, per player.

For every player who appeared in an MLR regular-season gamelog checks:
  entry   - an inbound record (draft/FA/claim/trade/ext GM/unretire) exists at/before first appearance
  chain   - each move's from_team equals the team the log already had the player on
  teams   - the team the gamelog shows each session matches the team the log says
  exit    - last played before S12 but the log never removes them from a team
  active  - played, but the log says they were removed at that point
  *_gap   - same as exit/active but for S12-S13 players: the sheet has no S13 in-season data
The log holds franchise keys; gamelogs hold era abbreviations, translated via docs/data/mlr_team_history.json.
Writes data/transaction_log_audit.csv.
"""
import csv, collections, glob, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOUND = {"draft", "free_agent", "claim", "trade", "external_gm", "unretirement"}
REMOVAL = {"release", "retirement"}
COVERED = 12  # sheet has no S13 in-season transactions


def team_at(events, tl):
    """Team the log puts the player on at timeline tl ('' = off a team, None = no info yet)."""
    cur = None
    for e in events:
        if float(e["timeline"]) > tl:
            break
        if e["transaction_type"] in REMOVAL or e["transaction_type"] == "unretirement" and not e["to_team"]:
            cur = ""
        elif e["to_team"]:
            cur = e["to_team"]
    return cur


def main():
    log = list(csv.DictReader(open(ROOT / "data/transaction_log.csv", encoding="utf-8")))
    ev = collections.defaultdict(list)
    for t in log:
        if t["player_id"] and t["timeline"] != "" and t.get("status") != "void":
            ev[t["player_id"]].append(t)
    for v in ev.values():
        v.sort(key=lambda t: (float(t["timeline"]), int(t["transaction_id"])))

    app = collections.defaultdict(lambda: collections.defaultdict(set))
    names, latest = {}, 0
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        s = int(re.search(r"_S(\d+)\.csv$", f).group(1))
        latest = max(latest, s)
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, nm, tm in ((r["Hitter ID"], r["Hitter"], r["Batter Team"]),
                                (r["Pitcher ID"], r["Pitcher"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    app[pid][(s, int(r["Session"]))].add(tm.upper())
                    names[pid] = nm

    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))

    def same(season, lt, tms):
        """Log holds franchise keys; gamelogs hold the era abbreviation for that season."""
        return any(e["abbr"] in tms for e in hist.get(lt, []) if e["start"] <= season <= e["end"]) or lt in tms and lt not in hist

    findings = []

    def flag(pid, kind, detail):
        findings.append({"player_id": pid, "player_name": names.get(pid, ""), "check": kind, "detail": detail})

    for pid, sess in app.items():
        events = ev.get(pid, [])
        first = min(sess)
        first_tl = first[0] + first[1] / 100
        if not events:
            flag(pid, "entry", "no transactions at all in log")
            continue
        if not any(e["transaction_type"] in INBOUND and float(e["timeline"]) <= first_tl for e in events):
            flag(pid, "entry", f"no inbound record before first game S{first[0]}.{first[1]}; "
                               f"first log event: {events[0]['transaction_type']} @ {events[0]['timeline']}")
        cur = None
        for e in events:
            frm = e["from_team"] or e.get("prev_team", "")   # FA signings carry the sheet's old team in prev_team
            if frm and cur and frm != cur:
                flag(pid, "chain", f"{e['transaction_type']} @ {e['timeline']} says from {frm} "
                                   f"but log had them on {cur} ({e['notes'][:40]})")
            if e["transaction_type"] in REMOVAL:
                cur = ""
            elif e["to_team"]:
                cur = e["to_team"]
        bad = collections.defaultdict(list)
        for (s, n), tms in sorted(sess.items()):
            if s > COVERED:
                continue
            lt = team_at(events, s + n / 100)
            if lt is None:
                continue
            if not lt or not same(s, lt, tms):
                bad[(s, lt, tuple(sorted(tms)))].append(n)
        for (s, lt, tms), ns in bad.items():
            flag(pid, "teams", f"S{s} sessions {ns[0]}-{ns[-1]} ({len(ns)}): gamelog {'/'.join(tms)}, log says {lt or 'off roster'}")

        last_season = max(s for s, _ in sess)
        end_state = team_at(events, 999)
        last_ev = events[-1]
        gap = "_gap" if last_season >= COVERED else ""
        if last_season < latest:
            if end_state:
                flag(pid, "exit" + gap, f"last played S{last_season}, log still has them on {end_state} "
                                        f"(last record: {last_ev['transaction_type']} @ {last_ev['timeline']})")
        elif end_state == "":
            flag(pid, "active_gap", f"played S{latest} but log says removed "
                                    f"({last_ev['transaction_type']} @ {last_ev['timeline']})")

    with open(ROOT / "data/transaction_log_audit.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["player_id", "player_name", "check", "detail"])
        w.writeheader(); w.writerows(findings)
    c = collections.Counter(x["check"] for x in findings)
    print(f"{len(app)} MLR players (latest season S{latest}); findings: {dict(c)}")
    print("players with any non-gap finding:", len({x['player_id'] for x in findings if not x['check'].endswith('_gap')}))


if __name__ == "__main__":
    main()
