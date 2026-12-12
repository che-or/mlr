"""Writes docs/generated/transactions.json for the #/transactions view, from data/transaction_log.csv.
That CSV is the source of truth: records are added to it directly (nothing rebuilds it).

Row types in the log: draft, free_agent, claim, trade, external_gm, release, retirement, free_agency, draft_entry,
gm_stepdown, memorial_roster, plus
  trade_asset  a draft pick / considerations / PTBNL changing hands in a trade (`asset` = the wording, from/to team set,
               same trade_id as the trade's player rows)
  trade_note   free text about a trade (`asset` = the text; no teams). Write a linked player as [[player_id|Name]]
A trade is its trade_id: every player row and asset row with that id is one trade. `overall_pick` is a draft row's overall slot.
Rows are grouped by season (the season the move belongs to: the offseason after S5 is season 6) in log order."""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def generate_transactions():
    d = pd.read_csv(ROOT / "data/transaction_log.csv", dtype=str).fillna("")
    # Ties in the log fall back to player id, but draft picks belong in pick order: reorder each draft's rows by
    # overall pick, in the slots those rows already occupy (a pick with no overall number stays after the numbered ones).
    for _, idx in d[d.transaction_type == "draft"].groupby(["season", "period", "session_num"]).groups.items():
        idx = list(idx)
        picks = d.loc[idx].assign(_o=lambda g: pd.to_numeric(g.overall_pick, errors="coerce").fillna(10**9))
        order = picks.sort_values("_o", kind="stable").index
        d.loc[idx] = d.loc[order].values
    seasons = {}
    for r in d.itertuples():
        asset = r.transaction_type in ("trade_asset", "trade_note")
        row = {"id": int(r.transaction_id), "p": r.period, "s": int(r.session_num or 0),
               "t": "trade" if asset else r.transaction_type, "lab": r.when_label}
        if asset:
            row.update({"pid": 0, "n": r.asset, "asset": 1})
            if r.transaction_type == "trade_note":
                row["nt"] = 1
        else:
            row.update({"pid": int(r.player_id), "n": r.player_name})
        for key, val in (("w", r.window), ("ft", r.from_team), ("tt", r.to_team), ("fa", r.from_abbr), ("ta", r.to_abbr),
                         ("tr", r.trade_id), ("dr", r.draft_round), ("dp", r.draft_pick), ("note", r.note)):
            if val:
                row[key] = val
        if r.overall_pick:
            row["ov"] = int(r.overall_pick)
        if r.is_resign == "True":
            row["rs"] = 1
        if r.after_retirement == "True":
            row["ar"] = 1
        seasons.setdefault(r.season, []).append(row)
    out = ROOT / "docs/generated/transactions.json"
    out.write_text(json.dumps({"seasons": seasons}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"  transactions: {len(d)} rows -> {out.name} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    generate_transactions()
