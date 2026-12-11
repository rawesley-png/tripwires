# Tripwires — the self-updating app

One script fetches every source, scores both boards, rebuilds the app page, and alerts you
when a tile changes color. No Claude session is involved in the update. Standard library only.

| Board | Tiles | Sources |
|---|---|---|
| AI cycle tripwires | Buyers borrowing · Nvidia financing customers · Spending growth slowing · Chips easier to get · Rates · Lenders · Nvidia price · Oil | SEC filings (XBRL), FRED, Yahoo Finance, Claude + web search |
| US market tripwires | Rates · Stocks vs bonds · Earnings · Breadth · Credit and fear · Outside shock (five sub-lamps) · Economy · AI bell · Fed | FRED, Yahoo Finance, Claude + web search |
| Taiwan tripwires | Taipei's red lines · Beijing's language · Taiwan's politics · U.S. commitment · PLA readiness · China's war chest · Substitution race · Taiwan's clock · Taiwan's will · Drills to inspections · Mobilization signs · Markets smell it | Claude + web search, Yahoo Finance (Taiwan dollar, Taiwan ETF), Polymarket public API |

**Hard data** (rates, spreads, oil, VIX, CPI, unemployment, claims, Fed target, yen, S&P 500, equal-weight
vs cap-weight, Nvidia price and inventory, hyperscaler capex vs cash flow) comes from FRED, Yahoo, and the SEC.
**Soft signals** (two Claude calls per run — one for the AI and market boards, one for Taiwan: earnings-call language, cloud backlog, AI-lab financing, GPU rental prices, memory pricing,
TSMC, forward P/E and estimate revisions, breadth statistics, China/Taiwan, financial-accident indicators,
policy shocks, Fed outlook) come from Claude with web search. Without an Anthropic key, those tiles
say "not checked" and the hard-data tiles still work.

## Files

- `tripwires.py` — the engine. Thresholds are in the `CONFIG` block at the top.
- `template.html` — the app. The engine injects the data and writes `docs/index.html`.
- `docs/` — the built app (`index.html`, `data.json`). This is what you open or host.
- `history.json` — every reading, per tile, for the trend lines. `state.json` — last statuses, for alerts.

## Setup (15 minutes)

1. Copy `.env.example` to `.env` and fill in:
   - `FRED_API_KEY` — free, instant: https://fred.stlouisfed.org/docs/api/api_key.html
   - `ANTHROPIC_API_KEY` — https://console.anthropic.com (about $0.20–0.50 per run)
   - `EDGAR_USER_AGENT` — your name and email (the SEC requires it in the request header)
   - Alerts: Gmail address plus an *app password* (Google Account → Security → 2-Step Verification → App passwords),
     and/or Pushover for phone push.
2. `python3 tripwires.py --test` — confirms alert delivery.
3. `python3 tripwires.py` — first run. Sets the baseline and alerts on anything already amber or red.
4. Open `docs/index.html`.

## Two ways to run it

**A. Your Mac, viewed anywhere.** Schedule it with the included `com.tripwires.plist`
(edit the path, then `cp com.tripwires.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.tripwires.plist`).
Put the folder in iCloud Drive and `docs/index.html` opens on your phone from the Files app. It's a single
self-contained file, so it works offline.

**B. GitHub, no computer needed.** Push the folder to a GitHub repository, add the `.env` values as repository
Secrets (same names), and turn on GitHub Pages (Settings → Pages → Deploy from a branch → `/docs`). The included
workflow runs every weekday, rebuilds the app, and commits it; the page is at
`https://<you>.github.io/<repo>/`. Note: GitHub Pages sites are public unless the repository is on a paid
plan with private Pages — the page contains only market data, nothing personal. Set `SITE_URL` so alerts link to it.

## Reading it

- Colors: green calm, amber watch, red tripped. A tile whose data fetch fails shows amber with the error, so
  silence never means "broken."
