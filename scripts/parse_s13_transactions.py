"""Parse the S13 transactions pasted from Discord (data/s13_transactions_discord.txt) into data/s13_events.csv.

One row per player move: sign / release / retire / declares FA / elects to join the draft class / received in a trade.
Co-GM / GM role changes and pick-only trades are not player moves and are only counted.

Player names are resolved by EXACT (case-insensitive) match only, against the sheet's IDBE tab, docs/generated/all_players.json
and the stint history. Everything else is written with a blank player_id and listed with its near matches in
data/s13_events_unresolved.csv so a person can confirm it. Nothing is guessed.

Time (same axis as time_stints.py; season 13 session 0 = before the first session):
  S12 Playoffs + S13 Pre-FA ........ 12.50  offseason      declaration forms .......... 12.505 offseason
  draft-class elections/retirements  12.52  offseason      Pre-Draft Free Agency ...... 12.53  offseason
  S13 Draft ......................... 12.60  draft          Spring Training ............ 12.65  preseason
  S13 Session k ..................... 13+k/100 in-season (signings take effect for the session, the rest after it)
"""
import collections, csv, difflib, json, re, sys, unicodedata
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import time_stints as T

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = [  # (regex on the heading, tl, session, phase)
    (r"S12 Playoffs", 12.50, 0, "offseason"),
    (r"Declaration Form", 12.505, 0, "offseason"),
    (r"Draft-Class Elections", 12.52, 0, "offseason"),
    (r"Pre-Draft Free Agency", 12.53, 0, "offseason"),
    (r"S13 Draft", 12.60, 0, "draft"),
    (r"Spring Training", 12.65, 0, "preseason"),
    (r"Session (\d+)", None, None, "in-season"),
]
TEAM = {"texcc": "TEX", "tex": "TEX", "fa": "FA"}


def norm(s):
    s = unicodedata.normalize("NFKC", s).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s.strip()).casefold()


def team_of(line):
    m = re.search(r"<:(\w+):\d+>", line)
    return TEAM.get(m.group(1).lower(), m.group(1).upper()) if m else ""


