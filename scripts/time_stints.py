"""Step 3: put a season + session on the start and end of every stint in data/player_stint_history.csv.

Sources: the event tabs of the community sheet (trade, offseason/mid-season releases and FA signings, retirements,
external GM, draft, S3), validated against the MLR gamelogs (regular season + playoffs).

Time convention (same as the rest of the project): a (season, session) pair, where session 0 = before the season's first
session (offseason / draft / preseason; phase says which). A logged in-season trade/release/claim/retirement happens
AFTER the logged session, so the old team can play in that session; FA signings take effect FOR that session. Because
that is not always true, every pick is checked against the gamelogs and `*_check` says how well it fits.

Writes data/player_stint_times.csv (+ data/player_stint_times_problems.csv). Tab CSVs are cached under data/cache/sheet_tabs.
"""
import csv, collections, glob, io, json, re, sys, urllib.request
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SHEET = "1Y_yTItWh4WEm64yQ5C93zWqwBMrA3O5qq1XjsTykkB0"
GIDS = {"trade": 59835754, "off_rel": 162321854, "off_fa": 389156800, "retire": 1341562369, "mid_rel": 698796471,
        "mid_fa": 2014343826, "ext_gm": 2041276256, "draft": 1366622041, "idbe": 2092229161, "s3": 1433091769}
CACHE = ROOT / "data/cache/sheet_tabs"
HIST = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))
INF = 9999.0
def _trade_time():
    f = ROOT / "data/trade_time_overrides.csv"
    if not f.exists():
        return {}
    d = pd.read_csv(f, dtype=str).fillna("")
    return {r["trade_id"]: (int(r["season"]), int(r["session"])) for r in d.to_dict("records")}


TRADE_TIME = _trade_time()
def _load_memorial():
    f = Path(__file__).resolve().parent.parent / "data/memorial_roster_dates.csv"
    out = {}
    if f.exists():
        import csv
        for r in csv.DictReader(open(f, encoding="utf-8")):
            out[r["player_id"]] = (int(r["season"]), int(r["session"]))
    return out
MEMORIAL = _load_memorial()
VOID_TRADE_ROWS = {("2166", "20056"), ("1979", "20063"), ("1979", "20064")}   # user: Lemmy Fraser was pulled from trade #20056 and stayed with SEA; Ambiorix Madhavapeddy was pulled from #20063/#20064 (user)


def tab(key, refresh=False):
    p = CACHE / f"{key}.csv"
    if refresh or not p.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        p.write_text(urllib.request.urlopen(f"https://docs.google.com/spreadsheets/d/{SHEET}/export?format=csv&gid={GIDS[key]}").read().decode("utf-8"), encoding="utf-8")
    return [r for r in csv.reader(io.StringIO(p.read_text(encoding="utf-8"), newline="")) if any(x.strip() for x in r)]


def c(r, i):
    return r[i].strip() if i < len(r) else ""


def toint(x):
    return int(x) if x.strip().isdigit() else -1


def split_ses(s):
    m = re.fullmatch(r"(\d+)(?:\.(\d+))?", s.strip())
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else 0) if m else (None, None)


# ---- teams ------------------------------------------------------------------------------------------------------------
def norm_abbr(s):
    s = re.sub(r"\s+", " ", s.strip().upper())
    return {"TBDR": "TBD", "SF": "SFG", "LA": "LAD"}.get(s, s)


def team_match(fr, abbr, season):
    """Does sheet team text `abbr` (any era) denote franchise key `fr`, around `season`?"""
    a = norm_abbr(abbr)
    if not a or a in ("FA", "X"):
        return False
    if a == fr.upper():
        return True
    base = re.sub(r"\s*\(.*\)$", "", a)
    for e in HIST.get(fr, []):
        if e["abbr"] == base and (season is None or e["start"] - 1 <= season <= e["end"] + 1):
            return True
    if base == re.sub(r"\s*\(.*\)$", "", fr.upper()):
        return True
    return False


