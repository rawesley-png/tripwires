"""
The Balance — a US–China sliding scale from −10 (China decisively winning) to +10 (US decisively winning).

Called once per run from tripwires.run():

    board, log_items, alerts = balance.run(engine, boards)

`engine` is the tripwires module (for fred, http_get, soft_signals, TODAY); `boards` maps board key → tiles for
the boards Balance mirrors. Every indicator lives in balance_config.json. Each run re-scores, appends a row to
docs/balance_history.json, writes docs/balance.json, and returns change-log items and alert lines. A failed fetch
keeps the previous value, marks it stale and records the error; nothing here can fail the run.
"""

import csv
import datetime as dt
import io
import json
import math
import os
import re
import urllib.parse
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "balance_config.json")
STATE_FILE = os.path.join(HERE, "docs", "balance.json")
HISTORY_FILE = os.path.join(HERE, "docs", "balance_history.json")
OVERRIDES_FILE = os.path.join(HERE, "balance_overrides.json")   # hand-entered evidence for tiles the web check cannot source
READINGS = ("overall", "sc_peace", "sc_war")
READING_NAMES = {"overall": "Overall", "sc_peace": "Supply chains — peace", "sc_war": "Supply chains — war"}


# ----------------------------------------------------------------------------- scoring
def clip(v, lo=-10.0, hi=10.0):
    return max(lo, min(hi, v))


def interp(x, anchors):
    """Piecewise-linear through [value, score] anchors, clamped at the end anchors."""
    pts = sorted(anchors)
    if x <= pts[0][0]:
        return float(pts[0][1])
    if x >= pts[-1][0]:
        return float(pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(pts[-1][1])


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def score_from_value(ind, value):
    """Score a numeric value with the indicator's own mapping; None if it has no numeric mapping."""
    if not is_num(value):
        return None
    if ind.get("formula") == "log10x8":
        return clip(8 * math.log10(value)) if value > 0 else None
    if ind.get("anchors"):
        return clip(interp(value, ind["anchors"]))
    return None


def score_range(ind):
    if ind.get("formula") == "log10x8":
        return [-10.0, 10.0]
    if ind.get("anchors"):
        s = [a[1] for a in ind["anchors"]]
        return [min(s), max(s)]
    return ind.get("score_range", [-10.0, 10.0])


def days_between(a, b):
    try:
        return (dt.date.fromisoformat(b[:10]) - dt.date.fromisoformat(a[:10])).days
    except Exception:
        return 10 ** 6


def unverified(rec):
    return (rec or {}).get("basis") == "estimate"


def weight_factor(cfg, ind, rec, today):
    """Effective weight multiplier: age decay for judgments, times half for an unverified estimate."""
    return decay_factor(cfg, ind, rec, today) * (cfg["unverified"]["estimate_weight"] if unverified(rec) else 1.0)


def decay_factor(cfg, ind, rec, today):
    """Judgment ages: full weight to 45 days, half to 120, a quarter after. Hard data and mirrors never decay."""
    if ind.get("kind") != "judgment" or unverified(rec):
        return 1.0
    d = cfg["decay"]
    age = days_between(rec.get("asof") or "1900-01-01", today)
    return d["full"] if age <= d["full_days"] else d["half"] if age <= d["half_days"] else d["quarter"]


# ----------------------------------------------------------------------------- fetchers (hard data)
FETCHERS = {}


def fetcher(name):
    def wrap(fn):
        FETCHERS[name] = fn
        return fn
    return wrap


@fetcher("epoch_bench")
def f_epoch_bench(E, ind):
    """Mean over a fixed benchmark set of (best US score − best Chinese score), in percentage points."""
    raw = E.http_get("https://epoch.ai/data/benchmark_data.zip", timeout=90)
    z = zipfile.ZipFile(io.BytesIO(raw))
    gaps, parts = [], []
    for name in ind["params"]["benchmarks"]:
        try:
            rows = list(csv.DictReader(io.StringIO(z.read(f"{name}.csv").decode("utf-8", "ignore"))))
        except KeyError:
            continue
        best = {}
        for r in rows:
            try:
                s = float(r.get("Best score (across scorers)") or r.get("mean_score") or "")
            except ValueError:
                continue
            for c in (r.get("Country") or "").split(","):
                c = c.strip()
                if c and s > best.get(c, (-1.0, ""))[0]:
                    best[c] = (s, r.get("Model version", ""))
        us, cn = best.get("United States of America"), best.get("China")
        if us and cn:
            g = (us[0] - cn[0]) * 100
            gaps.append(g)
            parts.append(f"{name} {g:+.0f}")
    if len(gaps) < 3:
        raise RuntimeError(f"only {len(gaps)} benchmarks had both a US and a Chinese entry")
    v = sum(gaps) / len(gaps)
    return {"value": round(v, 1), "unit": "pts", "asof": E.TODAY, "source_url": "https://epoch.ai/data/ai-benchmarking-hub",
            "display": f"{v:+.1f} pts", "note": f"Epoch composite (mean of {len(gaps)}): " + "; ".join(parts)}


@fetcher("epoch_compute")
def f_epoch_compute(E, ind):
    rows = list(csv.DictReader(io.StringIO(E.http_get("https://epoch.ai/data/ai_supercomputers.csv", timeout=90).decode("utf-8", "ignore"))))
    agg = {}
    for r in rows:
        if (r.get("Status") or "").strip() != "Existing":
            continue
        try:
            h = float(r.get("H100 equivalents") or 0)
        except ValueError:
            continue
        for c in [x.strip() for x in (r.get("Country") or "").split(",") if x.strip()] or ["(unknown)"]:
            agg[c] = agg.get(c, 0.0) + h
    us, cn, tot = agg.get("United States of America", 0.0), agg.get("China", 0.0), sum(agg.values())
    if not (us and cn):
        raise RuntimeError("no US or China capacity in the dataset")
    ratio = us / cn
    return {"value": round(ratio, 2), "unit": "×", "asof": E.TODAY, "source_url": "https://epoch.ai/data/ai-supercomputers",
            "display": f"{ratio:.1f}× (US {us / tot:.0%} vs China {cn / tot:.0%} of tracked H100-equivalents)",
            "note": f"{len(rows)} existing systems"}


@fetcher("polymarket")
def f_polymarket(E, ind):
    today = dt.date.fromisoformat(E.TODAY)
    target = today + dt.timedelta(days=365)
    seen = {}
    for q in ("taiwan invade", "taiwan blockade", "china taiwan"):
        d = json.loads(E.http_get(f"https://gamma-api.polymarket.com/public-search?q={urllib.parse.quote(q)}&limit_per_type=10",
                                  headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}))
        for e in d.get("events", []):
            for m in e.get("markets", []):
                qq = (m.get("question") or "").lower()
                end = (m.get("endDate") or "")[:10]
                if m.get("closed") or not end or end < E.TODAY or "taiwan" not in qq or not ("invade" in qq or "blockade" in qq):
                    continue
                try:
                    yes = float(json.loads(m.get("outcomePrices", "[0]"))[0])
                except Exception:
                    continue
                seen[m.get("slug") or qq] = (yes, end, m.get("question"))
    if not seen:
        raise RuntimeError("no open Taiwan invasion or blockade market")
    gap = lambda end: abs((dt.date.fromisoformat(end) - target).days)
    nearest = min(gap(v[1]) for v in seen.values())
    pick = max(((s, v) for s, v in seen.items() if gap(v[1]) == nearest), key=lambda x: x[1][0])
    slug, (yes, end, q) = pick
    return {"value": round(yes * 100, 1), "unit": "%", "asof": E.TODAY, "source_url": f"https://polymarket.com/event/{slug}",
            "display": f"{yes:.1%} — {q}", "note": f"market {slug}, resolves {end}"}


EIA_HIST_URL = "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WTTNTUS2&f=W"   # keyless history page, same series


def eia_history_weekly(E, series="WTTNTUS2"):
    """Parse EIA's keyless history page for a weekly series into [(YYYY-MM-DD, value), ...], oldest first.
    Rows are year-month labels ('2026-Nov') followed by (MM/DD, value) cell pairs."""
    html_text = E.http_get(EIA_HIST_URL.replace("WTTNTUS2", series), timeout=60).decode("utf-8", "ignore")
    out = []
    for m in re.finditer(r"<td class='B6'>\s*&nbsp;&nbsp;(\d{4})-([A-Za-z]{3})</td>(.*?)</tr>", html_text, re.S):
        year, body = m.group(1), m.group(3)
        for d, v in re.findall(r"<td class='B5'>(\d{2}/\d{2})&nbsp;</td>\s*<td class='B3'>([-\d,.]+)", body):
            try:
                out.append((f"{year}-{d[:2]}-{d[3:]}", float(v.replace(",", ""))))
            except ValueError:
                pass
    if not out:
        raise RuntimeError("EIA history page: no weekly rows parsed")
    return out


