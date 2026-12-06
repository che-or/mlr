"""Build data/transaction_log.csv from the community MLR transactions Google Sheet.

Usage:  python scripts/build_transaction_log.py [--cache DIR]

Pulls each tab as CSV (sheet must be link-readable), normalizes into one row per
player movement, and writes:
  data/transaction_log.csv         the log
  data/transaction_log_review.csv  rows/fields that could not be resolved confidently

Schema: transaction_id, season, session_type, session_num, transaction_type,
        player_id, player_name, from_team, to_team, draft_round, draft_pick, notes
Session numbers like "7.3" in the sheet = season 7, session 3. ".0" = between seasons.
Offseason tabs (OffRel/OffFA) use the *post-season* year as `season`.
"""
import argparse, collections, csv, glob, io, json, re, sys, urllib.request
from pathlib import Path

SHEET = "1Y_yTItWh4WEm64yQ5C93zWqwBMrA3O5qq1XjsTykkB0"
GIDS = {"trade": 59835754, "off_rel": 162321854, "off_fa": 389156800, "retire": 1341562369,
        "mid_rel": 698796471, "mid_fa": 2014343826, "ext_gm": 2041276256,
        "draft": 1366622041, "idbe": 2092229161, "s3": 1433091769}
ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["transaction_id", "season", "session_type", "session_num", "transaction_type",
          "player_id", "player_name", "from_team", "to_team", "draft_round", "draft_pick", "notes", "timeline", "timing", "prev_team", "status"]

out, review = [], []
# Fuzzy/disambiguated name matches (status "applied") confirmed against gamelogs; see data/name_overrides.csv
OVERRIDES = {}
_ov = Path(__file__).resolve().parent.parent / "data/name_overrides.csv"
if _ov.exists():
    for _r in csv.DictReader(open(_ov, encoding="utf-8")):
        if _r["status"] == "applied":
            OVERRIDES[_r["sheet_name"]] = _r


def load(key, cache):
    p = Path(cache) / f"{key}.csv" if cache else None
    if p and p.exists():
        text = p.read_text(encoding="utf-8")
    else:
        url = f"https://docs.google.com/spreadsheets/d/{SHEET}/export?format=csv&gid={GIDS[key]}"
        text = urllib.request.urlopen(url).read().decode("utf-8")
        if p:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    return list(csv.reader(io.StringIO(text)))[1:]  # drop header


def cell(r, i):
    return r[i].strip() if i < len(r) else ""


JUNK_TEAMS = {"#REF!", "???", "N/A", "RET", "X", "UNDRAFTED", "HIA", "HIATUS"}
TEAM_ALIAS = {"TBDR": "TBD", "SF": "SFG", "LA": "LAD"}  # Tampa Bay Devil Rays; TBD is the S3-4 era abbreviation (franchise TBR)


def team(s):
    # keep era qualifiers, e.g. "MIN (S1-2)": early franchises reuse codes of later, different teams
    m = re.fullmatch(r"([A-Za-z#?!/]+)\s*\((.*?)\)", s.strip())
    s = f"{m.group(1).upper()} ({m.group(2).upper()})" if m else s.strip().upper()
    s = TEAM_ALIAS.get(s, s)
    if s in JUNK_TEAMS:
        review.append({"source": "team", "reason": "non-team value blanked", "row": s})
        return ""
    return "" if s in ("", "FA") else s


def split_session(s):
    """'7.3' -> (7, 3); '7.0' -> (7, 0); '7' -> (7, None); '' -> (None, None)."""
    s = s.strip()
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None, None
    a, _, b = s.partition(".")
    return int(a), (int(b) if b else None)


def timeline(src, season, stype, snum, ttype):
    """Chronological axis. Season N games run N.01-N.17; the break after season N is N.5.
    off_rel/off_fa season = post-season year (N.5); trade/retire/ext_gm 'X.0' = before season X (X-1+.5)."""
    if season in (None, ""):
        return ""
    n = int(season)
    if stype == "draft":
        return round(n - 1 + 0.6, 3)          # default: draft for season N follows the N-1 break releases/signings (veterans are released, then re-drafted); retime step can move a draftee before them
    if stype == "offseason":
        if src in ("off_rel", "off_fa"):
            return round(n + 0.5 + (0.01 if src == "off_fa" else 0), 3)
        return round(n - 1 + 0.65, 3)         # "X.0" = preseason of season X: after the draft for season X
    if stype == "asb":
        return round(n + 0.08, 3)
    # In-season: trades/ext GM/releases/retirements/claims take effect AFTER the logged session
    # (verified against gamelogs: 489/517 trades match the next game's team only if strictly after);
    # signings take effect for that session.
    after = ttype in ("trade", "external_gm", "release", "retirement", "claim")
    return round(n + (snum or 0) / 100 + (0.005 if after else 0), 3)