# ---- gamelog windows --------------------------------------------------------------------------------------------------
def franchise_of(ab, sn):
    cand = [k for k, eras in HIST.items() for e in eras if e["abbr"] == ab and e["start"] <= sn <= e["end"]]
    return cand[0] if len(cand) == 1 else None


def load_games():
    """(pid, season, franchise) -> [window per visit]; window = (first_tl, last_tl, first_label, last_label).
    Visits (unbroken runs with one franchise inside a season, regular season then playoffs) come from
    data/player_franchise_seasons.csv, which player_franchises_from_gamelogs.py writes."""
    def tl_lab(season, order):
        if order >= 10000:
            k = order - 10000
            return season + 0.2 + k / 1000, f"S{season} playoffs {k}"
        return season + order / 100, f"S{season}.{order}"
    g = collections.defaultdict(list)
    ps = pd.read_csv(ROOT / "data/player_franchise_seasons.csv", dtype={"pid": str}).sort_values(["pid", "season", "franchise", "first_ord"])
    for r in ps.itertuples():
        (t0, l0), (t1, l1) = tl_lab(r.season, int(r.first_ord)), tl_lab(r.season, int(r.last_ord))
        g[(r.pid, int(r.season), r.franchise)].append((t0, t1, l0, l1))
    return g


# ---- events -----------------------------------------------------------------------------------------------------------
def ev(pid, kind, tl, season, session, phase, frm="", to="", tid="", src="", row=0, **kw):
    return dict(pid=pid, kind=kind, tl=round(tl, 4), season=season, session=session, phase=phase, frm=frm, to=to, tid=tid,
                src=src, row=row, **kw)


def after_inseason(s, n, **kw):
    """event logged at S.n; n>0: takes effect after that session; n==0: preseason of season s"""
    return (s + n / 100, s, n, "in-season") if n > 0 else (s - 1 + 0.65, s, 0, "preseason")