@fetcher("eia_net_exports")
def f_eia(E, ind):
    key = os.environ.get("EIA_API_KEY")
    if key:
        try:
            url = ("https://api.eia.gov/v2/petroleum/sum/sndw/data/?api_key=" + urllib.parse.quote(key) +
                   "&frequency=weekly&data[0]=value&facets[series][]=WTTNTUS2&sort[0][column]=period&sort[0][direction]=desc&length=4")
            rows = json.loads(E.http_get(url))["response"]["data"]
            vals = [float(r["value"]) for r in rows if r.get("value") not in (None, "")]
            if vals:
                v = -sum(vals) / len(vals) / 1000.0   # thousand b/d net imports → mb/d net exports
                return {"value": round(v, 2), "unit": "mb/d", "asof": rows[0]["period"], "source_url": ind["source_url"],
                        "display": f"{v:+.2f} mb/d (4-week average, week of {rows[0]['period']})"}
        except Exception:
            pass   # fall through to the keyless page
    hist = eia_history_weekly(E)
    last4 = hist[-4:]
    v = -sum(x[1] for x in last4) / len(last4) / 1000.0
    return {"value": round(v, 2), "unit": "mb/d", "asof": last4[-1][0], "source_url": EIA_HIST_URL,
            "display": f"{v:+.2f} mb/d (4-week average, week ending {last4[-1][0]}; EIA weekly history page)"}


@fetcher("fred_brent")
def f_brent(E, ind):
    v = E.fred("DCOILBRENTEU")
    return {"value": round(v[0][1], 2), "unit": "$", "asof": v[0][0], "source_url": ind["source_url"], "display": f"${v[0][1]:.0f} ({v[0][0]})"}


@fetcher("worldbank_mfg")
def f_worldbank(E, ind):
    d = json.loads(E.http_get("https://api.worldbank.org/v2/country/CHN;WLD/indicator/NV.IND.MANF.CD?format=json&per_page=60&date=2015:2030"))[1]
    by = {}
    for r in d:
        if r.get("value") is not None:
            by.setdefault(r["date"], {})[r["countryiso3code"]] = r["value"]
    years = sorted(y for y, v in by.items() if "CHN" in v and "WLD" in v)
    if not years:
        raise RuntimeError("no year with both China and world values")
    y = years[-1]
    share = by[y]["CHN"] / by[y]["WLD"] * 100
    return {"value": round(share, 1), "unit": "%", "asof": f"{y}-12-31", "source_url": ind["source_url"], "display": f"{share:.1f}% ({y})"}


@fetcher("m6_capacity")
def f_m6(E, ind):
    spend = E.fred("TLMFGCONS", limit=30)   # $ millions SAAR, newest first
    emp = E.fred("MANEMP", limit=30)        # thousands
    s_now, s_ago = spend[0][1] / 1000, spend[12][1] / 1000
    e_chg = (emp[0][1] / emp[12][1] - 1) * 100
    e_dir = "rising" if e_chg > 0.5 else "falling" if e_chg < -0.5 else "flat"
    s_falling = s_now < s_ago
    build = 2 if (s_now >= 200 and e_dir == "rising") else -2 if (s_falling and e_dir == "falling") else 0
    p = ind["params"]
    robot = interp(p["robot_density_ratio"], p["robot_anchors"])
    score = clip(build + robot, -4, 4)
    return {"value": f"${s_now:,.0f}B {'falling' if s_falling else 'rising'} y/y; employment {e_dir} ({e_chg:+.1f}%); robot density {p['robot_density_ratio']}×",
            "score": round(score, 2), "asof": spend[0][0], "source_url": ind["source_url"],
            "note": f"build {build:+d}, robot density {robot:+.1f} (IFR {p['robot_density_asof']}, from config)"}


@fetcher("imf_cofer")
def f_cofer(E, ind):
    x = E.http_get("https://api.imf.org/external/sdmx/2.1/data/IMF.STA,COFER/.?startPeriod=" + str(int(E.TODAY[:4]) - 2), timeout=90).decode("utf-8", "ignore")
    m = re.search(r'<Series [^>]*COUNTRY="G001"[^>]*FXR_CURRENCY="CI_USD"[^>]*TYPE_OF_TRANSFORMATION="SHRO_PT"[^>]*FREQUENCY="Q"[^>]*>(.*?)</Series>', x, re.S)
    if not m:
        raise RuntimeError("USD share series not found in COFER response")
    obs = re.findall(r'TIME_PERIOD="([^"]+)"[^>]*OBS_VALUE="([^"]+)"', m.group(1))
    if not obs:
        raise RuntimeError("no observations")
    period, v = sorted(obs)[-1]
    v = float(v)
    return {"value": round(v, 1), "unit": "%", "asof": period, "source_url": ind["source_url"], "display": f"{v:.1f}% ({period})"}


@fetcher("tic_china")
def f_tic(E, ind):
    lines = E.http_get("https://ticdata.treasury.gov/Publish/slt_table5.txt").decode("utf-8", "ignore").splitlines()
    head = next(l for l in lines if l.startswith("Country\t"))
    row = next(l for l in lines if l.startswith("China, Mainland\t"))
    period, v = head.split("\t")[1].strip(), float(row.split("\t")[1])
    return {"value": round(v, 1), "unit": "$B", "asof": period, "source_url": ind["source_url"], "display": f"${v:,.0f}B ({period})"}


@fetcher("fred_interest_defense")
def f_interest_defense(E, ind):
    i, d = E.fred("A091RC1Q027SBEA", limit=4), E.fred("FDEFX", limit=4)
    r = i[0][1] / d[0][1]
    return {"value": round(r, 2), "unit": "×", "asof": min(i[0][0], d[0][0]), "source_url": ind["source_url"],
            "display": f"{r:.2f} (interest ${i[0][1]:,.0f}B vs defense ${d[0][1]:,.0f}B, SAAR)"}


@fetcher("fedreg_bis")
def f_fedreg(E, ind):
    since = (dt.date.fromisoformat(E.TODAY) - dt.timedelta(days=180)).isoformat()
    url = ("https://www.federalregister.gov/api/v1/documents.json?conditions%5Bagencies%5D%5B%5D=industry-and-security-bureau"
           "&conditions%5Bterm%5D=China&conditions%5Bpublication_date%5D%5Bgte%5D=" + since + "&per_page=1")
    n = int(json.loads(E.http_get(url))["count"])
    return {"value": n, "unit": "docs", "asof": E.TODAY, "source_url": ind["source_url"], "display": f"{n} documents since {since}"}


@fetcher("h1_pressure")
def f_h1(E, ind):
    debt, y10 = E.fred("GFDEGDQ188S", limit=4)[0], E.fred("DGS10")[0]
    p = ind["params"]
    s = min(interp(debt[1], p["debt_anchors"]), interp(y10[1], p["yield_anchors"]))
    return {"value": f"debt {debt[1]:.0f}% of GDP ({debt[0]}); 10-year {y10[1]:.2f}% ({y10[0]})", "score": round(clip(s, -2, 1), 2),
            "asof": y10[0], "source_url": ind["source_url"]}


def comtrade_share(E, m49s, year):
    """(trade with US − trade with China) ÷ total trade, in points, summed over the reporters."""
    key = os.environ.get("COMTRADE_API_KEY")
    if not key:
        raise RuntimeError("COMTRADE_API_KEY not set")
    url = ("https://comtradeapi.un.org/data/v1/get/C/A/HS?reporterCode=" + ",".join(map(str, m49s)) +
           f"&period={year}&partnerCode=0,842,156&cmdCode=TOTAL&flowCode=M,X")
    rows = json.loads(E.http_get(url, headers={"Ocp-Apim-Subscription-Key": key, "User-Agent": "Mozilla/5.0"})).get("data", [])
    tot = {0: 0.0, 842: 0.0, 156: 0.0}
    for r in rows:
        if r.get("partnerCode") in tot and r.get("primaryValue"):
            tot[r["partnerCode"]] += float(r["primaryValue"])
    if not tot[0]:
        raise RuntimeError(f"no Comtrade totals for {year}")
    return (tot[842] - tot[156]) / tot[0] * 100