def add(src, season, stype, snum, ttype, pid, name, frm="", to="", rnd="", pick="", notes="", ref=""):
    prev = ""
    if ttype == "free_agent" and frm:   # FA signings have no from_team; keep the sheet's "old team" as info only
        prev, frm = frm, ""
    pid = pid.strip()
    if not pid and name in OVERRIDES:
        o = OVERRIDES[name]
        notes = f"{notes}; name matched from sheet '{name}' to '{o['matched_name']}' (id {o['player_id']}, "                 f"score {o['score']}, {o['basis']})".strip("; ")
        pid, name = o["player_id"], o["matched_name"]
    if pid and not pid.isdigit():  # XXX = non-player asset (PTBNL, considerations, pick)
        notes = f"{name}; {notes}".strip("; ")
        pid, name = "", ""
    out.append(dict(zip(FIELDS, ["", season, stype, "" if snum is None else snum, ttype, pid,
                                 name, frm, to, rnd, pick, f"[{src}] {notes}".strip(),
                                 timeline(src, season, stype, snum, ttype), "", prev])))
    if ttype != "pick_trade" and not pid and src != "trade":
        review.append({"source": src, "reason": "missing player_id", "row": f"{season}|{name}|{ref}"})


def stype_for(snum):
    return "offseason" if snum in (0, None) else "regular"


REMOVAL = {"release", "retirement"}


def load_games():
    """pid -> {(season, session): gamelog team abbreviation} from MLR regular-season gamelogs."""
    app = collections.defaultdict(dict)
    for f in glob.glob(str(ROOT / "data/raw_gamelogs/mlr_raw_gamelog_S*.csv")):
        sn = int(re.search(r"_S(\d+)\.csv$", f).group(1))
        for r in csv.DictReader(open(f, encoding="utf-8")):
            for pid, tm in ((r["Hitter ID"], r["Batter Team"]), (r["Pitcher ID"], r["Pitcher Team"])):
                if pid.isdigit() and r["Session"].isdigit():
                    app[pid].setdefault((sn, int(r["Session"])), tm.upper())
    return app


def infer_unretirements(out, hist):
    """Retirements followed by later games = the player came back. Add an `unretirement` row with the
    franchise they returned to (from the gamelog), or fill the team on the sheet's explicit unretire rows."""
    app = load_games()

    def franchise_of(abbr, sn):
        c = [k for k, eras in hist.items() for e in eras if e["abbr"] == abbr and e["start"] <= sn <= e["end"]]
        return c[0] if len(c) == 1 else (c[0] if c else abbr)

    by_pid = collections.defaultdict(list)
    for t in out:
        if t["player_id"] and t["timeline"] != "" and t.get("status") != "void":
            by_pid[t["player_id"]].append(t)
    new, st = [], collections.Counter()
    for pid, evs in by_pid.items():
        games = sorted((sn + n / 100, sn, n, ab) for (sn, n), ab in app.get(pid, {}).items())
        evs.sort(key=lambda e: float(e["timeline"]))
        rets = [e for e in evs if e["transaction_type"] == "retirement"]
        for i, e in enumerate(rets):
            rtl = float(e["timeline"])
            nxt = float(rets[i + 1]["timeline"]) if i + 1 < len(rets) else 1e9
            first = next((g for g in games if rtl < g[0] < nxt), None)
            if not first:
                continue
            gtl, sn, n, ab = first
            team = franchise_of(ab, sn)
            if e["session_type"] == "regular" and e["session_num"] != "" and int(e["season"]) == sn                     and n - int(e["session_num"]) <= 1:
                # played within a session of "retiring": the retirement was logged early, not a comeback
                e["timing"] = "possible slip"
                e["notes"] += f" (player still played S{sn}.{n}; retirement likely logged a session early)"
                st["skipped: retirement timing slip"] += 1
                continue
            slip = ""
            explicit = [x for x in evs if x["transaction_type"] == "unretirement" and rtl < float(x["timeline"]) < nxt
                        and x["notes"].startswith("[retire]")]
            if explicit:
                x = explicit[0]
                if not x["to_team"]:
                    x["to_team"] = team
                    x["notes"] += f" returned to {team} (first game back S{sn}.{n})"
                st["explicit, team filled"] += 1
                st["  same franchise" if team == e["from_team"] else "  different franchise"] += 1
                continue
            inbound = [x for x in evs if x["transaction_type"] in ("free_agent", "trade", "claim", "external_gm")
                       and rtl < float(x["timeline"]) <= gtl]
            # With a signing/trade back in, the sheet lists the pre-retirement team as its "from" team, so the
            # unretirement row goes just AFTER that move; otherwise just before the first game back.
            tl = round(float(inbound[0]["timeline"]) + 0.001, 3) if inbound else round(max(rtl + 0.001, gtl - 0.002), 3)
            new.append(dict(zip(FIELDS, ["", sn, "regular", n, "unretirement", pid, e["player_name"], "", team, "", "",
                                         f"[inferred] no unretirement record in sheet; first game back S{sn}.{n}; "
                                         f"retired from {e['from_team'] or '?'} at {e['timeline']}{slip}", tl, "inferred"])))
            st["inferred"] += 1
            st["  same franchise" if team == e["from_team"] else "  different franchise"] += 1
    # explicit unretire rows whose retirement row is undated/missing: take the team from the first game back
    for t in out:
        if (t["transaction_type"] == "unretirement" and not t["to_team"] and t["notes"].startswith("[retire]")
                and t.get("status") != "void" and t["timeline"] != "" and t["player_id"] in app):
            tl = float(t["timeline"])
            g = next((g for g in sorted((sn + n / 100, sn, ab) for (sn, n), ab in app[t["player_id"]].items())
                      if g[0] >= tl - 0.15 and g[1] >= int(tl)), None)
            if g:
                t["to_team"] = franchise_of(g[2], g[1])
                t["notes"] += f" returned to {t['to_team']} (first game back S{g[1]}.{int(round((g[0] - g[1]) * 100))}; retirement row undated)"
                st["explicit, team from gamelog (retirement undated)"] += 1
    out.extend(new)
    print("unretirements:", dict(st))