def parse_events(names):
    E = collections.defaultdict(list)

    def add(e):
        if e["pid"]:
            E[e["pid"]].append(e)

    for i, r in enumerate(tab("trade")[1:], 2):
        s, n = split_ses(c(r, 1)); pid = c(r, 5)
        if s is None or not pid.isdigit() or (pid, c(r, 3)) in VOID_TRADE_ROWS:
            continue
        s, n = TRADE_TIME.get(c(r, 3), (s, n))                 # a person moved this trade to the session that fits the gamelogs
        tl, ss, sn, ph = after_inseason(s, n) if n >= 0 else (s + 0.5, s + 1, 0, "offseason")   # session -1 = offseason after season s
        add(ev(pid, "trade", tl, ss, sn, ph, c(r, 6), c(r, 7), c(r, 3), "trade", i))
    for i, r in enumerate(tab("off_rel")[1:], 2):
        if c(r, 0).isdigit() and c(r, 3).isdigit():
            N = int(c(r, 0)); add(ev(c(r, 3), "release", N + 0.5, N + 1, 0, "offseason", c(r, 1), "", "", "off_rel", i, post=N))
    for i, r in enumerate(tab("off_fa")[1:], 2):
        if c(r, 0).isdigit() and c(r, 5).isdigit():
            N = int(c(r, 0))
            if norm_abbr(c(r, 3)) == "FA":
                add(ev(c(r, 5), "release", N + 0.5, N + 1, 0, "offseason", c(r, 2), "", "", "off_fa(FA)", i, post=N))
            else:
                add(ev(c(r, 5), "fa_sign", N + 0.51, N + 1, 0, "offseason", c(r, 2), c(r, 3), "", "off_fa", i, post=N))
    for i, r in enumerate(tab("mid_rel")[1:], 2):
        s, n = split_ses(c(r, 0)); pid = c(r, 3)
        if s is None or not pid.isdigit():
            continue
        tl, ss, sn, ph = after_inseason(s, n)
        add(ev(pid, "release", tl, ss, sn, ph, c(r, 1), "", "", "mid_rel", i))
        if c(r, 4):
            add(ev(pid, "claim", tl, ss, sn, ph, c(r, 1), c(r, 4), "", "mid_rel", i))
    for i, r in enumerate(tab("mid_fa")[1:], 2):
        s, n = split_ses(c(r, 0)); pid = c(r, 4)
        if s is None or not pid.isdigit():
            continue
        if n > 0:
            add(ev(pid, "fa_sign", s + n / 100, s, n, "in-season", c(r, 1), c(r, 2), "", "mid_fa", i))
        else:
            add(ev(pid, "fa_sign", s - 1 + 0.65, s, 0, "preseason", c(r, 1), c(r, 2), "", "mid_fa", i))
    for i, r in enumerate(tab("retire")[1:], 2):
        s, n = split_ses(c(r, 0)); pid = c(r, 3)
        if s is None or not pid.isdigit():
            continue
        tl, ss, sn, ph = after_inseason(s, n)
        add(ev(pid, "retire", tl, ss, sn, ph, c(r, 1), "", "", "retire", i, ident=(s, n)))
        us, un = split_ses(c(r, 4))
        if us is not None:
            add(ev(pid, "unretire", (us + un / 100) if un else us - 1 + 0.65, us, un, "in-season" if un else "preseason", "", "", "", "retire(unretire)", i))
    for i, r in enumerate(tab("ext_gm")[1:], 2):
        s, n = split_ses(c(r, 0))
        if s is None:
            continue
        tl, ss, sn, ph = after_inseason(s, n)
        if c(r, 4).isdigit():
            add(ev(c(r, 4), "ext_gm", tl, ss, sn, ph, c(r, 1), c(r, 2), "", "ext_gm", i))
        if c(r, 8).isdigit() and c(r, 10):      # the outgoing GM becomes a player on `NewTeam`
            add(ev(c(r, 8), "gm_stepdown", tl, ss, sn, ph, "", c(r, 10), "", "ext_gm(old GM)", i))
    for i, r in enumerate(tab("draft")[1:], 2):
        if c(r, 0).isdigit() and c(r, 7).isdigit():
            n = int(c(r, 0)); add(ev(c(r, 7), "draft", n - 1 + 0.6, n, 0, "draft", "", c(r, 5), "", "draft", i, ident=(n, toint(c(r, 1)), toint(c(r, 2)))))
    for i, r in enumerate(tab("s3")[1:], 2):
        ses, name, old, new = c(r, 0), c(r, 1), c(r, 2), c(r, 3)
        pids = names.get(name.lower(), [])
        if not name or len(pids) != 1:
            continue
        pid = pids[0]
        o, nw = norm_abbr(old) not in ("", "FA"), norm_abbr(new) not in ("", "FA")
        if ses == "ASB":
            tl, sn, ph = 3.08, 8, "in-season"; sn = 0
        elif ses == "0":
            tl, sn, ph = 2.65, 0, "preseason"
        elif ses.isdigit():
            tl, sn, ph = 3 + int(ses) / 100, int(ses), "in-season"
        else:
            continue
        kind = "fa_sign" if (nw and not o) else "release" if (o and not nw) else "trade"
        add(ev(pid, kind, tl, 3, sn if ph == "in-season" else 0, "ASB" if ses == "ASB" else ph, old if o else "", new if nw else "", "", "s3", i))
    # moves a person dated for us when the sheet row has no usable session (e.g. an external-GM row dated "2.x")
    pm = ROOT / "data/manual_events.csv"
    if pm.exists():
        for i, r in enumerate(pd.read_csv(pm, dtype=str).fillna("").to_dict("records"), 2):
            if r.get("after_season"):                       # an offseason move after season N (same axis as the off_rel tab)
                N = int(r["after_season"])
                add(ev(r["player_id"], r["kind"], N + 0.5, N + 1, 0, "offseason", r["frm"], r["to"], "", "manual", i, post=N, note=r["note"]))
                continue
            tl, ss, sn, ph = after_inseason(int(r["season"]), int(r["session"]))
            add(ev(r["player_id"], r["kind"], tl, ss, sn, ph, r["frm"], r["to"], "", "manual", i, note=r["note"],
                   **({"ident": (ss, sn)} if r["kind"] == "retire" else {})))
    # S13 moves pasted from Discord (the sheet stops at S12): data/s13_events.csv, exact-name matches only
    p13 = ROOT / "data/s13_events.csv"
    if p13.exists():
        d13 = pd.read_csv(p13, dtype=str).fillna("")
        for i, r in enumerate(d13[d13.status.isin(["exact", "confirmed"])].to_dict("records"), 2):
            k, t = r["kind"], r["team"] if r["team"] != "FA" else ""
            kind = {"fa_sign": "fa_sign", "release": "release", "retire": "retire", "declares_fa": "release", "draft_entry": "release", "trade": "trade", "waiver_claim": "claim"}[k]
            frm = {"fa_sign": "", "waiver_claim": "", "trade": r["from_team"]}.get(k, t)
            to = t if k in ("fa_sign", "trade", "waiver_claim") else ""
            ses = int(r["session"]); ph = r["phase"]
            add(ev(r["player_id"], kind, float(r["tl"]), 13, ses, ph, frm, to, "", "discord S13", i, note=r["section"]))
    fo = ROOT / "data/event_time_overrides.csv"           # single-player moves a person moved to the session that fits the gamelogs
    if fo.exists():
        ov = {(r["src"], int(r["row"])): (int(r["season"]), int(r["session"])) for r in pd.read_csv(fo, dtype=str).fillna("").to_dict("records")}
        for evs in E.values():
            for e in evs:
                k = (e["src"], e["row"])
                if k in ov:
                    e["tl"], e["season"], e["session"], e["phase"] = (lambda a: (round(a[0], 4), a[1], a[2], a[3]))(after_inseason(*ov[k]))
    fi = ROOT / "data/event_id_overrides.csv"             # a sheet row carries the wrong player ID: move that one event to the right player
    if fi.exists():
        for r in pd.read_csv(fi, dtype=str).fillna("").to_dict("records"):
            for e in list(E.get(r["old_id"], [])):
                if e["src"] == r["src"] and e["row"] == int(r["row"]):
                    E[r["old_id"]].remove(e); e["pid"] = r["new_id"]; E[r["new_id"]].append(e)
    return E