- The bell (AI board) rings when spending growth and chip availability both leave calm.
- The gate (market board) counts the three trigger tiles only; amplifiers and drivers don't count.
- The Taiwan gate counts three conditions: a reason (red lines, Beijing's language), an opening (three or more of the six opening tiles off green), and a decision (inspections, mobilization). The markets tile confirms; it doesn't count.
- The Taiwan board is mostly web-checked, so it needs the Anthropic key to be meaningful; without it only the markets tile is live.
- Any change to amber or red sends an alert; Monday's run sends the full table regardless.

## Relationship to the two claude.ai dashboards

The pages published in claude.ai are refreshed only when a Claude session writes to them. This app is the
script-refreshed version of the same boards with the same rules. Use this one for the unattended daily update;
ask Claude to refresh the claude.ai pages when you want a reasoned write-up alongside the numbers.

## Hand-off to Claude Code

Paste this into Claude Code (model: Claude Opus 5.5, effort: medium) with the folder open:

> Set up the tripwires app in this folder. Read README.md first. Create `.env` from `.env.example` and ask me for each value one at a time: FRED_API_KEY, ANTHROPIC_API_KEY, my name and email for EDGAR_USER_AGENT, and my Gmail address and app password for alerts. Run `python3 tripwires.py --test` and confirm I received the test email. Run `python3 tripwires.py` and open `docs/index.html` in my browser so I can check it. Then schedule it on this Mac with launchd every weekday at 7:30am using `com.tripwires.plist` as the template, and verify the job is loaded. If I say I want it hosted instead, create a private GitHub repository, push the folder, add the same values as repository Secrets, enable GitHub Pages from the `/docs` folder, set SITE_URL to the Pages address, and run the workflow once manually. Do not change any thresholds. When done, tell me exactly what will arrive in my inbox, when, and where the app lives.


## Added 2026-09-25: Plumbing and Fiscal dominance boards

Two more boards, rendered as tabs on the same page:

- **Plumbing tripwires** (`#plumbing`): the overnight repo market, the offshore dollar market, the new shadow-money
  floors, and the episode-to-meltdown sequence. Gate is a four-stage ladder (spike → spike stays → transmission →
  Fed fails to act). Hard data: FRED `SOFR`, `IORB`, `DFEDTARU`, `RPONTSYD`, `RRPONTSYD`, `WRESBAL`, `WLCFLPCL`,
  `SWPT`, `DGS10`, `DTWEXBGS`; Yahoo `^MOVE`, `JPY=X`, `SPY`. Soft signals: one extra Claude call (`PLUMBING_PROMPT`).
- **Fiscal dominance tripwires** (`#fiscal`): the four steps from central bank to Treasury financier, the market's
  verdict, and the pressure on the Fed. Gate is a four-step ladder. Hard data: FRED `WALCL`, `WRESBAL`, `T5YIFR`,
  `T10YIE`, `DFII30`, `DGS30`, `DTWEXBGS`, `GDP`, `A091RC1Q027SBEA`; Yahoo `GC=F`. Soft signals: one extra Claude
  call (`FISCAL_PROMPT`).

Each run now makes four Claude calls instead of two (about $0.40–0.90 per run at Sonnet prices). Tile ids are
unique across boards: `r*`, `e*`, `n*`, `q1`/`q2` on plumbing; `s*`, `v*`, `p*` on fiscal. History and state are keyed
by tile id, so existing `history.json` and `state.json` files carry forward untouched and the new tiles start fresh.

## Added 2026-09-25 (second pass)

- Tabs now run fastest-clock-first: Plumbing, Market, AI cycle, Fiscal, Taiwan. Each board carries a short `label`
  for the tab strip and keeps its full `title` for the heading.
- The market board's breadth tile counts the S&P 500 constituents below their own 200-day average itself (Wikipedia
  constituent list cached 30 days in `constituents.json`; one Yahoo call per member, about 20–40 seconds with 8
  threads). Amber at 50% below, red at 65%. The web-check number is only a fallback now.
- Gate lamps that are green now render green (they were falling back to the "off" grey).
- Hash routing works for any tab (`#plumbing`, `#fiscal`, …) and follows back/forward navigation.

## Added 2026-09-25 (third pass): daily change log

Each run compares itself with the previous run and appends an entry to `changelog.json` (kept 90 days): every tile
whose status changed, every gate whose title changed, and every hard-data value that moved 3% or more (countdowns,
streaks and mirror tiles excluded via `CONFIG["value_log_skip"]`). The site gets a **Log** tab with the day-by-day
record, and every board shows a "Since last run" line under its summary. The first run after deploying records
"First run; nothing to compare." — the log starts the next day.

## Added 2026-12-05: the Balance tab (US–China sliding scale)

The full specification is [`BALANCE-BRIEF-v4.md`](BALANCE-BRIEF-v4.md). The code is `balance.py`; every number that turns
data into a dial lives in `balance_config.json`. Balance never writes to `state.json` or `history.json`; its own state is
`docs/balance.json` and its history `docs/balance_history.json`.

**The three readings**, each from −10 (China decisively winning) to +10 (US decisively winning):

- **Overall** — who is ahead in the whole contest: the weighted mean of every indicator, weights `w_all`.
- **Supply chains — war** — who holds the supply-chain levers if every lever is usable: weights `w_sc`.
- **Supply chains — peace** — who holds the levers that can be pulled without a war: weights `w_sc × u`, where `u` is
  the lever's peacetime usability (China's minerals and intermediates are usable in a trade dispute; America's sea lanes
  and dollar excision mostly are not).

Board H (swing suppliers) scores ten countries or groups on a security track (SIPRI arms-import split, plus half the UN
General Assembly ideal-point score from the Bailey–Strezhnev–Voeten data on Harvard Dataverse) and a trade track
(UN Comtrade when `COMTRADE_API_KEY` is set, otherwise a Claude check citing Comtrade/WITS), plus named alignment moves.
SIPRI has no API, so the arms split is a Claude check that counts as sourced only when it records a SIPRI figure with a date.

**Principle 9 (from the brief).** The American institutional premium is a position, and fiscal dominance is how it erodes.
China's leadership said on the record in January 2021 that "time and momentum are on our side"; a US fiscal breakdown
is the mechanism that would make that true. So the Fiscal board's staircase is mirrored into Board K as `h4`.

