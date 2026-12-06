"""One list of every player who still has an issue, merged from: the gamelog audit, the ALL PLAYERS tab comparison
(tab_disagreements.csv, excluding 'both ends recorded' phantom teams) and the player team history flags.
Run audit_transaction_log.py, build_player_team_sheet.py and report_tab_disagreements.py first.
Writes data/players_with_issues.csv and .md. S13 in-season gaps (sheet has no S13 moves) are listed separately."""
import collections, csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    P = collections.defaultdict(lambda: {"name": "", "issues": []})
    S13 = {}
    for a in csv.DictReader(open(ROOT / "data/transaction_log_audit.csv", encoding="utf-8")):
        if a["check"].endswith("_gap"):
            S13[a["player_id"]] = a["player_name"]; continue
        P[a["player_id"]]["name"] = a["player_name"]
        kind = {"chain": "Move doesn't chain (from-team wrong or a move is missing)", "teams": "Log puts him on a different team than the gamelogs",
                "exit": "No record of him leaving (stopped playing)", "entry": "No record of how he joined"}[a["check"]]
        P[a["player_id"]]["issues"].append((kind, a["detail"]))
    for r in csv.DictReader(open(ROOT / "data/tab_disagreements.csv", encoding="utf-8")):
        c = r["category"][:2]
        if c in ("X0", "E."):
            continue
        kind = {"X1": "Team he was logged on but never left on record (exit missing)", "X2": "Team he was logged on with no exit at all",
                "A.": "Tab + gamelogs show a team the log lacks", "A2": "Tab shows a team the log lacks"}.get(c, r["category"])
        P[r["player_id"]]["name"] = P[r["player_id"]]["name"] or r["player_name"]
        P[r["player_id"]]["issues"].append((kind, f"{r['team']} {r['seasons']}: {r['suggested_action']}"))
    for r in csv.DictReader(open(ROOT / "data/player_team_history.csv", encoding="utf-8")):
        for fl in r["Flags"].split(" | "):
            if fl.startswith(("UNKNOWN", "ALL PLAYERS TAB DISAGREES", "ACQUISITION LOGGED AFTER", "TAB SAYS")) :
                kind = "Unknown how he got to / left a team" if fl.startswith("UNKNOWN") else "ALL PLAYERS tab disagrees with the log's arrival/departure" if "DISAGREES" in fl or fl.startswith("TAB SAYS") else "Acquisition logged after his first game"
                P[r["Player ID"]]["name"] = P[r["Player ID"]]["name"] or r["Player Name"]
                P[r["Player ID"]]["issues"].append((kind, f"{r['Franchise']} {r['Seasons']}: {fl}"))
    rows = []
    for pid, d in sorted(P.items(), key=lambda kv: int(kv[0])):
        seen, kinds = set(), []
        for k, det in d["issues"]:
            if (k, det) not in seen:
                seen.add((k, det)); kinds.append((k, det))
        rows.append({"player_id": pid, "player_name": d["name"], "issue_count": len(kinds),
                     "issue_types": " | ".join(sorted({k for k, _ in kinds})), "details": " || ".join(f"[{k.split(' (')[0][:28]}] {det[:170]}" for k, det in kinds)})
    with open(ROOT / "data/players_with_issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    tc = collections.Counter(k for r in rows for k in r["issue_types"].split(" | "))
    with open(ROOT / "data/players_with_issues.md", "w", encoding="utf-8") as f:
        f.write(f"# Players with remaining issues ({len(rows)})\n\n")
        for k, v in tc.most_common(): f.write(f"- {v} players: {k}\n")
        f.write("\n")
        for r in rows:
            f.write(f"## {r['player_name']} (id {r['player_id']}) - {r['issue_count']} issue(s)\n")
            for d in r["details"].split(" || "): f.write(f"- {d}\n")
            f.write("\n")
        f.write(f"\n# S13 data gap (sheet has no S13 in-season moves): {len(S13)} players\n\n" + ", ".join(sorted(S13.values())) + "\n")
    print(len(rows), "players with issues;", len(S13), "S13-gap players listed separately")
    for k, v in tc.most_common(): print(f"  {v:3} {k}")
    return rows


if __name__ == "__main__":
    main()