def retime_within_sessions(out, hist, max_shift=0.035):
    """The sheet doesn't say exactly when an in-season move happened relative to the logged session
    (before/after it, or a few sessions off). Default timing: trades/ext GM/releases/retirements/claims
    AFTER the logged session, signings for it. For each move, try shifting it by up to +-3.5 sessions in
    half-session steps and keep a shift only if it strictly reduces that player's problems
    (chain breaks + gamelog sessions on a different team). All rows of one trade (every player, pick and
    non-player asset) move together as a unit. Shifted rows get timing='shifted +N sessions'."""
    app = load_games()
    by_pid = collections.defaultdict(list)
    for t in out:
        if t["timeline"] != "" and t.get("status") != "void":
            t["_tl"] = t["_tl0"] = float(t["timeline"])
            if t["player_id"]:
                by_pid[t["player_id"]].append(t)

    def team_at(evs, tl):
        cur = None
        for e in evs:
            if e["_tl"] > tl + 1e-9:
                break
            if e["transaction_type"] in REMOVAL or (e["transaction_type"] == "unretirement" and not e["to_team"]):
                cur = ""
            elif e["to_team"]:
                cur = e["to_team"]
        return cur

    def player_cost(pid):
        evs = sorted(by_pid[pid], key=lambda e: e["_tl"])
        bad, cur = 0, None
        for e in evs:
            frm = e["from_team"] or e.get("prev_team", "")
            if frm and cur and frm != cur:
                bad += 1
            if e["transaction_type"] in REMOVAL or (e["transaction_type"] == "unretirement" and not e["to_team"]):
                cur = ""
            elif e["to_team"]:
                cur = e["to_team"]
        for (sn, n), tm in app.get(pid, {}).items():
            if sn > 12:
                continue
            lt = team_at(evs, sn + n / 100)
            if lt is None:
                continue
            if not lt or not (any(x["abbr"] == tm for x in hist.get(lt, []) if x["start"] <= sn <= x["end"]) or
                              (lt == tm and lt not in hist)):
                bad += 1
        # a player who stopped playing long ago must not end up stuck on a team (a shifted row can land after his release)
        gms = [sn for (sn, n) in app.get(pid, {}) if sn <= 12]
        if gms and max(gms) <= 11 and cur:
            bad += 1
        return bad

    # groups: a trade (by sheet trade id; S3-tab trades by session + team pair) moves as one
    groups = collections.defaultdict(list)
    for t in out:
        if t["timeline"] == "" or t.get("status") == "void":
            continue
        m = re.search(r"\[trade\][^|]*?trade (\S+)", t["notes"])
        if t["transaction_type"] == "trade" and m:
            key = ("trade", m.group(1))
        elif t["transaction_type"] == "trade" and t["notes"].startswith("[s3]"):
            key = ("s3trade", t["season"], t["session_num"], frozenset({t["from_team"], t["to_team"]}))
        elif t["notes"].startswith("[mid_rel]") and t["player_id"] and t["transaction_type"] in ("release", "claim"):
            key = ("waiver", t["player_id"], t["season"], t["session_num"])   # release + claim = one sheet row
        else:
            key = ("row", id(t))
        groups[key].append(t)
    flex = [g for g in groups.values()
            if all(r["session_type"] == "regular" and r["session_num"] not in ("", None) and
                   r["transaction_type"] != "draft" for r in g)]
    steps = [k * 0.005 for k in range(-int(round(max_shift / 0.005)), int(round(max_shift / 0.005)) + 1) if k]
    shifted_groups = 0
    for _ in range(4):
        changed = False
        for g in flex:
            pids = sorted({r["player_id"] for r in g if r["player_id"]})
            if not pids:
                continue
            season = int(g[0]["season"])
            best = (sum(player_cost(p) for p in pids), 0.0)
            if best[0] == 0:
                continue
            base = [r["_tl"] for r in g]
            for d in steps:
                # stay in-season and within max_shift of the position the sheet implies (shifts don't accumulate)
                if not all(season < b + d < season + 0.18 and abs(b + d - r["_tl0"]) <= max_shift + 1e-9
                           for r, b in zip(g, base)):
                    continue
                for r, b in zip(g, base):
                    r["_tl"] = b + d
                c = sum(player_cost(p) for p in pids)
                if c < best[0]:
                    best = (c, d)
                elif c == best[0] and best[1] != 0.0 and abs(d) < abs(best[1]):
                    best = (c, d)
            for r, b in zip(g, base):
                r["_tl"] = b
            if best[1] != 0.0 and best[0] < sum(player_cost(p) for p in pids):
                for r, b in zip(g, base):
                    r["_tl"] = b + best[1]
                changed = True
                shifted_groups += 1
        if not changed:
            break
    # Draft order within the break is ambiguous: veterans are released THEN re-drafted, but a fresh draftee can be
    # drafted THEN released/waived by the same team. Default is after the releases; move a draft row before them
    # (-0.2) only if that strictly reduces that player's problems.
    for t in out:
        if t["transaction_type"] == "draft" and "_tl" in t and t["player_id"]:
            c0 = player_cost(t["player_id"])
            t["_tl"] -= 0.2
            if player_cost(t["player_id"]) < c0:
                t["timing"] = "draft before offseason moves"
            else:
                t["_tl"] += 0.2
    n_rows = 0
    for t in out:
        if "_tl" in t:
            d = round(t["_tl"] - t.pop("_tl0"), 3)
            t["timeline"] = round(t.pop("_tl"), 3)
            if t["transaction_type"] == "draft":
                n_rows += t["timing"] != ""
            elif abs(d) > 1e-9:
                t["timing"] = "switched" if abs(abs(d) - 0.005) < 1e-9 else f"shifted {d * 100:+.1f} sessions"
                n_rows += 1
    print(f"timing shifted on {n_rows} rows ({shifted_groups} group moves)")