M49_TO_ISO3 = {356: "IND", 699: "IND", 682: "SAU", 784: "ARE", 360: "IDN", 704: "VNM", 458: "MYS", 76: "BRA", 32: "ARG", 152: "CHL", 604: "PER",
               792: "TUR", 586: "PAK", 398: "KAZ", 860: "UZB", 566: "NGA", 180: "ZAR", 710: "ZAF"}


_WITS_CACHE = {}


def wits_share(E, m49s, years):
    """Keyless fallback for comtrade_share: World Bank WITS trade statistics (SDMX-JSON), same formula.
    One call per country for all `years`; uses the latest year every country has. Returns (share_pts, year).
    WITS lags Comtrade by a year or two, so callers pass a range."""
    per_year = {}   # year -> {"USA":, "CHN":, "WLD":}
    countries = [M49_TO_ISO3.get(int(c)) for c in m49s if M49_TO_ISO3.get(int(c))]
    if not countries:
        raise RuntimeError("WITS: no ISO3 mapping for " + ",".join(map(str, m49s)))
    yrs = ";".join(str(y) for y in years)
    for iso in countries:
        ck = (iso, yrs)
        if ck not in _WITS_CACHE:
            def pull(year_expr):
                url = (f"https://wits.worldbank.org/API/V1/SDMX/V21/datasource/tradestats-trade/reporter/{iso}/year/{year_expr}"
                       "/partner/USA;CHN;WLD/product/Total/indicator/XPRT-TRD-VL;MPRT-TRD-VL?format=JSON")
                d = json.loads(E.http_get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60))
                out = {}
                dims = d.get("structure", {}).get("dimensions", {})
                sdims, odims = dims.get("series", []), dims.get("observation", [])
                if sdims and odims:
                    idx = {dim["id"]: [v["id"] for v in dim["values"]] for dim in sdims}
                    order = [dim["id"] for dim in sdims]
                    periods = [v["id"] for v in odims[0]["values"]]
                    for key, ser in d["dataSets"][0]["series"].items():
                        parts = dict(zip(order, (int(x) for x in key.split(":"))))
                        partner = idx["PARTNER"][parts["PARTNER"]]
                        for oi, obs in ser.get("observations", {}).items():
                            y = int(periods[int(oi)])
                            if partner in ("USA", "CHN", "WLD") and obs and obs[0] is not None:
                                out.setdefault(y, {"USA": 0.0, "CHN": 0.0, "WLD": 0.0})[partner] += float(obs[0])
                return out
            got, err = {}, None
            try:
                got = pull(yrs)                      # all years in one call
            except Exception as e:
                err = e
                for y in sorted(years, reverse=True):   # WITS 404s a multi-year query if any year is missing; try singly
                    try:
                        got.update(pull(str(y)))
                        break
                    except Exception as e2:
                        err = e2
            if not got:
                raise RuntimeError(f"WITS fetch failed for {iso}: {str(err)[:80]}")
            _WITS_CACHE[ck] = got
        for y, t in _WITS_CACHE[ck].items():
            per_year.setdefault(y, {"n": 0, "USA": 0.0, "CHN": 0.0, "WLD": 0.0})
            per_year[y]["n"] += 1
            for k in ("USA", "CHN", "WLD"):
                per_year[y][k] += t[k]
    full = [y for y, t in per_year.items() if t["n"] == len(countries) and t["WLD"]]
    if not full:
        raise RuntimeError(f"WITS: no year in {yrs} with data for all of {','.join(countries)}")
    y = max(full)
    t = per_year[y]
    return (t["USA"] - t["CHN"]) / t["WLD"] * 100, y


# ----------------------------------------------------------------------------- mirrors
def mirror_t1(boards):
    tw = {t["id"]: t["status"] for t in boards.get("taiwan", [])}
    n = sum(1 for k in ("k4", "k5", "k6", "k7", "k8", "k9") if tw.get(k, "GREEN") != "GREEN")
    off = [k for k in ("k4", "k5", "k6", "k7", "k8", "k9") if tw.get(k, "GREEN") != "GREEN"]
    return n, f"{n} of 6 opening tiles off green" + (f" ({', '.join(off)})" if off else "")


def fiscal_step(boards):
    """Mirror of the Fiscal gate: the step the Fed is on (0–4), +0.5 when two or more pressure tiles are red."""
    st = {t["id"]: t["status"] for t in boards.get("fiscal", [])}
    taken = 0
    for i, k in enumerate(("s1", "s2", "s3", "s4"), start=1):
        if st.get(k) == "RED":
            taken = i
    step = taken if taken >= 1 else (1 if st.get("s1", "GREEN") != "GREEN" else 0)
    reds = sum(1 for k in ("p1", "p2", "p3") if st.get(k) == "RED")
    extra = 0.5 if reds >= 2 else 0.0
    words = ["none of the four steps", "step one", "step two", "step three", "step four"]
    return step + extra, f"Fed on {words[step]}" + (f"; {reds} pressure tiles red (+0.5)" if extra else "")


# ----------------------------------------------------------------------------- state
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def seed_state(cfg):
    sd = cfg["seed_date"]
    inds = {}
    for ind in cfg["indicators"]:
        s = ind.get("seed", {})
        v = s.get("value")
        sc = s.get("score")
        if sc is None:
            sc = score_from_value(ind, v)
        sc = round(sc, 2) if is_num(sc) else sc
        basis = s.get("basis", "estimate")
        inds[ind["id"]] = {"value": v, "display": s.get("display") or (str(v) if v is not None else ""), "score": sc,
                           "asof": sd, "checked": None, "stale": False, "seed": True, "basis": basis,
                           "note": f"seed ({basis}" + (f": {s['seed_source']}" if s.get("seed_source") else "") + ")",
                           "source_url": "", "source_text": s.get("seed_source", ""), "evidence": ""}
    actors = {a["id"]: {"security_base": a["seed"]["security"], "trade_base": a["seed"]["trade"], "security_adj": 0, "trade_adj": 0,
                        "trade_share": None, "arms_split": None, "unga_gap": None, "trade_sourced": False, "security_sourced": False,
                        "evidence": "Seed position (estimate).", "source_url": "", "asof": sd, "checked": None,
                        "comtrade_checked": None, "seed": True, "basis": "estimate"} for a in cfg["actors"]}
    blows = {b["id"]: {"status": "GREEN", "reading": "Seed: assumed not tripped; not yet checked.", "evidence": "", "source_url": "", "asof": sd,
                       "checked": None, "direction": None, "seed": True, "basis": "mirror" if b.get("kind") == "mirror" else "estimate"} for b in cfg["blows"]}
    return {"indicators": inds, "actors": actors, "blows": blows}


def due(rec, cadence, today):
    """Due when the cadence has elapsed since the last check. An unverified estimate is always due."""
    return unverified(rec) or days_between(rec.get("checked") or "1900-01-01", today) >= cadence


# ----------------------------------------------------------------------------- compute
def actor_basis(rec):
    return "sourced" if rec.get("trade_sourced") and rec.get("security_sourced") else "estimate"


def actor_tracks(cfg, a, rec):
    sec = clip(rec["security_base"] + (rec.get("security_adj") or 0), -5, 5)
    trd = clip(rec["trade_base"] + (rec.get("trade_adj") or 0), -5, 5)
    return sec, trd, clip((sec + trd) / 2 * 2)