def load_names():
    names = collections.defaultdict(list)
    for r in tab("idbe"):
        if len(r) >= 2 and r[0].strip().isdigit():
            names[r[1].strip().lower()].append(r[0].strip())
    for p in json.loads((ROOT / "docs/generated/all_players.json").read_text(encoding="utf-8")):
        for nm in [p["Name"], *(p.get("Former Names") or [])]:
            if str(p["ID"]) not in names[nm.lower()]:
                names[nm.lower()].append(str(p["ID"]))
    return names


# ---- matching ---------------------------------------------------------------------------------------------------------
JOIN_KINDS = {"draft": ["draft"], "free_agent": ["fa_sign", "unretire", "gm_stepdown"], "trade": ["trade"], "waiver_claim": ["claim"],
              "external_gm": ["ext_gm", "gm_stepdown"]}
LEAVE_KINDS = {"retired": ["retire"], "released": ["release", "fa_sign"], "free_agency": ["fa_sign", "release"], "trade": ["trade"],
               "external_gm": ["ext_gm"], "draft_entry": ["release", "fa_sign"], "gm_stepdown": ["ext_gm", "gm_stepdown", "release", "retire"],
               "memorial_roster": ["release", "retire", "fa_sign", "trade", "ext_gm"]}
ANY = ["trade", "release", "claim", "fa_sign", "retire", "ext_gm", "gm_stepdown", "draft", "unretire"]


def ses_label(e):
    return {"draft": f"S{e['season']} draft", "preseason": f"S{e['season']} preseason", "offseason": f"S{e['season'] - 1} offseason", "ASB": "S3 ASB"}.get(
        e["phase"], f"S{e['season']}.{e['session']}")