def fix_with_tab_support(out, hist):
    """Apply fixes only where the gamelogs AND the sheet's own ALL PLAYERS summary tab agree against the log.
    Per player with problems, greedily try edits (move a row or a whole trade within its season, correct a
    from_team, insert an unrecorded move, void a row) and keep the best one that lowers
    (chain breaks + gamelog-session mismatches + summary-tab mismatches) without raising any of the three.
    Every applied fix is written to data/transaction_log_applied_fixes.csv."""
    import bisect
    app = load_games()
    tab = collections.defaultdict(list)
    tp = ROOT / "data/sheet_all_players.csv"
    if not tp.exists():
        return
    for x in list(csv.reader(open(tp, encoding="utf-8")))[2:]:
        if x and x[0].isdigit() and len(x) > 7 and x[5].isdigit() and x[7].isdigit():
            tab[x[0]].append((x[2].strip().upper(), int(x[5]), int(x[7])))
    by_pid = collections.defaultdict(list)
    for t in out:
        if t["timeline"] != "" and t.get("status") != "void":
            t["_tl"] = float(t["timeline"])
            if t["player_id"]:
                by_pid[t["player_id"]].append(t)

    def abbr_ok(team, sn, ab):
        return any(e["abbr"] == ab and e["start"] <= sn <= e["end"] for e in hist.get(team, [])) or team == ab

    def cost(pid):
        evs = sorted((e for e in by_pid[pid] if e.get("status") != "void"), key=lambda e: e["_tl"])
        chain, cur, times, states = 0, None, [], []
        for e in evs:
            frm = e["from_team"] or e.get("prev_team", "")
            if frm and cur and frm != cur:
                chain += 1
            if e["transaction_type"] in REMOVAL or (e["transaction_type"] == "unretirement" and not e["to_team"]):
                cur = ""
            elif e["to_team"]:
                cur = e["to_team"]
            times.append(e["_tl"]); states.append(cur)
        gl, tabmm, seen, probs = 0, 0, set(), set()
        gm = [(sn + n / 100) for (sn, n) in app.get(pid, {}) if sn <= 12]
        entry = 0
        if gm and evs:
            ft = min(gm)
            entry = 0 if any(e["to_team"] and e["transaction_type"] in ("draft", "free_agent", "claim", "trade", "external_gm",
                                                                      "unretirement", "unrecorded_move") and e["_tl"] <= ft + 1e-9 for e in evs) else 1
        for (sn, n), ab in app.get(pid, {}).items():
            if sn > 12:
                continue
            i = bisect.bisect_right(times, sn + n / 100 + 1e-9) - 1
            lt = states[i] if i >= 0 else None
            if lt is None:
                continue
            if not lt or not abbr_ok(lt, sn, ab):
                gl += 1; probs.add(sn)
            elif (lt, sn) not in seen:
                seen.add((lt, sn))
                if tab.get(pid) and not any(f == lt.upper() and a <= sn <= b for f, a, b in tab[pid]):
                    tabmm += 1; probs.add(sn)
        last_sn = max((sn for (sn, n) in app.get(pid, {}) if sn <= 12), default=99)
        stuck = 1 if (last_sn <= 11 and cur) else 0
        return (chain, gl, tabmm, entry, stuck), probs

    def trade_key(t):
        m = re.search(r"\[trade\][^|]*?trade (\S+)", t["notes"])
        if t["transaction_type"] == "trade" and m:
            return ("trade", m.group(1))
        if t["transaction_type"] == "trade" and t["notes"].startswith("[s3]"):
            return ("s3trade", t["season"], t["session_num"], frozenset({t["from_team"], t["to_team"]}))
        if t["notes"].startswith("[mid_rel]") and t["player_id"] and t["transaction_type"] in ("release", "claim"):
            return ("waiver", t["player_id"], t["season"], t["session_num"])
        return ("row", id(t))
    gmap = collections.defaultdict(list)
    for t in out:
        if t["timeline"] != "" and t.get("status") != "void":
            gmap[trade_key(t)].append(t)

    fixes = []
    PEN = {"retime": 0.0, "fix_from": 0.3, "insert": 0.6, "void": 0.9}
    for pid in sorted(by_pid):
        for _ in range(5):
            base, probs = cost(pid)
            if sum(base) == 0:
                break
            rows = [r for r in by_pid[pid] if r.get("status") != "void" and r.get("timing") != "inferred"
                    and r["transaction_type"] != "draft" and any(abs(int(r["_tl"]) + 1 - ps) <= 1 or abs(int(r["_tl"]) - ps) <= 1 for ps in probs)]
            best = None
            for r in rows:
                g = gmap[trade_key(r)]
                t0 = r["_tl"]
                gp = sorted({x["player_id"] for x in g if x["player_id"]})
                before = {p: cost(p)[0] for p in gp}

                def judge(kind, detail, undo):
                    nonlocal best
                    after = {p: cost(p)[0] for p in gp}
                    ok = all(all(a <= b for a, b in zip(after[p], before[p])) for p in gp)
                    red = sum(sum(before[p]) for p in gp) - sum(sum(after[p]) for p in gp)
                    if ok and red >= 1:
                        score = red - PEN[kind]
                        if score > 0 and (best is None or score > best[0]):
                            best = (score, kind, detail, undo(), r, g)
                    undo()
                # retime (in-season rows and preseason rows), whole group together
                if r["session_type"] == "regular" or abs((r["_tl"] % 1) - 0.65) < 0.01:
                    season = int(r["_tl"]) + (1 if abs((r["_tl"] % 1) - 0.65) < 0.01 else 0)
                    cands = sorted({round(season + k / 100 + o, 3) for k in range(0, 18) for o in (0.0, 0.005)})
                    olds = [x["_tl"] for x in g]
                    for c in cands:
                        if abs(c - r["_tl"]) < 1e-9:
                            continue
                        for x in g:
                            x["_tl"] = c
                        def undo(olds=olds, g=g):
                            for x, o in zip(g, olds):
                                x["_tl"] = o
                            return None
                        judge("retime", f"{t0:.3f} -> {c:.3f}" + (f" (whole trade, {len(gp)} players)" if len(g) > 1 else ""), undo)
                # correct from_team to the team the log has him on
                cur_state = None
                for e in sorted(by_pid[pid], key=lambda e: e["_tl"]):
                    if e is r:
                        break
                    if e["transaction_type"] in REMOVAL:
                        cur_state = ""
                    elif e["to_team"]:
                        cur_state = e["to_team"]
                frm = r["from_team"] or r.get("prev_team", "")
                gb = [(k, v) for k, v in sorted(app.get(pid, {}).items()) if k[0] <= 12 and k[0] + k[1] / 100 <= r["_tl"] + 1e-9]
                gb_ok = (not gb) or abbr_ok(cur_state or "", gb[-1][0][0], gb[-1][1])   # corrected team must match the last game before the row
                if frm and cur_state and frm != cur_state and cur_state != r["to_team"] and gb and gb_ok and len(g) == 1:
                    key = "from_team" if r["from_team"] else "prev_team"
                    old = r[key]
                    r[key] = cur_state
                    def undo(key=key, old=old, r=r):
                        r[key] = old
                    judge("fix_from", f"from_team {old} -> {cur_state}", undo)
                    # insert an unrecorded move into the stated from-team just before this row
                    if tab.get(pid) and any(f == frm.upper() for f, _, _ in tab[pid]):
                        fake = dict(zip(FIELDS, ["", int(r["_tl"]), "regular", "", "unrecorded_move", pid, r["player_name"], "", frm,
                                                 "", "", "[inferred] move into %s missing from the sheet (gamelog and summary tab show him there)" % frm,
                                                 "", "inferred", ""]))
                        fake["_tl"] = round(r["_tl"] - 0.0005, 4)
                        by_pid[pid].append(fake)
                        def undo(fake=fake, pid=pid):
                            by_pid[pid].remove(fake)
                        judge("insert", f"insert unrecorded move into {frm}", undo)
                # void (only inbound rows)
                if r["to_team"] and r["transaction_type"] in ("trade", "free_agent", "claim", "external_gm"):
                    for x in g:
                        x["status"] = "void"
                    def undo(g=g):
                        for x in g:
                            x["status"] = ""
                    judge("void", f"void {r['transaction_type']} to {r['to_team']}" + (f" (whole trade, {len(g)} rows)" if len(g) > 1 else ""), undo)
            if not best:
                break
            score, kind, detail, _, r, g = best
            # re-apply the winning edit
            if kind == "retime":
                new = float(detail.split("->")[1].split()[0])
                for x in g:
                    x["_tl"] = new
                    x["timing"] = f"fixed: moved to {lab_tl(new)} (gamelog + summary tab)"
            elif kind == "fix_from":
                cur_team = detail.split("->")[1].strip()
                key = "from_team" if r["from_team"] else "prev_team"
                r[key] = cur_team
                r["notes"] += f" | from-team corrected ({detail})"
                r["timing"] = r["timing"] or "from corrected"
            elif kind == "insert":
                frm = detail.split("into ")[1]
                fake = dict(zip(FIELDS, ["", int(r["_tl"]), "regular", "", "unrecorded_move", pid, r["player_name"], "", frm,
                                         "", "", f"[inferred] move into {frm} missing from the sheet (gamelog and summary tab show him there)",
                                         "", "inferred", ""]))
                fake["_tl"] = round(r["_tl"] - 0.0005, 4)
                by_pid[pid].append(fake); out.append(fake)
            elif kind == "void":
                for x in g:
                    x["status"] = "void"
                    if x is not r:
                        x["notes"] += f" | VOID: whole trade voided with {r['player_name']}'s row"
                dup = next((x for x in by_pid[pid] if x is not r and x.get("status") != "void" and x["transaction_type"] == r["transaction_type"]
                            and x["from_team"] == r["from_team"] and x["to_team"] == r["to_team"] and x["season"] == r["season"]), None)
                r["notes"] += (f" | VOID: duplicate of the [{dup['notes'].split(']')[0][1:]}] row at {lab_tl(dup['_tl'])}, which matches the gamelog"
                               if dup else " | VOID: gamelog and the summary tab both contradict this move")
            c0 = sum(base)
            fixes.append(dict(player_id=pid, player_name=r["player_name"], fix=kind, row=f"{r['transaction_type']} {r['from_team'] or r.get('prev_team','')}>{r['to_team']} [{r['notes'].split(']')[0][1:]}]",
                              change=detail, problems_before=c0, problems_after=sum(cost(pid)[0])))
    for t in out:
        if "_tl" in t:
            t["timeline"] = round(t.pop("_tl"), 3)
    with open(ROOT / "data/transaction_log_applied_fixes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["player_id", "player_name", "fix", "row", "change", "problems_before", "problems_after"])
        w.writeheader(); w.writerows(fixes)
    print("high-confidence fixes applied:", dict(collections.Counter(x["fix"] for x in fixes)),
          "| players:", len({x["player_id"] for x in fixes}))


def lab_tl(tl):
    n = int(tl)
    s = (tl - n) * 100
    r = round(s)
    return f"S{n} s{r}" if abs(s - r) < 0.01 else f"S{n} after s{int(s)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    cache = ap.parse_args().cache
    idbe = {}
    # IDBE tab has no header row, so read it raw rather than via load()
    for r in csv.reader(io.StringIO(_raw(cache))):
        if len(r) >= 2 and r[0].isdigit():
            idbe.setdefault(r[1].strip().lower(), []).append(r[0])

    # Fallback name -> id from the repo's player list (exact match on current or former name)
    pj = ROOT / "docs/generated/all_players.json"
    if pj.exists():
        for p in json.loads(pj.read_text(encoding="utf-8")):
            for nm in [p["Name"], *p.get("Former Names", [])]:
                ids = idbe.setdefault(nm.lower(), [])
                if str(p["ID"]) not in ids:
                    ids.append(str(p["ID"]))

    # Trades
    for r in load("trade", cache):
        szn, ses, tid, name, pid = cell(r, 0), cell(r, 1), cell(r, 3), cell(r, 4), cell(r, 5)
        if not tid:
            continue
        s, n = split_session(ses)
        if s is None:
            s = int(szn) if szn.isdigit() else None
            review.append({"source": "trade", "reason": "bad session", "row": f"{ses}|{tid}|{name}"})
        add("trade", s, stype_for(n), n, "trade", pid, name, team(cell(r, 6)), team(cell(r, 7)),
            notes=f"trade {tid}", ref=tid)

    # Offseason releases / FA signings (season = post-season year)
    for r in load("off_rel", cache):
        if cell(r, 0).isdigit() and cell(r, 2):
            add("off_rel", int(cell(r, 0)), "offseason", 0, "release", cell(r, 3), cell(r, 2), team(cell(r, 1)))
    for r in load("off_fa", cache):
        if cell(r, 0).isdigit() and cell(r, 4):
            if cell(r, 3).upper() == "FA":   # sheet: New Team = FA -> left the team into the free-agent pool
                add("off_fa", int(cell(r, 0)), "offseason", 0, "release", cell(r, 5), cell(r, 4),
                    team(cell(r, 2)), "", notes="entered free agency unsigned (New Team = FA)")
                continue
            if not cell(r, 3):
                review.append({"source": "off_fa", "reason": "no new team and not marked FA",
                               "row": f"{cell(r,0)}|{cell(r,4)}|{cell(r,5)}|from {cell(r,2)}"})
            add("off_fa", int(cell(r, 0)), "offseason", 0, "free_agent", cell(r, 5), cell(r, 4),
                team(cell(r, 2)), team(cell(r, 3)))

    # Midseason releases (+ claims), FA signings
    for r in load("mid_rel", cache):
        s, n = split_session(cell(r, 0))
        if s is None or not cell(r, 2):
            continue
        add("mid_rel", s, "regular", n, "release", cell(r, 3), cell(r, 2), team(cell(r, 1)))
        if cell(r, 4):
            add("mid_rel", s, "regular", n, "claim", cell(r, 3), cell(r, 2), team(cell(r, 1)), team(cell(r, 4)))
    for r in load("mid_fa", cache):
        s, n = split_session(cell(r, 0))
        if s is None or not cell(r, 3):
            continue
        add("mid_fa", s, "regular", n, "free_agent", cell(r, 4), cell(r, 3), team(cell(r, 1)), team(cell(r, 2)))

    # Retirements (+ unretirements)
    for r in load("retire", cache):
        name, pid = cell(r, 2), cell(r, 3)
        if not name:
            continue
        s, n = split_session(cell(r, 0))
        if s is None:
            review.append({"source": "retire", "reason": "missing season", "row": f"{name}|{pid}"})
        add("retire", s, "regular" if n else "offseason", n, "retirement", pid, name, team(cell(r, 1)))
        us, un = split_session(cell(r, 4))
        if us is not None:
            add("retire", us, "regular" if un else "offseason", un, "unretirement", pid, name, "", "")

    # External GM moves
    for r in load("ext_gm", cache):
        s, n = split_session(cell(r, 0))
        if cell(r, 3) == "" or s is None:
            continue
        extra = ""
        if cell(r, 7) or cell(r, 8) or cell(r, 9):
            extra = f"old GM {cell(r,7)}; paired player id {cell(r,8)}; FA flag {cell(r,9)}; new team {cell(r,10)}"
            review.append({"source": "ext_gm", "reason": "paired-move columns not interpreted",
                           "row": f"{cell(r,0)}|{cell(r,3)}|{extra}"})
        add("ext_gm", s, stype_for(n), n, "external_gm", cell(r, 4), cell(r, 3),
            team(cell(r, 1)), team(cell(r, 2)), notes=extra)

    # Draft
    for r in load("draft", cache):
        if cell(r, 0).isdigit() and cell(r, 6):
            add("draft", int(cell(r, 0)), "draft", None, "draft", cell(r, 7), cell(r, 6), "", team(cell(r, 5)),
                cell(r, 1), cell(r, 3), notes=f"slot {cell(r,4)}")

    # Season 3 tab: names only, resolve IDs via IDBE (exact match, unique only)
    for r in load("s3", cache):
        ses, name = cell(r, 0), cell(r, 1)
        if not name:
            continue
        ids = idbe.get(name.lower(), [])
        pid = ids[0] if len(ids) == 1 else ""
        if len(ids) != 1:
            review.append({"source": "s3", "reason": f"{len(ids)} IDBE matches", "row": f"{ses}|{name}"})
        old, new = team(cell(r, 2)), team(cell(r, 3))
        stype = "asb" if ses == "ASB" else "preseason" if ses == "0" else "regular"
        ttype = ("free_agent" if not old and new else "release" if old and not new else "trade")
        add("s3", 3, stype, int(ses) if ses.isdigit() else None, ttype, pid, name, old, new, notes=cell(r, 4))

    # Draft and S3 tabs use era abbreviations (MIA, LAA, TBD...) and a few stray ones appear elsewhere;
    # Normalize all team columns to franchise keys via docs/data/mlr_team_history.json.
    hist = json.loads((ROOT / "docs/data/mlr_team_history.json").read_text(encoding="utf-8"))

    def franchise(code, season, era=False):
        """era=True: code is definitely an era abbreviation (Draft tab), even if it is also a franchise key."""
        if not code or season is None:
            return code
        if code in hist and not era:
            # bare "MIN"/"SEA" in a season before that key's era means the early-era key ("MIN (S1-2)", "SEA (S2)")
            if not any(e["start"] <= season <= e["end"] for e in hist[code]):
                v = [k for k, eras in hist.items() if k.startswith(code + " (") and any(e["start"] <= season <= e["end"] for e in eras)]
                if v:
                    return v[0]
            return code
        for sn in (season, season - 1):
            c = [k for k, eras in hist.items() for e in eras
                 if e["abbr"] == code and e["start"] <= sn <= e["end"]]
            if len(c) == 1:
                return c[0]
        if code in hist:  # era reading found nothing (e.g. abbreviation reused); keep as franchise key
            return code
        c = {k for k, eras in hist.items() for e in eras if e["abbr"] == code}
        if len(c) == 1:  # abbreviation used by one franchise in some other era (e.g. TBD in S2)
            return next(iter(c))
        review.append({"source": "team", "reason": "era abbr not resolvable to franchise", "row": f"S{season} {code}"})
        return code
    for t in out:
        if t["season"] not in ("", None):
            for k in ("from_team", "to_team", "prev_team"):
                t[k] = franchise(t[k], int(t["season"]), era=t["notes"].startswith("[draft]"))

    # Manual ID corrections (sheet put the wrong player's ID on a row); see data/id_corrections.csv
    corr = ROOT / "data/id_corrections.csv"
    if corr.exists():
        applied = 0
        for c in csv.DictReader(open(corr, encoding="utf-8")):
            for t in out:
                if (t["player_id"] == c["old_id"] and t["notes"].startswith(f"[{c['source']}]")
                        and t["transaction_type"] == c["transaction_type"] and str(t["season"]) == c["season"]
                        and c["team"] in (t["from_team"], t["to_team"])):
                    t["player_id"] = c["new_id"]
                    t["notes"] += f" | id corrected {c['old_id']} -> {c['new_id']}"
                    applied += 1
        print(f"id corrections applied: {applied}")

    # Drop exact duplicates (same player/type/teams/time): the S3 tab overlaps the Trade/Midszn tabs, and
    # the Retirements tab repeats some rows. Keep the non-S3 row and note the other source.
    seen, kept, dropped = {}, [], 0
    for t in sorted(out, key=lambda t: t["notes"].startswith("[s3]")):
        if t["player_id"] and t["timeline"] != "":
            k = (t["player_id"], t["transaction_type"], t["from_team"], t["to_team"], round(float(t["timeline"]), 3))
            if k in seen:
                seen[k]["notes"] += f" | also {t['notes'].split(']')[0]}]"
                dropped += 1
                continue
            seen[k] = t
        kept.append(t)
    out[:] = kept
    print(f"dropped {dropped} exact duplicate rows")

    # Same player retired/released twice at the same time but from different teams: keep the row whose
    # from_team matches where the log already had the player.
    groups = collections.defaultdict(list)
    for t in out:
        if t["player_id"] and t["timeline"] != "" and t["transaction_type"] in REMOVAL:
            groups[(t["player_id"], t["transaction_type"], round(float(t["timeline"]), 3))].append(t)
    drop_ids, conflicts = set(), 0
    for (pid, tt, tl), g in groups.items():
        if len(g) < 2:
            continue
        prior = [x for x in out if x["player_id"] == pid and x["timeline"] != "" and float(x["timeline"]) < tl
                 and x["to_team"] and x["transaction_type"] not in REMOVAL]
        cur = max(prior, key=lambda x: float(x["timeline"]))["to_team"] if prior else None
        keep = next((x for x in g if x["from_team"] == cur), g[0])
        for x in g:
            if x is not keep:
                keep["notes"] += f" | conflicting duplicate dropped (from {x['from_team'] or '?'})"
                drop_ids.add(id(x)); conflicts += 1
    out[:] = [t for t in out if id(t) not in drop_ids]
    print(f"dropped {conflicts} conflicting duplicate retirements/releases")

    # Voided transactions: rows stay in the log (status=void) but don't count toward team history
    import os
    RAW = bool(os.environ.get("MLR_RAW"))     # diagnostic: skip voids, retiming and the fix stage (writes to MLR_OUT)
    vf = ROOT / "data/void_transactions.csv"
    if vf.exists() and not RAW:
        nv = 0
        for c in csv.DictReader(open(vf, encoding="utf-8")):
            for t in out:
                if (t["notes"].startswith(f"[{c['source']}]") and c["match"] in t["notes"]
                        and (not c["player_id"] or t["player_id"] == c["player_id"])
                        and (not c["transaction_type"] or t["transaction_type"] == c["transaction_type"])
                        and (not c["to_team"] or t["to_team"] == c["to_team"])
                        and (not c["timeline"] or (t["timeline"] != "" and abs(float(t["timeline"]) - float(c["timeline"])) < 1e-6))):
                    t["status"] = "void"
                    t["notes"] += f" | VOID: {c['reason']}"
                    nv += 1
        print(f"voided rows: {nv}")

    if not RAW:
        # S3-tab "Waived on X, claimed by Y" trade rows duplicate the Midseason Releases tab's release+claim pair
        claims = collections.defaultdict(list)
        for t in out:
            if t["notes"].startswith("[mid_rel]") and t["transaction_type"] == "claim" and t["player_id"] and t["timeline"] != "":
                claims[t["player_id"]].append(t)
        nd = 0
        for t in out:
            if (t["notes"].startswith("[s3]") and "aived on" in t["notes"] and t["transaction_type"] == "trade" and t["player_id"]
                    and t["timeline"] != "" and t.get("status") != "void"):
                m = [x for x in claims[t["player_id"]] if x["season"] == t["season"] and x["from_team"] == t["from_team"]
                     and abs(float(x["timeline"]) - float(t["timeline"])) <= 0.06]
                if m:
                    t["status"] = "void"; nd += 1
                    t["notes"] += f" | VOID: duplicate of the [mid_rel] waiver claim {m[0]['from_team']}>{m[0]['to_team']} at {m[0]['timeline']}"
        print(f"voided {nd} S3-tab waiver rows duplicating a Midseason tab claim")
        tf = ROOT / "data/timing_overrides.csv"
        if tf.exists():
            for c in csv.DictReader(open(tf, encoding="utf-8")):
                n = 0
                for t in out:
                    if t["notes"].startswith(f"[{c['source']}]") and c["match"] in t["notes"] and t["timeline"] != "":
                        t["timeline"] = float(c["timeline"]); t["timing"] = "manual override"; n += 1
                        t["notes"] += f" | TIMING OVERRIDE: {c['reason']}"
                print(f"timing override '{c['match']}': {n} rows")
        retime_within_sessions(out, hist)
    infer_unretirements(out, hist)
    if not RAW:
        fix_with_tab_support(out, hist)

    # Order & ids
    out.sort(key=lambda t: (float(t["timeline"]) if t["timeline"] != "" else -1))
    for i, t in enumerate(out, 1):
        t["transaction_id"] = i
    with open(os.environ["MLR_OUT"] if RAW else ROOT / "data/transaction_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(out)
    with open(os.devnull if RAW else ROOT / "data/transaction_log_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["source", "reason", "row"]); w.writeheader(); w.writerows(review)
    print(f"{len(out)} transactions, {len(review)} review items")


def _raw(cache):
    url = f"https://docs.google.com/spreadsheets/d/{SHEET}/export?format=csv&gid={GIDS['idbe']}"
    p = Path(cache) / "idbe_raw.csv" if cache else None
    if p and p.exists():
        return p.read_text(encoding="utf-8")
    text = urllib.request.urlopen(url).read().decode("utf-8")
    if p:
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    sys.exit(main())