def compute(cfg, st, today, discount=()):
    """Readings, board scores and per-indicator contributions, every tile at full weight except the ids in `discount`
    (indicators, or "actor:<id>"), which take their discounted weight. The headline uses no discount."""
    by = {i["id"]: i for i in cfg["indicators"]}
    eff = {k: (weight_factor(cfg, by[k], r, today) if k in discount else 1.0) for k, r in st["indicators"].items() if k in by}
    est = cfg["unverified"]["estimate_weight"]
    # Board H: supply-weighted actors plus g1 (×2) and g3 (×1), judgment tiles decayed like any other
    num = den = 0.0
    for a in cfg["actors"]:
        w = a["supply_weight"] * (est if "actor:" + a["id"] in discount and actor_basis(st["actors"][a["id"]]) == "estimate" else 1.0)
        num += w * actor_tracks(cfg, a, st["actors"][a["id"]])[2]
        den += w
    for k in ("g1", "g3"):
        r = st["indicators"].get(k)
        if r and is_num(r.get("score")):
            w = by[k]["w_board"] * eff[k]
            num += w * r["score"]
            den += w
    h_score = num / den if den else 0.0
    hb = next(b for b in cfg["boards"] if b["id"] == "H")
    items = [{"id": "H", "board": "H", "score": h_score, "w_all": hb["w_all"], "w_sc": hb["w_sc"], "u": hb["u"], "eff": 1.0}]
    for ind in cfg["indicators"]:
        r = st["indicators"].get(ind["id"])
        if ind["board"] == "H" or not r or not is_num(r.get("score")):
            continue
        items.append({"id": ind["id"], "board": ind["board"], "score": r["score"], "w_all": ind["w_all"], "w_sc": ind["w_sc"],
                      "u": ind["u"], "eff": eff[ind["id"]]})

    def mean(weight):
        ws = [(weight(i), i) for i in items]
        tot = sum(w for w, _ in ws)
        if not tot:
            return 0.0, {}
        return sum(w * i["score"] for w, i in ws) / tot, {i["id"]: w * i["score"] / tot for w, i in ws if w}

    out, contrib = {}, {}
    out["overall"], contrib["overall"] = mean(lambda i: i["w_all"] * i["eff"])
    out["sc_peace"], contrib["sc_peace"] = mean(lambda i: i["w_sc"] * i["u"] * i["eff"])
    out["sc_war"], contrib["sc_war"] = mean(lambda i: i["w_sc"] * i["eff"])
    boards = {}
    for b in cfg["boards"]:
        if b["id"] == "H":
            boards["H"] = h_score
            continue
        key = "w_sc" if b["id"] == "S" else "w_all"
        rows = [i for i in items if i["board"] == b["id"] and i[key] * i["eff"]]
        tot = sum(i[key] * i["eff"] for i in rows)
        boards[b["id"]] = sum(i[key] * i["eff"] * i["score"] for i in rows) / tot if tot else None
    return out, boards, contrib


def discounted(cfg, st, today):
    by = {i["id"]: i for i in cfg["indicators"]}
    ids = [k for k, r in st["indicators"].items() if k in by and weight_factor(cfg, by[k], r, today) < 1.0]
    return ids + ["actor:" + a["id"] for a in cfg["actors"] if actor_basis(st["actors"][a["id"]]) == "estimate"]


def uncertainty_bands(cfg, st, today, cur):
    """No-netting envelope around the full-weight headline. For each unverified or stale tile, the move in the reading
    from setting that tile alone to its discounted weight (half, quarter, ...); upward moves are summed into the top of
    the band and downward moves into the bottom. Opposite moves are not netted, so the band only narrows as tiles are verified."""
    up = {k: 0.0 for k in READINGS}
    down = {k: 0.0 for k in READINGS}
    for i in discounted(cfg, st, today):
        r, _, _ = compute(cfg, st, today, discount=(i,))
        for k in READINGS:
            d = r[k] - cur[k]
            up[k] += max(d, 0.0)
            down[k] += max(-d, 0.0)
    return {k: [round(cur[k] - down[k], 2), round(cur[k] + up[k], 2)] for k in READINGS}


# ----------------------------------------------------------------------------- judgment (Claude web check)
JUDGE_HEAD = """You are updating indicators on a US–China balance scale (−10 China decisively winning … +10 US decisively winning).
Today is {today}. Use web search. For each item below, search for the latest primary data (official statistics, company
filings, named trackers) and reputable reporting. Keep the previous value and score unless you found evidence dated after
its as-of date that changes it. Do not round toward a narrative; use the anchors literally.

Respond with ONLY a JSON object, no prose and no markdown fences, whose top-level keys are exactly the item ids below.
"""

JUDGE_IND = """Item "{id}". Indicator: {name}. Question: {question} Previous value: {value} as of {asof}, score {score}.
Mapping anchors: {anchors}. Return {{"value": <number or short phrase>, "unit": "{unit}", "asof": "YYYY-MM-DD",
"score": <{lo}..{hi} using the anchors>, "evidence": "<one sentence with the figure and its source>", "source_url": "<url>",
"changed": true|false}}."""

JUDGE_ALIGN = """Item "{id}". Swing actor: {name}. Concrete alignment moves in the last 12 months — basing or defense pacts, arms
purchases, BRI/BRICS membership, US agreements, settlement currency, chip-export compliance — scored as security_adj and
trade_adj in −3..3 (positive = toward the US). Name each move (a pact, a purchase, a membership, a settlement
arrangement), not a mood. Previous: security_adj {sa}, trade_adj {ta} as of {asof}.{trade_q} Return {{"security_adj": <−3..3>,
"trade_adj": <−3..3>{trade_f}, "evidence": "<names the move and its date>", "source_url": "<url>", "asof": "YYYY-MM-DD",
"changed": true|false}}."""

JUDGE_TRADE_Q = """ Also report the latest annual trade (exports + imports) with the US minus trade with China, as points of total
trade, from UN Comtrade or WITS, with the year in the evidence (trade_split_pts, −100..100)."""

JUDGE_ARMS = """Item "{id}". Swing actor: {name}. From the SIPRI Arms Transfers Database (its annual arms-transfers fact sheet or trade
register), the last five years of arms imports: percent from the US and its allies (NATO members, Japan, South Korea, Israel,
Australia) minus percent from China and Russia (arms_split_pts, −100..100). Cite SIPRI, the supplier shares, the period and the
publication date in the evidence. If you cannot find a SIPRI figure, return arms_split_pts null. Return {{"arms_split_pts": <number|null>,
"evidence": "<SIPRI figure, period, date>", "source_url": "<url>", "asof": "YYYY-MM-DD"}}."""

JUDGE_BLOW = """Item "{id}". Decisive-blow tripwire: {name}. RED when: {red_when}. AMBER when it is visibly being approached
(talks, a draft, a pilot); GREEN otherwise. Previous status {status} as of {asof}.{two_way} Return {{"status": "GREEN"|"AMBER"|"RED",
"evidence": "<one sentence with a date>", "source_url": "<url>", "asof": "YYYY-MM-DD"{dirfield}}}."""