**The headline and the band.** Every reading is computed with every tile at full weight. The band around it is a
no-netting envelope: for each unverified or stale tile, the engine measures how far the reading moves if that tile alone
is set to its discounted weight; upward moves are summed into the top of the band and downward moves into the bottom.
Width is the sum of what each unverified or stale tile could move the reading if its weight were discounted; moves in
opposite directions are not netted, so the band only narrows as tiles are verified.

**The decay rule.** A judgment tile (Claude web check) is discounted to 1× up to 45 days old, 0.5× to 120 days, 0.25×
after, and shows a Stale badge once discounted. Hard data keeps its last value and shows its date; a failed fetch keeps
the previous value, is marked stale, and records the error.

**The unverified rule.** Every seed carries a `basis`: `fetched` or `estimate` (§6 of the brief). An estimate shows an
Unverified badge and is discounted to 0.5× in the band until a fetch or a Claude check replaces it with a sourced value
and date. Estimates are retried every run until that happens. A tile with no recorded source URL also shows the badge.
The first run attempts every fetch and every Claude check regardless of cadence.

**Changing a judgment.** Weights, anchors, `u` values, supply weights, cadences, decay steps, the estimate discount,
decisive-blow move points and the 2016/2021 ghost markers are all judgments, recorded in `balance_config.json` and
printed in the page's Method section:

- a weight: edit `w_all` (Overall) or `w_sc` (supply chains) on the indicator, or `w_all` on the board for Board H;
- an anchor: edit the indicator's `anchors` (`[value, score]` pairs) and its `anchors_text` to match;
- a `u` value: edit `u` on the indicator (or on board H);
- a supply weight: edit `supply_weight` on the actor.

Weights are relative; the engine normalizes them. Changes take effect on the next run.

**Secrets.** Add `EIA_API_KEY` (free, https://www.eia.gov/opendata/) for US net petroleum exports and `COMTRADE_API_KEY`
(free tier, https://comtradeplus.un.org/) for swing-actor trade shares. Without them those inputs stay unverified. Each
run makes zero to three extra Claude calls (eight items each) for due judgment tiles; the first run checks every item.

**Tests.** `python3 -m unittest tests/test_balance.py -v` runs acceptance tests 2–7 and 11 against the committed boards
and live keyless feeds, with no Claude calls.

## Balance

### Hand-entered evidence

Some tiles can't be sourced automatically — a figure that only exists in a Chinese-language monthly, a dataset behind a form, or a number you have from a filing. Put it in `balance_overrides.json`:

```json
{"indicators": {"t3": {"value": 11, "display": "11 days of LNG safety stock", "asof": "2026-11-30",
                       "source_url": "https://www.moeaea.gov.tw/", "evidence": "Energy Administration monthly statistics, November 2026."}},
 "blows": {"b8": {"status": "GREEN", "reading": "No ex-China magnet plant at 10,000 t/yr funded.", "asof": "2026-12-01",
                  "source_url": "https://mpmaterials.com/", "evidence": "MP Materials Q3 2026 results."}}}
```

A manual entry is scored with the tile's anchors, counts as sourced (no Unverified badge), is applied every run until you remove it, and the Claude check skips that tile while the entry is in place. `balance_overrides.example.json` shows the shape.

## Run it on your Mac instead of GitHub Actions

The Claude checks are the only thing that costs money. Run locally, they go through the Claude Code command line (`claude -p`), which bills your Claude subscription instead of API credits; the hard-data fetches and the publish to GitHub Pages work the same.

```bash
git clone https://github.com/rawesley-png/tripwires ~/tripwires   # or wherever you keep it
# keys: the repo's .env (gitignored) is read by the engine; if it already has FRED_API_KEY, skip this
# cp ~/tripwires/scripts/env.example ~/tripwires/.env
bash ~/tripwires/scripts/install_launchd.sh                        # weekdays 8:45 a.m.; runs at next wake if the Mac was asleep
bash ~/tripwires/scripts/run_local.sh                              # run once now to check it works
```

- `scripts/run_local.sh` pulls, runs the engine with `SOFT_BACKEND=claude-cli`, commits `docs/` and the history files, and pushes. Log: `~/Library/Logs/tripwires/run.log`.
- The CLI must be signed in (`claude` once, interactively). Checks run in an empty temporary folder, so no project CLAUDE.md or hooks load (your user-level `~/.claude` settings still apply); web search is pre-approved with `--allowedTools "WebSearch,WebFetch"`.
- Set `CLAUDE_CLI_MODEL=sonnet` in the env file to keep the checks light on your plan's usage.
- The GitHub Actions schedule is commented out in `.github/workflows/tripwires.yml` (so the two never push at once); the Actions **Run workflow** button still works for a one-off cloud run, which uses the API key.
- Uninstall: `launchctl bootout gui/$(id -u)/com.tripwires.daily && rm ~/Library/LaunchAgents/com.tripwires.daily.plist`.