def pick(cands, anchor):
    return min(cands, key=lambda x: (x[0], x[1], abs(x[2]["tl"] - anchor)))


def violation(e, lo, hi):
    return max(0.0, lo - e["tl"]) + max(0.0, e["tl"] - hi)


def find(events, st, side, lo, hi, anchor):
    """Best event for the start or end of a stint -> (event|None, violation, n_candidates, how)."""
    F = st["franchise"]
    reason, detail = (st["join_reason"], st["join_detail"]) if side == "start" else (st["leave_reason"], st["leave_detail"])
    kinds = (JOIN_KINDS if side == "start" else LEAVE_KINDS).get(reason, ANY)
    prev_leave = st.get("_prev_leave", "")
    if side == "start" and (str(st["join_source"]).startswith("inferred") or reason == "free_agent") and prev_leave == "retired":
        kinds = kinds + ["unretire"]
    team_field = "to" if side == "start" else "frm"

    def okteam(e):
        if e["kind"] == "unretire":
            return True
        if e["kind"] == "gm_stepdown" and side == "end":
            t = re.sub(r"^joined\s+", "", str(detail).strip(), flags=re.I)
            return bool(e["to"]) and norm_abbr(e["to"]) == norm_abbr(t)
        if e["kind"] == "draft" and side == "end":
            return False
        t = e[team_field]
        return bool(t) and team_match(F, t, e["season"] if e["kind"] != "release" or e["phase"] != "offseason" else e["season"] - 1) \
            or (e["kind"] == "fa_sign" and side == "end" and e["frm"] and team_match(F, e["frm"], e["season"]))

    pool = [e for e in events if e["kind"] in kinds and okteam(e)]
    how = "kind+team"
    # identity hints from the sheet's own wording
    hint = []
    m = re.search(r"Trade #(\w+)", str(detail))
    if m:
        hint = [e for e in pool if e["kind"] == "trade" and str(e["tid"]) == m.group(1)]
    m = re.search(r"(?:Retired|Claimed) S(\d+)\.(\d+)", str(detail))
    if m and not hint:
        hint = [e for e in pool if (e["season"], e["session"]) == (int(m.group(1)), int(m.group(2)))
                or (e["kind"] == "retire" and e.get("ident") == (int(m.group(1)), int(m.group(2))))]
    m = re.search(r"(\d+)\.(\d+)\.(\d+) / |S(\d+) R(\d+) #(\d+)", str(detail))
    if m and reason == "draft" and not hint:
        g = [int(x) for x in m.groups() if x]
        hint = [e for e in pool if e["kind"] == "draft" and e.get("ident") == tuple(g)]
    m = re.fullmatch(r"(?:Released|Signed) S(\d+)", str(detail).strip())
    if m and not hint:
        n = int(m.group(1))
        hint = [e for e in pool if n in (e["season"], e["season"] - 1, e.get("post"))]
    if reason in ("free_agency", "external_gm", "gm_stepdown") and not hint and detail:
        t = re.sub(r"^(?:lost to|joined)\s+", "", str(detail).strip(), flags=re.I)
        hint = [e for e in pool if e["to"] and norm_abbr(e["to"]) == norm_abbr(t)]
    if reason == "draft_entry" and side == "end":   # entering the draft: a release/FA exit, or the draft itself
        m = re.search(r"S(\d+)", str(detail))
        n = int(m.group(1)) if m else None
        pool = pool + [e for e in events if e["kind"] == "draft" and (n is None or e["season"] == n)]
    broad = list(pool)
    how = "kind+team"
    if hint:
        pool, how = hint, "exact"
    elif not pool:
        pool = broad = [e for e in events if e["kind"] in ANY and okteam(e)]
        how = "any-kind+team"
    if not pool:
        return None, 0.0, 0, "none"
    best = pick([(violation(e, lo, hi), 0, e) for e in pool], anchor)
    if hint and best[0] > 0.03 and broad:     # sheet wording points at an event the gamelogs contradict: take the best fit
        alt = pick([(violation(e, lo, hi), 0, e) for e in broad], anchor)
        if alt[0] < best[0]:
            best, how = alt, "best fit (sheet wording contradicted by gamelogs)"
    return best[2], best[0], len(pool), how