def run_judgments(E, cfg, st, today, log, force=False):
    """Ask Claude about every judgment item that is due, oldest first, in batches. Returns the number of calls made.
    `force` (the first run) checks everything regardless of cadence and without the per-run call cap."""
    by = {i["id"]: i for i in cfg["indicators"]}
    ai = cfg["actor_inputs"]
    has_comtrade = bool(os.environ.get("COMTRADE_API_KEY"))
    queue = []
    for ind in cfg["indicators"]:
        r = st["indicators"][ind["id"]]
        if ind["kind"] == "judgment" and r.get("basis") != "manual" and (force or due(r, ind["cadence_days"], today)):
            queue.append((r.get("checked") or "", "ind", ind["id"]))
    for a in cfg["actors"]:
        r = st["actors"][a["id"]]
        if force or days_between(r.get("checked") or "1900-01-01", today) >= ai["alignment_cadence_days"] or (not has_comtrade and not r.get("trade_sourced")):
            queue.append((r.get("checked") or "", "align", a["id"]))
        if force or days_between(r.get("arms_checked") or "1900-01-01", today) >= ai["arms_cadence_days"] or not r.get("arms_sourced"):
            queue.append((r.get("arms_checked") or "", "arms", a["id"]))
    for b in cfg["blows"]:
        r = st["blows"][b["id"]]
        if b.get("kind") != "mirror" and r.get("basis") != "manual" and (force or due(r, 30, today)):
            queue.append((r.get("checked") or "", "blow", b["id"]))
    if not queue:
        return 0
    if not os.environ.get("ANTHROPIC_API_KEY") and getattr(E, "SOFT_BACKEND", "api") != "claude-cli":
        st["judgment_error"] = {"date": today, "reason": "no Claude key (ANTHROPIC_API_KEY not set)", "failed": 0, "calls": 0, "due": len(queue)}
        log.append(("note", "Judgment checks not run", f"{len(queue)} item(s) due; ANTHROPIC_API_KEY not set. Unverified and stale tiles keep widening the band.", ""))
        return 0
    queue.sort()
    n, calls = cfg["judgment_items_per_call"], 0
    failures = []
    st["judgment_error"] = None
    cap = len(queue) if force else n * cfg["judgment_calls_per_run"]
    actors = {a["id"]: a for a in cfg["actors"]}
    blows = {b["id"]: b for b in cfg["blows"]}
    for start in range(0, min(len(queue), cap), n):
        batch = queue[start:start + n]
        blocks, keys = [], []
        for _, kind, id in batch:
            if kind == "ind":
                ind, r = by[id], st["indicators"][id]
                lo, hi = score_range(ind)
                blocks.append(JUDGE_IND.format(id=id, name=ind["name"], question=ind["question"], value=r.get("display") or r.get("value"),
                                               asof=r.get("asof"), score=r.get("score"), anchors=ind["anchors_text"], unit=ind.get("unit", ""), lo=lo, hi=hi))
                keys.append(id)
            elif kind == "align":
                a, r = actors[id], st["actors"][id]
                blocks.append(JUDGE_ALIGN.format(id="x_" + id, name=a["name"], sa=r.get("security_adj", 0), ta=r.get("trade_adj", 0), asof=r.get("asof"),
                                                 trade_q="" if has_comtrade else JUDGE_TRADE_Q, trade_f="" if has_comtrade else ', "trade_split_pts": <number|null>'))
                keys.append("x_" + id)
            elif kind == "arms":
                a = actors[id]
                blocks.append(JUDGE_ARMS.format(id="w_" + id, name=a["name"]))
                keys.append("w_" + id)
            else:
                b, r = blows[id], st["blows"][id]
                two = b.get("two_way")
                blocks.append(JUDGE_BLOW.format(id=id, name=b["name"], red_when=b["red_when"], status=r.get("status"), asof=r.get("asof"),
                                                two_way=' If RED, say which way in "direction": "us" or "china".' if two else "",
                                                dirfield=', "direction": "us"|"china"|null' if two else ""))
                keys.append(id)
        prompt = (JUDGE_HEAD.replace("{today}", today) + "\n\n" + "\n\n".join(blocks)).replace("{", "{{").replace("}", "}}")
        data, err = E.soft_signals(prompt, keys)
        calls += 1
        if err:
            failures.append(err)
            if len(failures) >= 2 and all(f == failures[0] for f in failures):
                # the same failure twice is an account or key problem, not a transient one: stop burning calls this run
                break
            continue
        for _, kind, id in batch:
            if kind == "ind":
                apply_indicator(by[id], st["indicators"][id], data.get(id) or {}, today, log)
            elif kind == "align":
                apply_align(cfg, actors[id], st["actors"][id], data.get("x_" + id) or {}, today, log, has_comtrade)
            elif kind == "arms":
                apply_arms(cfg, actors[id], st["actors"][id], data.get("w_" + id) or {}, today, log)
            else:
                apply_blow(blows[id], st["blows"][id], data.get(id) or {}, today, log)
    if failures:
        reason = failures[0]
        reason = reason[len("Claude check not run: "):] if reason.startswith("Claude check not run: ") else reason
        stopped = len(failures) < calls or len(queue) > len(failures) * n
        st["judgment_error"] = {"date": today, "reason": reason, "failed": len(failures), "calls": calls, "due": len(queue)}
        log.append(("note", "Judgment checks not run",
                    f"{len(failures)} of {calls} Claude call(s) failed — {reason}. {len(queue)} item(s) were due"
                    + ("; the rest were skipped to save calls" if stopped else "")
                    + ". Unverified tiles keep their seeds and the band stays wide until the checks run.", ""))
    return calls


def sourced(resp):
    return bool(resp.get("evidence")) and bool(re.match(r"https?://", str(resp.get("source_url") or "")))


def to_num(v):
    if isinstance(v, str):
        try:
            return float(v.replace(",", "").replace("%", "").replace("+", "").strip())
        except ValueError:
            return v
    return v


def apply_indicator(ind, rec, resp, today, log):
    rec["checked"] = today
    if not resp.get("evidence"):
        rec["note"] = "judgment check returned nothing for this item; previous value kept"
        return
    lo, hi = score_range(ind)
    value, score = to_num(resp.get("value")), to_num(resp.get("score"))
    was_estimate = unverified(rec)
    rec.update({"asof": today, "evidence": resp.get("evidence", ""), "source_url": resp.get("source_url") or rec.get("source_url", ""),
                "evidence_asof": resp.get("asof"), "stale": False, "seed": False})
    if sourced(resp):
        rec["basis"] = "sourced"
    if resp.get("changed") is False and not (was_estimate and value is not None):
        rec["note"] = "re-checked; no newer evidence"
        sc = rec.get("score")
        log.append(("judgment", ind["id"], f"{ind['name']}: unchanged at {rec.get('display') or rec.get('value')}" + (f" (score {sc:+.1f})" if is_num(sc) else "") + ".", rec["evidence"]))
        return
    computed = score_from_value(ind, value)
    if computed is not None:
        score, note = computed, "score recomputed from value using the anchors"
    elif is_num(score) and lo <= score <= hi:
        note = "score from judgment"
    else:
        if was_estimate:
            rec["basis"] = "estimate"
        rec["note"] = f"rejected: score {score!r} outside the anchors' range {lo}..{hi}; previous value kept"
        log.append(("judgment", ind["id"], f"{ind['name']}: response rejected (score {score!r} outside {lo}..{hi}).", resp.get("evidence", "")))
        return
    old = rec.get("score")
    rec.update({"value": value, "display": f"{value}{(' ' + ind['unit']) if ind.get('unit') and is_num(value) else ''}" if value is not None else "",
                "score": round(clip(score, lo, hi), 2), "note": note})
    log.append(("judgment", ind["id"], f"{ind['name']}: {rec['display']} → score {rec['score']:+.1f}" + (f" (was {old:+.1f})" if is_num(old) else "") + ".", rec["evidence"]))


def rebase_actor(cfg, rec):
    """Recompute an actor's structural bases from whatever inputs are sourced; seeds stay until both sides are."""
    ai = cfg["actor_inputs"]
    if rec.get("arms_sourced") and is_num(rec.get("arms_split")) and is_num(rec.get("unga_gap")):
        rec["security_base"] = round(clip(interp(rec["arms_split"], ai["arms_anchors"]) + 0.5 * interp(rec["unga_gap"], ai["unga_anchors"]), -5, 5), 2)
        rec["security_sourced"] = True
    if rec.get("trade_sourced") and is_num(rec.get("trade_share")):
        rec["trade_base"] = round(interp(rec["trade_share"], ai["trade_anchors"]), 2)
    rec["basis"] = actor_basis(rec)


def apply_align(cfg, a, rec, resp, today, log, has_comtrade):
    rec["checked"] = today
    if not resp.get("evidence"):
        return
    rec.update({"asof": today, "evidence": resp["evidence"], "source_url": resp.get("source_url", ""), "seed": False})
    ts = to_num(resp.get("trade_split_pts"))
    if not has_comtrade and is_num(ts) and sourced(resp) and re.search(r"\b(19|20)\d\d\b", resp["evidence"]):
        rec.update({"trade_share": round(clip(ts, -100, 100), 1), "trade_sourced": True, "trade_note": f"Claude check (Comtrade/WITS): US minus China {ts:+.0f} pts of total trade"})
    if resp.get("changed") is not False:
        for k in ("security_adj", "trade_adj"):
            v = to_num(resp.get(k))
            if is_num(v):
                rec[k] = int(clip(round(v), -3, 3))
    rebase_actor(cfg, rec)
    log.append(("judgment", a["id"], f"{a['name']}: security adj {rec['security_adj']:+d}, trade adj {rec['trade_adj']:+d}.", rec["evidence"]))


def apply_arms(cfg, a, rec, resp, today, log):
    """Fetched only when a SIPRI figure with a date is recorded; otherwise the actor stays Unverified."""
    rec["arms_checked"] = today
    v = to_num(resp.get("arms_split_pts"))
    ev = resp.get("evidence") or ""
    ok = is_num(v) and "sipri" in (ev + " " + str(resp.get("source_url") or "")).lower() and re.search(r"\b(19|20)\d\d\b", ev)
    if not ok:
        rec["arms_note"] = "no SIPRI figure with a date returned; security track stays the seed estimate"
        return
    rec.update({"arms_split": round(clip(v, -100, 100), 1), "arms_sourced": True, "arms_evidence": ev, "arms_url": resp.get("source_url", ""),
                "arms_note": f"SIPRI: US+allies minus China+Russia {v:+.0f} pts"})
    rebase_actor(cfg, rec)
    log.append(("judgment", a["id"], f"{a['name']}: SIPRI arms split {v:+.0f} pts.", ev))


