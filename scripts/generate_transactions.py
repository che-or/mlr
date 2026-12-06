"""Writes docs/generated/transactions.json for the #/transactions view, from data/transaction_log_final.csv.
Rows are grouped by season (the season the move belongs to: the offseason after S5 is season 6) in log order."""
import csv, json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


HIST = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))


def franchise_of(tab_team, season):
    """Trade-tab team ('sea (S2)', 'cle') -> (franchise key, abbreviation in use that season)."""
    t = tab_team.strip().upper()
    if t in HIST:
        key = t
    else:
        base = re.sub(r"\s*\(.*\)", "", t)
        key = next((k for k, eras in HIST.items() if any(e["abbr"] == base and e["start"] <= season <= e["end"] for e in eras)), base)
    abbr = next((e["abbr"] for e in HIST.get(key, []) if e["start"] <= season <= e["end"]), re.sub(r"\s*\(.*\)", "", t))
    return key, abbr


def asset_label(name):
    """'2.4 SEA' / 'SEA 2.4' = the season-2, round-4 draft pick of SEA; considerations and PTBNL pass through."""
    m = re.fullmatch(r"(\d+)\.(\d+)\s+(\w+)|(\w+)\s+(\d+)\.(\d+)", name.strip())
    if m:
        sea, rnd, ab = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(6), m.group(4))
        return f"S{sea} round {rnd} pick ({ab.upper()})"
    return name.strip()


ASSET_NAME = re.compile(r"\d+\.\d+\s+\w+|\w+\s+\d+\.\d+|(future|scouting|cash)\s+considerations?|ptbnl.*", re.I)


def trade_assets(seasons, d):
    """Draft picks / considerations / PTBNL from the workbook's Trade tab (data/cache/sheet_tabs/trade.csv). They join the trade
    whose legacy number matches; trades made only of such assets (no player in the log) become new trades (T391..)."""
    f = ROOT / "data/cache/sheet_tabs/trade.csv"
    if not f.exists():
        return
    rows = [r + [""] * (12 - len(r)) for r in list(csv.reader(open(f, encoding="utf-8")))[1:] if any(c.strip() for c in r)]
    by = {}
    for r in rows:
        by.setdefault(r[3].strip(), []).append(r)
    known = {}                                   # legacy trade number -> our id
    for r in d[d.transaction_type == "trade"].itertuples():
        if r.legacy_trade_id:
            known[r.legacy_trade_id] = r.trade_id
    labels = {}
    lo = ROOT / "data/trade_asset_label_overrides.csv"
    if lo.exists():
        labels = {(r["legacy_trade_id"], r["asset"]): r["label"] for r in csv.DictReader(open(lo, encoding="utf-8"))}
    nxt = int(d[d.transaction_type == "trade"].trade_id.str[1:].astype(int).max()) + 1
    added = new_trades = 0
    for lid, rs in by.items():
        # an 'XXX' row is either a pick / consideration or a player the sheet could not identify (not in the stint log)
        assets = [r for r in rs if r[5].strip() == "XXX" and ASSET_NAME.fullmatch(r[4].strip())]
        if not assets:
            continue
        if lid in known:
            tid, where = known[lid], None
        elif len(assets) == len(rs):             # nothing but picks / considerations: a trade of its own
            tid, nxt, new_trades = f"T{nxt}", nxt + 1, new_trades + 1
            sea, _, ses = rs[0][1].partition(".")
            where = (int(sea), int(ses or 0))
        else:
            continue                             # a trade with a player who is not in the stint log: left out
        for r in assets:
            season = where[0] if where else None
            if where is None:                    # take season/period from the trade's existing rows
                ex = next(x for ss in seasons.values() for x in ss if x.get("tr") == tid)
                season = next(int(k) for k, v in seasons.items() if ex in v)
                p, ses_n, lab = ex["p"], ex["s"], ex["lab"]
            else:
                p, ses_n = ("preseason", 0) if where[1] == 0 else ("regular", where[1])
                lab = f"S{where[0]} preseason" if where[1] == 0 else f"S{where[0]}.{where[1]}"
            fk, fa = franchise_of(r[6], season)
            tk, ta = franchise_of(r[7], season)
            row = {"id": 0, "p": p, "s": ses_n, "t": "trade", "pid": 0, "n": labels.get((lid, r[4].strip())) or asset_label(r[4]), "lab": lab,
                   "ft": fk, "tt": tk, "fa": fa, "ta": ta, "tr": tid, "asset": 1}
            seasons.setdefault(str(season), []).append(row)
            added += 1
    # hand-entered assets / notes, attached to the trade that holds the named player (data/trade_manual_assets.csv)
    mf = ROOT / "data/trade_manual_assets.csv"
    if mf.exists():
        for m in csv.DictReader(open(mf, encoding="utf-8")):
            ex = None
            for k, ss in seasons.items():
                ex = next((x for x in ss if x["t"] == "trade" and x["pid"] == int(m["player_id"])), None)
                if ex:
                    season = int(k); break
            if not ex:
                raise SystemExit(f"trade_manual_assets.csv: no trade row for player {m['player_id']}")
            row = {"id": 0, "p": ex["p"], "s": ex["s"], "t": "trade", "pid": 0, "n": m["label"], "lab": ex["lab"], "tr": ex["tr"], "asset": 1}
            if m["kind"] == "note":
                row["nt"] = 1
            else:
                (row["ft"], row["fa"]), (row["tt"], row["ta"]) = franchise_of(m["from_team"], season), franchise_of(m["to_team"], season)
            seasons[str(season)].append(row)
            added += 1
    print(f"  trade assets: {added} picks/considerations added ({new_trades} asset-only trades)")


def overall_picks():
    """(draft season, round) -> picks made in the earlier rounds, from docs/data/draft_history.json. Overall = that + pick in round.
    It counts the picks recorded per round, so a round with a missing pick shifts every later overall number by one."""
    h = json.loads((ROOT / "docs/data/draft_history.json").read_text(encoding="utf-8"))
    before = {}
    for sea, rounds in h.items():
        run = 0
        for rd in sorted(rounds, key=int):
            before[(sea, rd)] = run
            run += len(rounds[rd])
    return before


def generate_transactions():
    d = pd.read_csv(ROOT / "data/transaction_log_final.csv", dtype=str).fillna("")
    seasons = {}
    before = overall_picks()
    for r in d.itertuples():
        row = {"id": int(r.transaction_id), "p": r.period, "s": int(r.session_num or 0), "t": r.transaction_type,
               "pid": int(r.player_id), "n": r.player_name, "lab": r.when_label}
        for key, val in (("w", r.window), ("ft", r.from_team), ("tt", r.to_team), ("fa", r.from_abbr), ("ta", r.to_abbr),
                         ("tr", r.trade_id), ("dr", r.draft_round), ("dp", r.draft_pick), ("note", r.note)):
            if val:
                row[key] = val
        if r.transaction_type == "draft" and r.draft_round and (r.draft_season, r.draft_round) in before:
            row["ov"] = before[(r.draft_season, r.draft_round)] + int(r.draft_pick)
        if r.is_resign == "True":
            row["rs"] = 1
        if r.after_retirement == "True":
            row["ar"] = 1
        seasons.setdefault(r.season, []).append(row)
    trade_assets(seasons, d)
    out = ROOT / "docs/generated/transactions.json"
    out.write_text(json.dumps({"seasons": seasons}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"  transactions: {len(d)} rows -> {out.name} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    generate_transactions()