def main():
    names = T.load_names()
    hist = pd.read_csv(ROOT / "data/player_stint_history.csv", dtype={"player_id": str}).fillna("")
    byname = collections.defaultdict(set)
    for k, ids in names.items():
        byname[norm(k)] |= set(ids)
    for r in hist[["player_id", "player_name"]].drop_duplicates().itertuples():
        byname[norm(r.player_name)].add(r.player_id)
    stint_fr = collections.defaultdict(list)           # pid -> [(franchise, last_season)]
    for r in hist.itertuples():
        stint_fr[r.player_id].append((r.franchise, int(r.last_season)))
    allnames = {i: n for n, ids in byname.items() for i in ids}

    overrides = {}
    ovp = ROOT / "data/s13_name_overrides.csv"            # Discord spellings a person confirmed (never guessed)
    if ovp.exists():
        for r in csv.DictReader(open(ovp, encoding="utf-8")):
            overrides[norm(r["discord_name"])] = r["player_id"]

    def resolve(name, team):
        if norm(name) in overrides:
            return [overrides[norm(name)]]
        ids = sorted(byname.get(norm(name), []))
        if len(ids) > 1 and team and team != "FA":
            near = [i for i in ids if any(T.team_match(f, team, ls) for f, ls in stint_fr.get(i, []) if ls >= 11)]
            ids = near or ids
        return ids

    text = (ROOT / "data/s13_transactions_discord.txt").read_text(encoding="utf-8")
    events, unresolved, ignored = [], [], collections.Counter()
    section = None
    block = []                                         # consecutive non-blank lines (for trades)

    def flush(block, section):
        # a trade block: 'X receives <Y> picks' + 'Y receives **Player**'  => the player came from the OTHER team's line
        recs = [(team_of(l), l) for l in block if " receives " in l]
        for tm, l in recs:
            body = l.split(" receives ", 1)[1]
            m = re.fullmatch(r"\*\*([^*]+)\*\*", re.sub(r"<:\w+:\d+>\s*", "", body).strip())
            if m and not re.fullmatch(r"[\d.]+", m.group(1)):
                others = [t for t, ll in recs if ll is not l]
                events.append(dict(section=section, kind="trade", team=tm, from_team=others[0] if others else "", name=m.group(1), raw=l.strip()))
            elif " receives " in l and not m:
                ignored["pick-only trade lines"] += 1

    for line in text.splitlines() + [""]:
        h = re.fullmatch(r"__\*\*(.+?)\*\*__|\*\*__(.+?)__\*\*", line.strip())
        if h:
            flush(block, section); block = []
            title = h.group(1) or h.group(2)
            for pat, tl, ses, ph in SECTIONS:
                m = re.search(pat, title)
                if m:
                    section = dict(title=title, tl=tl if tl is not None else 13 + int(m.group(1)) / 100,
                                   session=ses if ses is not None else int(m.group(1)), phase=ph)
                    break
            else:
                raise SystemExit(f"unknown section heading: {title}")
            continue
        if not line.strip():
            flush(block, section); block = []
            continue
        block.append(line)
        tm = team_of(line)
        body = re.sub(r"<:\w+:\d+>\s*", "", line).strip()
        m = (re.fullmatch(r'"?(sign|release)"?\s+\*\*(.+?)\*\*', body) or None)
        if m:
            events.append(dict(section=section, kind="fa_sign" if m.group(1) == "sign" else "release", team=tm, name=m.group(2), raw=line.strip()))
        elif (m := re.fullmatch(r"claims\s+\*\*(.+?)\*\*\s+off waivers", body)):
            events.append(dict(section=section, kind="waiver_claim", team=tm, name=m.group(1), raw=line.strip()))
        elif (m := re.fullmatch(r"\*\*(.+?)\*\*\s+retires", body)):
            events.append(dict(section=section, kind="retire", team=tm, name=m.group(1), raw=line.strip()))
        elif (m := re.fullmatch(r"\*\*(.+?)\*\*\s+declares Free Agency", body)):
            events.append(dict(section=section, kind="declares_fa", team=tm, name=m.group(1), raw=line.strip()))
        elif (m := re.fullmatch(r"\*\*(.+?)\*\*\s+elects to join the Season (\d+) draft class", body)):
            events.append(dict(section=section, kind="draft_entry", team=tm, name=m.group(1), raw=line.strip(), draft_season=int(m.group(2))))
        elif " receives " in body:
            pass                                       # handled per block
        elif re.search(r"Co-GM|\bGM\b", body):
            ignored["GM / Co-GM role changes"] += 1
        else:
            ignored[f"unparsed: {body[:50]}"] += 1

    rows = []
    for e in events:
        ids = resolve(e["name"], e["team"] if e["kind"] not in ("fa_sign", "waiver_claim") else "")
        s = e["section"]
        row = dict(section=s["title"], tl=s["tl"], season=13, session=s["session"], phase=s["phase"], kind=e["kind"],
                   team=e["team"], from_team=e.get("from_team", ""), name=e["name"], player_id=ids[0] if len(ids) == 1 else "",
                   status=("confirmed" if norm(e["name"]) in overrides else "exact") if len(ids) == 1 else ("ambiguous" if len(ids) > 1 else "no exact match"), raw=e["raw"])
        rows.append(row)
        if len(ids) != 1:
            q = norm(e["name"]); toks = [t for t in re.split(r"\W+", q) if len(t) > 2]
            near = sorted({f"{allnames[i]} ({i})" for n, idl in byname.items() for i in idl
                           if i in allnames and (q in n or n in q or (toks and sum(t in n for t in toks) >= max(1, min(2, len(toks)))))})[:8]
            near = sorted(set(near) | {f"{allnames[i]} ({i})" for n in difflib.get_close_matches(q, list(byname), n=4, cutoff=0.8) for i in byname[n] if i in allnames})[:8]
            unresolved.append(dict(name=e["name"], kind=e["kind"], team=e["team"], section=s["title"], status=row["status"],
                                   candidates="; ".join(f"{i}:{allnames.get(i, '?')}" for i in ids) if len(ids) > 1 else "", near_matches="; ".join(near)))
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "data/s13_events.csv", index=False)
    pd.DataFrame(unresolved).to_csv(ROOT / "data/s13_events_unresolved.csv", index=False)
    print(len(out), "player events:", out.kind.value_counts().to_dict())
    print("name resolution:", out.status.value_counts().to_dict())
    print("ignored:", dict(ignored))


if __name__ == "__main__":
    main()