def apply_blow(b, rec, resp, today, log):
    rec["checked"] = today
    if not resp.get("evidence"):
        return
    s = str(resp.get("status", "")).upper()
    if s not in ("GREEN", "AMBER", "RED"):
        return
    rec.update({"status": s, "reading": resp["evidence"], "evidence": resp["evidence"], "source_url": resp.get("source_url", ""),
                "asof": today, "seed": False, "direction": resp.get("direction")})
    if sourced(resp):
        rec["basis"] = "sourced"


def fetch_unga(E, cfg, st, today):
    """Bailey–Strezhnev–Voeten ideal points: each actor's distance to China minus distance to the US (positive = closer to the US)."""
    ai = cfg["actor_inputs"]
    if all(r.get("unga_checked") and days_between(r["unga_checked"], today) < ai["unga_cadence_days"] for r in st["actors"].values()):
        return None
    meta = json.loads(E.http_get("https://dataverse.harvard.edu/api/datasets/:persistentId/?persistentId=doi:10.7910/DVN/LEJUQZ"))
    files = [f["dataFile"] for f in meta["data"]["latestVersion"]["files"]]
    pick = max((f for f in files if f.get("filename", "").lower().startswith("idealpointestimates") and f["filename"].endswith(".csv")), key=lambda f: f["id"])
    rows = list(csv.DictReader(io.StringIO(E.http_get(f"https://dataverse.harvard.edu/api/access/datafile/{pick['id']}", timeout=120).decode("utf-8", "ignore"))))
    year = max(int(r["year"]) for r in rows if r.get("year"))
    ip = {r["iso3c"]: float(r["IdealPointFP"]) for r in rows if r.get("year") == str(year) and r.get("IdealPointFP") not in (None, "", "NA")}
    us, cn = ip["USA"], ip["CHN"]
    for a in cfg["actors"]:
        rec = st["actors"][a["id"]]
        vals = [abs(ip[c] - cn) - abs(ip[c] - us) for c in a["iso3"] if c in ip]
        rec["unga_checked"] = today
        if vals:
            rec["unga_gap"] = round(sum(vals) / len(vals), 2)
            g = rec["unga_gap"]
            rec["unga_note"] = f"UN votes {year} ({pick['filename']}): {abs(g):.2f} closer to {'the US' if g > 0 else 'China'} in ideal-point distance"
            rebase_actor(cfg, rec)
    return f"{pick['filename']}, {year}"


# ----------------------------------------------------------------------------- history and momentum
def history_rows(hist, today, row):
    rows = [h for h in hist if not (h["date"] == today and not h.get("seed"))]
    rows.append(row)
    rows.sort(key=lambda h: (h["date"], not h.get("seed")))
    return rows