def main():
    refresh = "--refresh" in sys.argv
    if refresh:
        for k in GIDS:
            tab(k, True)
    names = load_names()
    E = parse_events(names)
    games = load_games()
    h = pd.read_csv(ROOT / "data/player_stint_history.csv", dtype={"player_id": str}).fillna("")
    out, problems, stats = [], [], collections.Counter()
    for pid, g in h.groupby("player_id", sort=False):
        stints = g.to_dict("records")
        used = collections.Counter()
        for s in stints:
            wins = []
            if s["from_gamelog"]:
                for y in str(s["seasons"]).split():
                    vs = games.get((pid, int(y), s["franchise"]), [])
                    # a player who returns to a team inside a season has one visit window per return: the k-th stint
                    # with this franchise in this season gets the k-th visit
                    k = used[(s["franchise"], y)]; used[(s["franchise"], y)] += 1
                    if vs:
                        wins.append(vs[min(k, len(vs) - 1)])
            s["_first"], s["_last"] = (min(w[0] for w in wins), max(w[1] for w in wins)) if wins else (None, None)
            s["_fl"] = min(wins, key=lambda w: w[0])[2] if wins else ""
            s["_ll"] = max(wins, key=lambda w: w[1])[3] if wins else ""
        evs = sorted(E.get(pid, []), key=lambda e: e["tl"])
        for i, s in enumerate(stints):
            s["_orig"] = s["stint"]
        # order: gamelog stints by first game; no-game stints by the time of their (exactly identified) start/end event
        keys, last_key = [], -INF
        for s in stints:
            k = s["_first"]
            if k is None:
                found, exact = {}, {}
                for side in ("end", "start"):
                    e, v, n, how = find(evs, dict(s, _prev_leave=""), side, -INF, INF, 0)
                    if e is not None and (how == "exact" or (how == "kind+team" and n == 1 and v == 0)):     # a single clean candidate also places the stint
                        found[side] = e; exact[side] = how == "exact"
                if "start" in found and exact.get("start") and not exact.get("end", True):
                    k = found["start"]["tl"] + 0.0001                 # only the start is identified exactly: trust it over a loose end match
                elif "start" in found and ("end" not in found or (abs(found["end"]["tl"] - found["start"]["tl"]) < 1e-6 and s["leave_reason"] != "trade")):
                    k = found["start"]["tl"] + 0.0001                 # starts and ends in one session: place it by its start
                elif "end" in found:
                    k = found["end"]["tl"] - 0.0001
            k = last_key + 1e-6 if k is None else k
            keys.append(k); last_key = k
        if keys != sorted(keys):
            stats["players re-ordered"] += 1
        stints = [s for _, _, s in sorted(zip(keys, range(len(stints)), stints), key=lambda x: (x[0], x[1]))]
        for i, s in enumerate(stints):
            s["_prev_leave"] = stints[i - 1]["leave_reason"] if i else ""
            # bounds from neighbouring stints that have games
            prev_g = next((x for x in reversed(stints[:i]) if x["_first"] is not None), None)
            next_g = next((x for x in stints[i + 1:] if x["_first"] is not None), None)
            own = s["_first"] is not None
            lo_s = prev_g["_last"] if prev_g else -INF
            hi_s = s["_first"] if own else (next_g["_first"] if next_g else INF)
            lo_e = s["_last"] if own else (prev_g["_last"] if prev_g else -INF)
            hi_e = next_g["_first"] if next_g else INF
            row = dict(s); row["stint"] = i + 1; nxt_first = next_g["_first"] if next_g else None; start_tl = None
            for side, lo, hi, anchor in (("start", lo_s, hi_s, hi_s if hi_s < INF else lo_s), ("end", lo_e, hi_e, lo_e if lo_e > -INF else hi_e)):
                if side == "end" and i == len(stints) - 1 and not s["leave_reason"]:
                    row.update({f"{side}_check": "active / no end recorded"}); continue
                if side == "end" and not own and start_tl is not None:      # a no-game stint cannot end before it starts
                    lo = max(lo, start_tl)
                e, v, n, how = find(evs, s, side, lo, hi, anchor if abs(anchor) < INF else 0)
                if side == "start":
                    start_tl = e["tl"] if e is not None else None
                if e is None and side == "end" and s["leave_reason"] == "memorial_roster":
                    mr = MEMORIAL.get(str(s["player_id"]))
                    if mr:                          # user-supplied date: data/memorial_roster_dates.csv
                        row.update({"end_season": mr[0], "end_session": mr[1], "end_phase": "in-season", "end_label": f"S{mr[0]}.{mr[1]}",
                                    "end_tl": mr[0] + mr[1] / 100, "end_source": "memorial_roster_dates.csv", "end_check": "ok: memorial roster (user date)", "end_how": "user"})
                    else:
                        row.update({"end_check": "ok: memorial roster (indefinite, no end event)"})
                    stats["end: ok"] += 1; continue
                if e is None:                       # fall back to the gamelog window
                    gl = (s["_fl"] if side == "start" else s["_ll"])
                    row.update({f"{side}_label": gl, f"{side}_source": "gamelog only", f"{side}_check": "no sheet event" if gl else "no event, no games"})
                    stats[f"{side}: no event"] += 1
                    continue
                sess = round(v * 100)
                if v == 0:
                    chk = "ok"
                    if e["phase"] in ("in-season", "ASB") and own:
                        # the logged session itself: old team may still play in it, or the new team may already
                        if side == "end" and abs(s["_last"] - e["tl"]) < 1e-6:
                            chk = "ok: old team played in the logged session"
                        elif side == "start" and abs(s["_first"] - e["tl"]) < 1e-6 and e["kind"] != "fa_sign":
                            chk = "ok: new team played in the logged session"
                        elif side == "start" and abs(s["_first"] - e["tl"]) < 1e-6:
                            chk = "ok: signed for the logged session"
                        elif side == "end" and nxt_first is not None and abs(nxt_first - e["tl"]) < 1e-6:
                            chk = "ok: next team played in the logged session"
                else:
                    chk = f"off by {sess} session{'s' if sess != 1 else ''}" if v < 0.5 else "conflict with gamelogs"
                row.update({f"{side}_season": e["season"], f"{side}_session": e["session"], f"{side}_phase": e["phase"],
                            f"{side}_label": ses_label(e), f"{side}_tl": e["tl"], f"{side}_source": f"{e['src']} row {e['row']}"
                            + (f" (trade {e['tid']})" if e["tid"] else ""), f"{side}_check": chk, f"{side}_how": how, f"{side}_candidates": n})
                stats[f"{side}: {chk.split(':')[0] if chk.startswith('ok') else ('off by n' if chk.startswith('off') else chk)}"] += 1
                if chk.startswith("conflict") or (chk.startswith("off by") and sess > 3):
                    problems.append((pid, s["player_name"], s["stint"], s["franchise"], side, ses_label(e), chk, row[f"{side}_source"],
                                     s["_fl"] if side == "start" else s["_ll"]))
            row["first_game"], row["last_game"] = s["_fl"], s["_ll"]
            row["orig_stint"] = s["_orig"]
            out.append({k: v for k, v in row.items() if not k.startswith("_")})
    res = pd.DataFrame(out)
    res.to_csv(ROOT / "data/player_stint_times.csv", index=False)
    pd.DataFrame(problems, columns=["player_id", "player", "stint", "franchise", "side", "event", "check", "source", "gamelog_edge"]).to_csv(
        ROOT / "data/player_stint_times_problems.csv", index=False)
    print(len(res), "stints")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