def ago_row(hist, today, days):
    """The latest non-seed-ghost row at or before today − days, within a tolerance; None if history is too short."""
    target = dt.date.fromisoformat(today) - dt.timedelta(days=days)
    tol = max(7, days // 4)
    best = None
    for h in hist:
        if h.get("ghost"):
            continue
        d = dt.date.fromisoformat(h["date"])
        if target - dt.timedelta(days=tol) <= d <= target and (best is None or h["date"] >= best["date"]):
            best = h
    return best


def momentum(hist, today, cur):
    out = {}
    for k in READINGS:
        out[k] = {}
        for n in (30, 90, 365):
            r = ago_row(hist, today, n)
            out[k][str(n)] = round(cur[k] - r[k], 2) if r and is_num(r.get(k)) else None
    return out


def substitution(hist, today, st):
    r = ago_row(hist, today, 365)
    if not r or not r.get("scores"):
        return {"text": "China exiting Western chokepoints vs. West exiting Chinese chokepoints: needs a year of history.", "faster": None}
    d = lambda k: (st["indicators"][k]["score"] - r["scores"].get(k, st["indicators"][k]["score"])) if is_num(st["indicators"][k].get("score")) else 0.0
    c3, c4, m3, m5 = d("c3"), d("c4"), d("m3"), d("m5")
    china = -(c3 + c4) / 2      # c3/c4 falling = China closing the gap
    west = (m3 + m5) / 2        # m3/m5 rising = the West getting out
    return {"text": f"China exiting Western chokepoints: c3 {c3:+.1f}, c4 {c4:+.1f} over 365 days; West exiting Chinese chokepoints: m3 {m3:+.1f}, m5 {m5:+.1f}.",
            "faster": "china" if china > west else "west" if west > china else None}


# ----------------------------------------------------------------------------- main entry
def apply_overrides(cfg, st, today, log):
    """balance_overrides.json: {"indicators": {id: {value|display, score?, asof, source_url, evidence}}, "blows": {id: {status, reading, asof, source_url, evidence}}}.
    A manual entry counts as sourced. It is applied every run until removed, so the cadence clock runs from its asof date."""
    ov = load_json(OVERRIDES_FILE, None) or {}
    by = {i["id"]: i for i in cfg["indicators"]}
    done = []
    for id, o in (ov.get("indicators") or {}).items():
        ind, rec = by.get(id), st["indicators"].get(id)
        if not ind or not rec or not isinstance(o, dict) or not o.get("asof"):
            continue
        value = to_num(o.get("value")) if o.get("value") is not None else rec.get("value")
        computed = score_from_value(ind, value) if value is not None else None
        score = computed if computed is not None else to_num(o.get("score"))
        if not is_num(score):
            continue
        lo, hi = score_range(ind)
        rec.update({"value": value, "display": o.get("display") or (str(o.get("value")) if o.get("value") is not None else rec.get("display")),
                    "score": round(max(lo, min(hi, float(score))), 2), "asof": o["asof"], "checked": o["asof"], "evidence_asof": o["asof"],
                    "source_url": o.get("source_url", ""), "evidence": "Manual entry: " + str(o.get("evidence", "")).strip(),
                    "basis": "manual", "stale": False, "seed": False, "note": "hand-entered evidence from balance_overrides.json"})
        done.append(id)
    blows = {b["id"]: b for b in cfg["blows"]}
    for id, o in (ov.get("blows") or {}).items():
        b, rec = blows.get(id), st["blows"].get(id)
        if not b or not rec or not isinstance(o, dict) or not o.get("asof") or b.get("kind") == "mirror":
            continue
        status = str(o.get("status", rec.get("status", "GREEN"))).upper()
        rec.update({"status": status if status in ("GREEN", "AMBER", "RED") else rec.get("status"), "reading": o.get("reading", rec.get("reading", "")),
                    "evidence": "Manual entry: " + str(o.get("evidence", "")).strip(), "source_url": o.get("source_url", ""),
                    "asof": o["asof"], "checked": o["asof"], "basis": "manual", "seed": False})
        done.append(id)
    if done:
        log.append(("note", "Manual evidence applied", f"Hand-entered evidence used for: {', '.join(done)} (balance_overrides.json).", ""))
    return done


def run(E, boards):
    cfg = load_json(CONFIG_FILE, None)
    if not cfg:
        raise RuntimeError("balance_config.json missing or unreadable")
    today = E.TODAY
    prev = load_json(STATE_FILE, None)
    hist = load_json(HISTORY_FILE, [])
    log = []   # (kind, name, text, evidence)
    fresh = prev is None or "indicators" not in (prev or {})
    st = seed_state(cfg) if fresh else {"indicators": prev["indicators"], "actors": prev["actors"], "blows": prev["blows"]}
    # carry forward anything new in config
    seeded = seed_state(cfg)
    for sec in ("indicators", "actors", "blows"):
        for k, v in seeded[sec].items():
            st[sec].setdefault(k, v)
    by = {i["id"]: i for i in cfg["indicators"]}

    # mirrors first: they are part of the seed reading too
    def do_mirrors():
        n, txt = mirror_t1(boards)
        st["indicators"]["t1"].update({"value": n, "display": txt, "score": round(score_from_value(by["t1"], n), 2), "asof": today, "checked": today, "stale": False, "seed": False})
        step, txt = fiscal_step(boards)
        st["indicators"]["h4"].update({"value": step, "display": txt, "score": round(score_from_value(by["h4"], step), 2), "asof": today, "checked": today, "stale": False, "seed": False})
        fs = {t["id"]: t["status"] for t in boards.get("fiscal", [])}
        b3 = "RED" if "RED" in (fs.get("s3"), fs.get("s4")) else "AMBER" if "AMBER" in (fs.get("s3"), fs.get("s4")) else "GREEN"
        st["blows"]["b3"].update({"status": b3, "reading": f"Mirror of the Fiscal board: political pressure {fs.get('s3', '?').title()}, stated ceiling {fs.get('s4', '?').title()}.",
                                  "asof": today, "checked": today, "seed": False})
    do_mirrors()
    apply_overrides(cfg, st, today, log)

    if fresh:
        cur, bsc, _ = compute(cfg, st, today)
        seed_bands = uncertainty_bands(cfg, st, today, cur)
        for g in cfg["ghosts"]:
            hist = [h for h in hist if h["date"] != g["date"]] + [{"date": g["date"], "overall": g["value"], "sc_peace": None, "sc_war": None, "seed": True, "ghost": True, "basis": g.get("basis", "judgment"), "note": g.get("note", "judgment seed")}]
        hist.append({"date": cfg["seed_date"], **{k: round(cur[k], 2) for k in READINGS}, "boards": {k: (round(v, 2) if v is not None else None) for k, v in bsc.items()},
                     "band": seed_bands["overall"], "bands": seed_bands,
                     "scores": {k: r["score"] for k, r in st["indicators"].items()}, "seed": True})
        log.append(("note", "Seeded", f"Balance seeded: Overall {cur['overall']:+.1f} (band {seed_bands['overall'][0]:+.1f} to {seed_bands['overall'][1]:+.1f}), "
                    f"supply chains — peace {cur['sc_peace']:+.1f}, war {cur['sc_war']:+.1f}.", ""))

    # hard data, tile by tile; seeded values are always due
    for ind in cfg["indicators"]:
        if ind["kind"] != "hard":
            continue
        rec = st["indicators"][ind["id"]]
        if not (fresh or rec.get("seed") or due(rec, ind["cadence_days"], today)):
            continue
        rec["checked"] = today
        try:
            got = FETCHERS[ind["fetch"]](E, ind)
            sc = got.get("score")
            if sc is None:
                sc = score_from_value(ind, got["value"])
            if sc is None:
                raise RuntimeError(f"could not score value {got.get('value')!r}")
            rec.update({"value": got["value"], "display": got.get("display") or str(got["value"]), "score": round(sc, 2), "asof": got.get("asof", today),
                        "stale": False, "seed": False, "basis": "fetched", "note": got.get("note", ""), "source_url": got.get("source_url") or ind.get("source_url", ""), "unit": got.get("unit", ind.get("unit", ""))})
        except Exception as e:
            rec.update({"stale": True, "note": f"fetch failed: {str(e)[:200]}"})

    # Trade shares: UN Comtrade when a key is present, otherwise World Bank WITS (keyless, lags a year or two)
    ai = cfg["actor_inputs"]
    keyed = bool(os.environ.get("COMTRADE_API_KEY"))
    for a in cfg["actors"]:
        r = st["actors"][a["id"]]
        if r.get("comtrade_checked") and days_between(r["comtrade_checked"], today) < ai["comtrade_cadence_days"]:
            continue
        r["comtrade_checked"] = today
        try:
            share, year, src = None, int(today[:4]) - 1, "Comtrade" if keyed else "WITS"
            yrs = [int(today[:4]) - 1 - back for back in range(0, 4)]
            if keyed:
                for y in yrs:
                    try:
                        share, year = comtrade_share(E, a["m49"], y), y
                        break
                    except RuntimeError:
                        continue
            else:
                share, year = wits_share(E, a["m49"], sorted(yrs))
            if share is None:
                raise RuntimeError(f"no {src} totals for {yrs[-1]}–{yrs[0]}")
            r.update({"trade_share": round(share, 1), "trade_sourced": True, "trade_year": year,
                      "trade_note": f"{src} {year}: US minus China {share:+.0f} pts of total trade"})
            rebase_actor(cfg, r)
        except Exception as e:
            r["trade_note"] = f"{'Comtrade' if keyed else 'WITS'} fetch failed: {str(e)[:160]}; trade base carried forward"

    # UN voting (Bailey–Strezhnev–Voeten ideal points)
    try:
        got = fetch_unga(E, cfg, st, today)
        if got:
            log.append(("note", "UN voting data", f"UN General Assembly ideal points refreshed from {got}.", ""))
    except Exception as e:
        for r in st["actors"].values():
            r["unga_note"] = f"UN voting fetch failed: {str(e)[:160]}"

    calls = run_judgments(E, cfg, st, today, log, force=fresh)

    # judgment staleness badges
    for ind in cfg["indicators"]:
        if ind["kind"] == "judgment":
            rec = st["indicators"][ind["id"]]
            rec["stale"] = decay_factor(cfg, ind, rec, today) < 1.0

    # readings
    cur, bsc, contrib = compute(cfg, st, today)
    bands = uncertainty_bands(cfg, st, today, cur)
    red_blows = [b for b in cfg["blows"] if st["blows"][b["id"]]["status"] == "RED"]
    freeze = next((b for b in red_blows if b.get("freeze")), None)
    banner = None
    if freeze and prev and prev.get("readings"):
        cur = {k: prev["readings"][k] for k in READINGS}
        banner = {"level": "red", "text": "War — position undefined. The dial is frozen at its last reading." if freeze["id"] == "b2" else "Shots fired between US and Chinese forces. The dial is frozen at its last reading."}
    elif any(b.get("banner") == "amber" for b in red_blows):
        banner = {"level": "amber", "text": "Escalation: a US-allied inspection regime is in force at Malacca/Lombok."}
    blow_notes = [f"Decisive blow: {b['name']}. Expected effect {fmt_move(b, st['blows'][b['id']])}. Indicators will catch up as data arrives." for b in red_blows]

    row = {"date": today, **{k: round(cur[k], 2) for k in READINGS}, "boards": {k: (round(v, 2) if v is not None else None) for k, v in bsc.items()},
           "band": bands["overall"], "bands": bands, "scores": {k: r["score"] for k, r in st["indicators"].items()}}
    hist = history_rows(hist, today, row)
    mom = momentum(hist, today, cur)
    subs = substitution(hist, today, st)

    # change log and alerts against the previous run
    items, alerts = [], []
    lim = cfg["changelog"]
    if prev and prev.get("readings"):
        pc = prev.get("contributions", {})
        for k in READINGS:
            d = cur[k] - prev["readings"][k]
            if abs(d) >= lim["reading_move"]:
                drv = max(contrib[k], key=lambda i: abs(contrib[k][i] - pc.get(k, {}).get(i, 0.0)), default=None)
                lab = driver_label(cfg, drv)
                items.append(note(f"{READING_NAMES[k]} {d:+.1f}" + (f" ({lab})" if lab else ""), f"Balance: {READING_NAMES[k]} {d:+.1f}" + (f" ({lab})" if lab else ""),
                                  f"Now {cur[k]:+.1f}, was {prev['readings'][k]:+.1f}."))
        for b in cfg["boards"]:
            o, n = (prev.get("boards") or {}).get(b["id"]), bsc.get(b["id"])
            if is_num(o) and is_num(n) and abs(n - o) >= lim["board_move"]:
                items.append(note(f"Board {b['id']} {n - o:+.1f}", f"Balance: board {b['id']} ({b['name']}) {n - o:+.1f}", f"Now {n:+.1f}, was {o:+.1f}."))
        pa = prev.get("actor_rows", {})
        for a in cfg["actors"]:
            sec, trd, _ = actor_tracks(cfg, a, st["actors"][a["id"]])
            o = pa.get(a["id"], {})
            for track, v in (("security", sec), ("trade", trd)):
                if is_num(o.get(track)) and abs(v - o[track]) >= lim["actor_move"]:
                    ev = st["actors"][a["id"]].get("evidence", "")
                    items.append(note(f"{a['name']} {track} {v - o[track]:+.0f}", f"Balance: {a['name']} {track} {v - o[track]:+.0f} ({ev[:120]})", ev))
        pb = prev.get("blows_status", {})
        for b in cfg["blows"]:
            s, o = st["blows"][b["id"]]["status"], pb.get(b["id"])
            if o and o != s:
                items.append({"board": "balance", "label": "Balance", "kind": "status", "name": f"Blow: {b['name']}", "old": o, "new": s,
                              "reading": st["blows"][b["id"]].get("reading", "")[:220]})
                if s == "RED":
                    alerts.append(f"Balance — decisive blow: {b['name']} -> RED\n   {st['blows'][b['id']].get('reading', '')}\n   Expected effect {fmt_move(b, st['blows'][b['id']])}.")
        pv = {k: v.get("value") for k, v in prev.get("indicators", {}).items()}
        for ind in cfg["indicators"]:
            if ind["kind"] != "hard":
                continue
            o, n = pv.get(ind["id"]), st["indicators"][ind["id"]].get("value")
            if is_num(o) and is_num(n) and o != 0 and abs(n - o) / abs(o) * 100 >= lim["value_move_pct"]:
                items.append({"board": "balance", "label": "Balance", "kind": "value", "name": f"{ind['id']} {ind['name']}", "old": o, "new": n,
                              "reading": st["indicators"][ind["id"]].get("display", "")[:220]})
    for kind, name, text, ev in log:
        items.append(note(name if kind == "note" else f"Judgment {name}", text, ev))
    r30 = ago_row(hist, today, 30)
    if r30 and is_num(r30.get("overall")):
        d30 = cur["overall"] - r30["overall"]
        p30 = (prev or {}).get("momentum", {}).get("overall", {}).get("30")
        if abs(d30) >= cfg["alerts"]["overall_move_30d"] and not (is_num(p30) and abs(p30) >= cfg["alerts"]["overall_move_30d"]):
            alerts.append(f"Balance — Overall moved {d30:+.1f} in 30 days, now {cur['overall']:+.1f}.")

    # assemble state and page data
    ind_rows = []
    for ind in cfg["indicators"]:
        r = st["indicators"][ind["id"]]
        eff = weight_factor(cfg, ind, r, today)
        ind_rows.append({"id": ind["id"], "board": ind["board"], "name": ind["name"], "short": ind.get("short", ""), "kind": ind["kind"],
                         "value": r.get("value"), "display": r.get("display"), "unit": r.get("unit", ind.get("unit", "")), "score": r.get("score"),
                         "asof": r.get("asof"), "checked": r.get("checked"), "stale": bool(r.get("stale")), "seed": bool(r.get("seed")),
                         "note": r.get("note", ""), "evidence": r.get("evidence", ""), "source": ind.get("source", ""),
                         "source_url": r.get("source_url") or ind.get("source_url", ""), "why": ind.get("why", ""), "anchors": ind.get("anchors_text", ""),
                         "w_all": ind["w_all"], "w_sc": ind["w_sc"], "u": ind["u"], "w_board": ind.get("w_board"), "decay": eff,
                         "weight": round(ind["w_all"] * eff, 3), "basis": r.get("basis"),
                         "unverified": unverified(r) or (ind["kind"] != "mirror" and not (r.get("source_url") or ind.get("source_url"))),
                         "source_text": r.get("source_text", "")})
    actor_rows = {}
    actor_list = []
    for a in cfg["actors"]:
        r = st["actors"][a["id"]]
        sec, trd, sc = actor_tracks(cfg, a, r)
        actor_rows[a["id"]] = {"security": sec, "trade": trd, "score": sc}
        actor_list.append({"id": a["id"], "name": a["name"], "supply_weight": a["supply_weight"], "supplies": a["supplies"],
                           "security": sec, "trade": trd, "score": sc, "evidence": r.get("evidence", ""), "source_url": r.get("source_url", ""),
                           "asof": r.get("asof"), "trade_note": r.get("trade_note", "trade: seed estimate"),
                           "arms_note": r.get("arms_note", "arms: seed estimate"), "arms_url": r.get("arms_url", ""),
                           "unga_note": r.get("unga_note", "UN voting: not fetched yet"), "seed": bool(r.get("seed")),
                           "basis": actor_basis(r), "unverified": actor_basis(r) == "estimate"})
    blow_list = []
    for b in cfg["blows"]:
        r = st["blows"][b["id"]]
        blow_list.append({"id": b["id"], "board": "balance", "group": "blows", "name": b["name"], "status": r["status"], "move": b.get("move"),
                          "move_text": fmt_move(b, r), "trip": b["red_when"], "reading": r.get("reading", ""), "evidence": r.get("evidence", ""),
                          "source": "Fiscal board" if b.get("kind") == "mirror" else "Claude web check", "url": r.get("source_url", ""),
                          "checked": r.get("checked"), "asof": r.get("asof"), "tag": "", "question": "", "basis": r.get("basis"),
                          "unverified": b.get("kind") != "mirror" and (not r.get("checked") or (r.get("status") in ("AMBER", "RED") and not r.get("source_url")))})
    readings = {k: round(cur[k], 2) for k in READINGS}
    state = {"updated": today, "readings": readings, "bands": bands, "momentum": mom, "substitution": subs,
             "boards": {k: (round(v, 2) if v is not None else None) for k, v in bsc.items()},
             "contributions": {k: {i: round(v, 4) for i, v in contrib[k].items()} for k in READINGS},
             "indicators": st["indicators"], "actors": st["actors"], "blows": st["blows"],
             "actor_rows": actor_rows, "blows_status": {b["id"]: st["blows"][b["id"]]["status"] for b in cfg["blows"]},
             "banner": banner, "blow_notes": blow_notes, "judgment_calls": calls, "judgment_error": st.get("judgment_error"),
             "rows": ind_rows, "actor_list": actor_list, "blow_list": blow_list,
             "methodology": {"boards": cfg["boards"], "decay": cfg["decay"], "ghosts": cfg["ghosts"], "unverified": cfg["unverified"],
                             "blows": [{"id": b["id"], "name": b["name"], "move": fmt_move(b, None), "red_when": b["red_when"]} for b in cfg["blows"]],
                             "blow_move_note": cfg.get("blow_move_note", ""),
                             "params": {i["id"]: i["params"] for i in cfg["indicators"] if i.get("params")},
                             "actor_anchors": {k: cfg["actor_inputs"][k] for k in ("trade_anchors", "arms_anchors", "unga_anchors", "alignment_cadence_days", "arms_cadence_days", "unga_cadence_days", "comtrade_cadence_days")},
                             "thresholds": {"changelog": cfg["changelog"], "alerts": cfg["alerts"], "judgment_items_per_call": cfg["judgment_items_per_call"], "judgment_calls_per_run": cfg["judgment_calls_per_run"]},
                             "weights": [{"id": i["id"], "board": i["board"], "name": i["name"], "w_all": i["w_all"], "w_sc": i["w_sc"], "u": i["u"],
                                          "kind": i["kind"], "cadence_days": i["cadence_days"], "w_board": i.get("w_board"), "anchors": i.get("anchors_text", "")} for i in cfg["indicators"]],
                             "actors": [{"name": a["name"], "supply_weight": a["supply_weight"]} for a in cfg["actors"]],
                             "actor_inputs": cfg["actor_inputs"]["_comment"]}}
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, ensure_ascii=False, default=str)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(hist, f, indent=1, ensure_ascii=False)

    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    page = {k: state[k] for k in ("updated", "readings", "bands", "momentum", "substitution", "boards", "banner", "blow_notes", "methodology", "judgment_error")}
    page.update({"indicators": ind_rows, "actors": actor_list, "blows": blow_list,
                 "history": [h for h in hist if h["date"] >= cutoff or h.get("ghost")]})
    reds, ambers = sum(b["status"] == "RED" for b in blow_list), sum(b["status"] == "AMBER" for b in blow_list)
    summary = (f"Overall {cur['overall']:+.1f} on a scale from −10 (China decisively winning) to +10 (US decisively winning). "
               f"Supply chains: {cur['sc_peace']:+.1f} in peace, {cur['sc_war']:+.1f} in war. "
               f"Decisive blows: {reds} tripped, {ambers} on watch, of {len(blow_list)}.")
    board = {"key": "balance", "label": "Balance", "title": "The Balance — US vs. China", "summary": summary, "isBalance": True,
             "gate": {"title": f"Overall {cur['overall']:+.1f}", "parts": []}, "groups": [], "tiles": blow_list, "balance": page}
    return board, items, alerts


def fmt_move(b, rec):
    if b.get("move") is None:
        return "freezes the dial"
    if b.get("two_way"):
        d = (rec or {}).get("direction")
        return "+1.0 (toward the US)" if d == "us" else "−1.0 (toward China)" if d == "china" else "±1.0"
    return f"{b['move']:+.1f}".replace("-", "−")


def driver_label(cfg, i):
    if not i:
        return ""
    if i == "H":
        return "H swing suppliers"
    ind = next((x for x in cfg["indicators"] if x["id"] == i), None)
    return f"{i} {ind.get('short', ind['name'])}" if ind else i


def note(name, text, reading=""):
    return {"board": "balance", "label": "Balance", "kind": "note", "name": name, "text": text, "reading": (reading or "")[:220]}
