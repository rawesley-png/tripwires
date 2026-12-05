# Claude Code brief — add "The Balance" (US–China sliding scale) to the tripwires site — v4

**Run this on Claude Opus 5.5, medium effort.** It has to read an existing codebase and extend it without breaking five live boards, write resilient fetchers for a dozen public feeds, and keep a scoring method honest. If cost matters more than a clean first pass, Claude Sonnet 5.5 at medium will do it in two or three rounds.

Repo: `rawesley-png/tripwires` (GitHub Pages at https://rawesley-png.github.io/tripwires/). Work on a branch, open a PR, do not touch the existing boards' tiles or their IDs.

v4.1 amendments (2026-12-05, after the first seed check): m2 and k2 re-anchored as positions rather than uses; k1 and a1 removed from the supply-chain readings; **m7 manufactured intermediates** added (Board E w_all 15); §6 seed-check ranges replaced with what the corrected table yields. v4 changes vs v3: §6 now states the **basis of every seed** (fetched this session vs. estimate from memory) and adds the **unverified rule** — no estimate carries full weight on the public page until a sourced value replaces it; two `why` lines reworded to state a documented fact plus what the tile measures, instead of an inference about intent. v3 changes vs v2: Board K gains **h4 Fiscal-dominance step**, a mirror of the existing Fiscal board's staircase (0–4), and Board K's weight rises from 5 to 8. v2 changes vs v1: Board H is now **Swing suppliers and the South** (actor-level positioning, replaces the old Global South board); Board E gains **m5 corporate footprint** and **m6 industrial capacity**; two decisive-blow tiles added (b13 India chooses, b14 petro-yuan); seed check ranges updated.

---

## 0. What this is

A seventh tab, **Balance** (`#balance`), placed last before **Log**. It shows a sliding scale from **−10 (China decisively winning)** to **+10 (US decisively winning)** for the US–China contest, built the same way the tripwire boards are built: a set of indicators, each with a public source, a cadence, a mapping from value to score, and a weight. The engine re-scores every run, appends to history, writes to the changelog, and alerts on big moves. Three readings are shown, not one:

| Reading | Question it answers | How it's computed |
|---|---|---|
| **Overall** | Who is ahead in the whole contest | Weighted mean of all indicators, weights `w_all` |
| **Supply chains — peace** | Who holds the levers that can be pulled without a war | Indicators tagged supply-chain, weighted by `w_sc × u`, where `u` is the lever's peacetime usability (0–1) |
| **Supply chains — war** | Who holds the levers if everything is usable | Same indicators, weighted by `w_sc` alone |

Plus a **momentum** line (30 / 90 / 365-day change of each reading), a **substitution-velocity** line, and a **Decisive blows** strip: binary tripwire tiles, each annotated with how many points it would move the dial.

Seed readings on day one must come out near **Overall +1.4, Supply chains — peace −1.0, Supply chains — war +0.8**. If they don't, the mapping anchors in §3 are wrong — fix the anchors, don't fudge the weights.

---

## 1. First principles the design encodes (read before coding)

1. **Position, not events.** The other boards ask "did the thing happen." This board asks "where do we stand." So every indicator maps a *level* to a score; the changelog handles movement.
2. **A chokepoint's value = the other side's time to substitute × their cost meanwhile − your own cost of denying.** Share alone scores nothing; anchors below are chosen so that unreplaceable things score high and replaceable things score low.
3. **Peacetime usability differs by lever.** China's levers (minerals, intermediates, energy hardware) can be pulled in a trade dispute; America's biggest (sea lanes, dollar excision) only in a war. Hence two supply-chain readings. `u` values are fixed in config and shown on the page.
4. **A lead you don't physically hold is a dependency.** The leading-edge chip lead is fabricated in Taiwan. Indicator `c4` (leading-edge capacity outside Taiwan) exists for that reason and `c1`/`c2` are not allowed to carry the whole tech board.
5. **The suppliers are players.** A chokepoint is only as reliable as the country that holds the mine, the assembly line, or the land route. Board H scores where the swing suppliers actually sit, on two tracks — security and trade — because most of them sit in different places on each (Riyadh buys American jets and sells Chinese oil). Corporations are suppliers too: Western multinationals' revealed preference (where they invest) is scored as its own indicator, because governments don't control it.
6. **Capacity is people as well as capital.** Fabs and shipyards need workers who can build them. `m6` scores industrial labor and automation, not just money announced.
7. **Stale judgment decays.** Hard-data indicators keep their last value and show its date. Judgment indicators (Claude web check) lose weight as they age: full weight to 45 days, half to 120, a quarter after. The dial shows an **uncertainty band** = the spread between the reading with all judgment tiles at their stale-discounted weight and the reading with them at full weight. Never silently carry a six-month-old opinion at full strength.
8. **Alliance = position.** Most "US" chokepoints are Dutch, Japanese, Korean, Taiwanese. The alliances board is weighted as if it were a supply-chain layer, and `a2` (US tariff posture toward allies) scores *against* the US when Washington taxes its own supply chain.
9. **The American institutional premium is a position, and fiscal dominance is how it erodes.** The dollar's reserve role, the Treasury market's depth, and the ability to fund alliances all rest on a central bank that is not the Treasury's financier. China's leadership has said on the record that "time and momentum are on our side" (January 2021); a US fiscal breakdown is the mechanism that would make that true. So the Fiscal board's staircase (which step the Fed is on) is mirrored into Board K as a level, not only as a decisive blow when it completes. China's own financial repression is not scored symmetrically: it is already priced into `f1`/`f2` (a controlled currency cannot be a reserve currency), and scoring it again would double count.
10. **Facts and judgments are kept apart and both are visible.** Every indicator value is a fact with a source and a date, or a judgment with an evidence sentence and a date. Everything that turns values into a dial — weights, anchors, usability factors, supply weights, decisive-blow "move" points, the 2016 and 2021 ghost markers — is a judgment, lives in config, is printed on the page's Method section, and is changeable in one line. The page never presents a judgment as a measurement.

---

## 2. Files and integration

Read `tripwires.py`, `template.html`, the Actions workflow, `history.json`, `changelog.json` and the Taiwan board's tile code first. Then:

- `balance_config.json` — the indicator table (§3) as data: id, board, name, source, cadence_days, kind (`hard`|`judgment`|`mirror`), anchors, `w_all`, `w_sc`, `u`, halflife rules, `question` (for judgment prompts), `why` (one line shown on the page). Swing actors (§3H) are entries with an `actor` field and two sub-scores.
- `balance.py` — fetchers + scoring, called from the engine's main run. Each fetcher returns `{value, asof, unit, source_url, note}` or raises; a failed fetch keeps the previous value and marks `stale=True` with the error in `note`. Never let one feed fail the run.
- `docs/balance.json` — current state: readings, bands, momentum, every indicator's value/score/weight/asof/stale, swing-actor rows, decisive-blow tiles, methodology block (weights and `u` copied from config so the page can show them).
- `docs/balance_history.json` — one row per run: `{date, overall, sc_peace, sc_war, boards:{board_id: score}, band:[lo,hi]}`. Seed rows (§6) flagged `"seed": true`.
- `template.html` — new tab per §5. Reuse the existing tile CSS, status colors, "Since last run" line, and the Log tab's entry format.
- Changelog: write an entry when any reading moves ≥ 0.2, any board score moves ≥ 0.5, any swing actor moves ≥ 1.0 on either track, any decisive-blow tile changes status, or a hard-data value moves 3%+ (same rule as the other boards; exclude mirror tiles).
- Alerts (existing email/Pushover path): fire when Overall moves ≥ 0.5 in 30 days, or any decisive-blow tile turns red.
- Secrets: add `EIA_API_KEY` (free, https://www.eia.gov/opendata/) and `COMTRADE_API_KEY` (free tier, https://comtradeplus.un.org/). Everything else is keyless. The Claude web check uses the key already in the workflow.
- Cadence: the engine runs daily; each indicator refreshes only when `now − asof ≥ cadence_days` (judgment tiles 30 days by default) so the Claude check isn't called thirty times a day.

---

## 3. The indicator table

Score mapping: piecewise-linear through the listed anchors, clipped to [−10, +10]. Positive = US. Weights are relative (they're normalized in code). `u` = peacetime usability of that lever for whoever holds it. Blank `w_sc` = not part of the supply-chain readings.

### Board A — Frontier technology and compute (w_all 15)

| id | Indicator | Source (primary → fallback) | Cadence | Anchors → score | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| c1 | Frontier model gap: best US minus best Chinese on one composite | Epoch AI Benchmarking Hub CSV (https://epoch.ai/data/ai-benchmarking-hub) → LMArena leaderboard dataset on Hugging Face → Artificial Analysis index if a key is added. Use the same composite every run; record which | 7 d | +20 pts → +8; +8 → +4; 0 → 0; −8 → −4 | 5 | 6 | 0.8 |
| c2 | AI compute ratio, US ÷ China (tracked capacity) | Epoch AI "AI Supercomputers" dataset CSV (https://epoch.ai/data/ai-supercomputers), sum by country | 30 d | score = 8 × log10(ratio), clipped (10× → +8; 1× → 0) | 5 | 6 | 0.8 |
| c3 | China's best node in volume + domestic HBM status | **Judgment** (Claude check): "What is the most advanced process node Chinese fabs produce in volume, and is domestic HBM shipping in volume? Cite SemiAnalysis, TechInsights teardowns, Epoch, company filings." | 30 d | 7nm-class, no HBM → +5; 5nm volume → +2; 5nm + domestic HBM → 0; 3nm or domestic EUV in production → −4 | 3 | 5 | 0.8 |
| c4 | Share of leading-edge (≤3nm-class) wafer capacity located outside Taiwan | **Judgment**: TSMC/Samsung/Intel public statements, TrendForce, Arizona and Kumamoto ramp dates | 60 d | 5% → −3 (lead is hostage); 15% → 0; 30% → +3; 40% → +5 | 2 | 3 | 0.5 |

### Board B — The Taiwan theater (w_all 15)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| t1 | Taiwan board opening count | **Mirror**: number of existing tiles k4–k9 that are not green | each run | 0 → +2; 2 → 0; 3 → −3; 5+ → −6 | 5 | | |
| t2 | Market odds of a PLA blockade or invasion within 12 months | Polymarket Gamma API (the market already used by k12; if none active, nearest "China … Taiwan" market, record slug) | 1 d | 2% → +2; 10% → −2; 20% → −4; 35% → −7 | 3 | | |
| t3 | Taiwan energy endurance: days of LNG safety stock (gas ≈ 40% of power) | **Judgment**: Taiwan Energy Administration monthly statistics, Taipower, press. Record the number and date | 30 d | 11 d → −4; 30 d → −1; 60 d → +2; 180 d → +6 | 3 | | |
| t4 | Taiwan politics: is a leading 2028 contender running on a cross-strait "peace framework" or talks with Beijing? | **Judgment**: TVBS, My-Formosa, TPOF polls; party platforms | 30 d | No contender → +2; a trailing one → 0; a leading one → −4; a government that signs → −8 (and b1 goes red) | 4 | | |

### Board C — Nuclear (w_all 5)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| n1 | Warhead ratio US ÷ China (stockpile) | FAS Nuclear Notebook / SIPRI Yearbook (annual; scrape FAS status page, else judgment) | 90 d | 6× → +4; 3× → +2; 1.5× → 0; parity → −1 | 5 | | |

### Board D — Energy (w_all 10)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| e1 | US net petroleum exports, 4-week average (mb/d; positive = exporter) | EIA API v2, weekly U.S. net imports of crude and petroleum products (sign-flipped) | 7 d | −3 (importer) → −3; 0 → 0; +2 → +3; +4 → +5 | 3 | 8 | 0.5 |
| e2 | China crude import dependence and volume | **Judgment**: GAC monthly customs data via Reuters/OIES; record mb/d and % dependence | 30 d | 75% dependence and ≥11 mb/d → +4 for the US (exposure); 65% → +2; 50% → 0; 40% → −2 | 2 | 4 | 0.5 |
| e3 | Power capacity additions, China ÷ US, trailing 12 months (GW) | US: EIA-860M monthly (https://www.eia.gov/electricity/data/eia860m/). China: NEA monthly statistics via **judgment** check (record GW) | 30 d | 2× → −1; 4× → −3; 6× → −5; 8× → −7 | 3 | 7 | 0.9 |
| e4 | Brent (import-bill pressure on China; price support for US producers) | FRED `DCOILBRENTEU` | 1 d | $55 → −1; $75 → 0; $95 → +1; $120 → +2 | 2 | | |

### Board E — Manufacturing, minerals, intermediates, corporate and labor (w_all 15)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| m1 | China's share of world manufacturing value added | World Bank API `NV.IND.MANF.CD` (CHN, WLD), annual | 90 d | 20% → −2; 30% → −5; 35% → −7 | 3 | 8 | 0.9 |
| m2 | China's share of processing across the US critical-minerals list, with the West's substitution horizon (a position; the embargo event is b6) | **Judgment**: IEA Global Critical Minerals Outlook, USGS; MOFCOM/Reuters for the modifier | 30 d | Share ≥85% with horizon over 5 years → −7; 70% → −5; 50% → −2; under 35% → 0. Modifier −1 if licensing is currently being used to deny US buyers | 3 | 7 | 0.9 |
| m3 | Ex-China substitution build-out: NdPr/magnet output ex-China (t/yr) and US battery+solar manufacturing investment (last 4 quarters) | MP Materials and Lynas quarterly figures via SEC EDGAR full-text search / ASX releases; Clean Investment Monitor data download (https://www.cleaninvestmentmonitor.org/) | 90 d | Magnets ex-China: 1,000 t → −2; 5,000 t → 0; 10,000 t → +2; 25,000 t → +4. Average with CIM manufacturing investment: falling y/y → −2; flat → 0; rising 25%+ → +2 | 2 | 7 | 0.9 |
| m4 | Ships, ports, cranes: China's share of new-build tonnage; allied (Korea/Japan) yards building US-flag hulls | **Judgment**: Clarksons/BRS annual, Hanwha Philly, MASGA | 90 d | China >50% and no allied US program → −6; allied program delivering → −4; China <40% → −2 | 2 | 8 | 0.6 |
| m5 | **Western corporate footprint in China** — MOFCOM "actual use of foreign capital" y/y; AmCham China and EU Chamber survey share planning to expand; Apple's China production share | **Judgment** (monthly MOFCOM figure; annual surveys; record all three) | 30 d | FDI falling >20% y/y and expansion intent at survey lows → +3 (corporates leaving); FDI flat, intent middling → 0; FDI rising and intent up → −3 (corporates deepening) | 2 | 5 | 0.9 |
| m7 | **Manufactured intermediates** — China's average share of global production of lithium-ion cells, solar modules, NdFeB magnets, key pharmaceutical APIs, mature-node (28nm+) chips and small drones, with the West's substitution horizon | **Judgment**: IEA, BNEF, TrendForce, Adamas, FDA/USP | 90 d | Average ≥75% with horizon ≥10 years → −7; 60% → −5; 45% → −2; under 30% → 0 | 3 | 10 | 0.9 |
| m6 | **Industrial capacity to build** — US manufacturing construction spending (12-mo, FRED `TLMFGCONS`) and manufacturing employment trend (FRED `MANEMP`); IFR robot density China ÷ US (annual) | FRED (hard); IFR via judgment annually | 30 d | Build score: spending ≥ $200B and employment rising → +2; spending falling y/y and employment falling → −2. Robot-density ratio: 1× → 0; 1.6× → −1; 2.5× → −2. Tile score = sum, clipped ±4 | 2 | 4 | 0.9 |

### Board F — Finance and the dollar (w_all 10)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| f1 | USD share of allocated reserves | IMF COFER (data.imf.org, quarterly; SDMX or CSV) | 90 d | 70% → +8; 58% → +6; 50% → +4; 40% → 0; 30% → −3 | 3 | 5 | 0.3 |
| f2 | RMB share of global payments | SWIFT RMB Tracker monthly (PDF; parse or **judgment**) | 30 d | 2% → +3; 4% → +2; 8% → 0; 15% → −3 | 2 | 3 | 0.3 |
| f3 | China's US Treasury holdings | Treasury TIC `mfh.txt` (https://ticdata.treasury.gov/Publish/mfh.txt), line "China, Mainland" | 30 d | $1,200B → +2 (dependence on US paper); $750B → 0; $400B → −2; $200B → −3 | 2 | 2 | 0.3 |
| f4 | PBoC gold reserves, 12-month change (tonnes) | World Gold Council central-bank statistics download → SAFE monthly reserves | 30 d | 0 t → 0; +100 t → −1; +250 t → −2 | 1 | | |
| f5 | US federal net interest ÷ defense outlays | FRED `A091RC1Q027SBEA` (interest) and `FDEFX` (defense) | 90 d | 0.6 → +1; 1.0 → 0; 1.3 → −1; 1.6 → −2 | 2 | | |

### Board G — Alliances (the allied core) (w_all 10)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| a1 | Japan defense spending, % GDP | SIPRI milex data (annual xlsx) → MOF budget via judgment | 90 d | 1.0% → 0; 1.6% → +2; 2.0% → +3; 2.5% → +4 | 3 | | |
| a2 | US tariff posture toward allied supply chains (effective tariff rate on Japan, Korea, EU, Taiwan; Section 232 carve-outs) | **Judgment**: USTR, Federal Register, Yale Budget Lab effective-rate tracker | 30 d | Under 5% → +3; ~15% with carve-outs → 0; 25%+ or no carve-outs → −3 | 3 | 5 | 0.9 |
| a3 | Russia–China bond: Power of Siberia 2 status, Russian crude share of China's imports, any US–Russia détente that pulls Moscow | **Judgment** | 60 d | PoS-2 signed and building, no détente → −3; stalled → −1; détente with movement → +2 | 2 | | |
| a4 | Hedging signals from the core allies: Japan/Korea/Philippines/Australia official statements or basing decisions that discount the US guarantee | **Judgment** | 60 d | None → +2; one ally hedging → −1; two → −3; Japan → −5 | 2 | | |

### Board H — Swing suppliers and the South (w_all 8; w_sc 12; u 0.8)

Each actor gets two sub-scores on −5…+5, **security** and **trade**, from the inputs below, then `actor_score = (security + trade) / 2 × 2` (so the actor sits on −10…+10 like everything else). The board score is the supply-weighted mean of actor scores. Inputs per actor:

| Input | Source | Mapping |
|---|---|---|
| Trade share: (exports+imports with US − with China) ÷ total trade | UN Comtrade API (annual; free key) → World Bank WITS | +30 pts → +4; 0 → 0; −30 pts → −4 (trade track) |
| Arms imports, 5-yr: share from US + allies minus share from China + Russia | SIPRI Arms Transfers Database (annual download) | +80 pts → +5; 0 → 0; −80 pts → −5 (security track) |
| UN General Assembly ideal-point distance to the US vs to China | Bailey–Strezhnev–Voeten dataset (Harvard Dataverse, annual) | closer to US by 1.0 → +2; equidistant → 0; closer to China by 1.0 → −2 (security track, half weight) |
| Recent alignment moves (last 12 months): basing, pacts, BRI/BRICS membership, US agreements, settlement currency, chip-export compliance | **Judgment**, 60 d | −3…+3 added to whichever track the move belongs to; evidence line required |

| Actor | Supply weight | What it supplies (why it's on the board) | Seed (security / trade → actor) |
|---|---|---|---|
| India | 3 | Assembly, pharma, software, the only counterweight of scale | +2 / 0 → +2 |
| Saudi Arabia + UAE | 3 | Energy, Gulf finance, Hormuz hosts | +4 / −2 → +2 |
| Indonesia + Vietnam + Malaysia | 3 | Assembly, nickel, Malacca hosts | +1 / −3 → −2 |
| Brazil | 2 | Soy, iron ore, BRICS host | 0 / −3 → −3 |
| Argentina | 1 | Lithium, beef, grains; US swap line | +2 / +1 → +3 |
| Chile + Peru | 1 | Copper, lithium | +1 / −3 → −2 |
| Turkey | 1 | NATO member, drones, Bosporus | +1 / −1 → 0 |
| Pakistan | 1 | China's corridor, Saudi pact | −4 / −3 → −7 |
| Central Asia (Kazakhstan, Uzbekistan) | 1 | Land routes, uranium, oil | −2 / −3 → −5 |
| Nigeria + DRC + South Africa | 2 | Oil, cobalt (Chinese-owned mines), platinum, BRICS | 0 / −3 → −3 |

Plus two board-level indicators:

| id | Indicator | Source | Cadence | Anchors | w (within board) |
|---|---|---|---|---|---|
| g1 | WAICO vs Pax Silica membership (count and combined GDP) | **Judgment** | 60 d | Ratio of member counts China ÷ US: 1 → 0; 1.5 → −2; 2.5 → −4 | 2 |
| g3 | US offers to the South: aid, trade preferences, DFC/MCC financing trend | **Judgment** | 90 d | Expanding → +2; flat → 0; dismantled → −2 | 1 |

Board H score = (Σ supply_weight × actor_score + 2 × g1 + 1 × g3) ÷ (Σ supply_weight + 3). With the seeds above it comes to about −1.2.

### Board I — Demographics and talent (w_all 10)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| d1 | Chinese nationals on active US student visas | SEVIS by the Numbers data download (DHS) | 90 d | 350k → +4; 275k → +2; 200k → 0; 120k → −2 | 3 | | |
| d2 | US net international migration, last calendar year | Census/CBO annual | 180 d | 2.5M → +4; 1.2M → +2; 0.5M → 0; ≤0 → −3 | 3 | | |
| d3 | China births (millions) and working-age population change | NBS annual release (January) via judgment or stats.gov.cn | 180 d | Births 12M → 0; 9M → +2; 7M → +4 (US-favoring) | 3 | | |
| d4 | Share of top-tier AI researchers working in the US vs China | MacroPolo Global AI Talent Tracker (periodic) via judgment | 180 d | US 55%+ → +3; 45% → +1; 35% → −1 | 1 | | |

### Board J — Chokepoint leverage held by the US (w_all 5)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| k1 | US export-control actions: BIS Federal Register documents mentioning China/Entity List, trailing 180 days (activity; not in the supply-chain readings) | Federal Register API `documents.json?conditions[agencies][]=industry-and-security-bureau&conditions[term]=China` | 7 d | 0 → 0; 5 → +1; 15 → +2; 30+ → +3 | 2 | | |
| k2 | Allied control of the chokepoints China's seaborne trade depends on (Malacca, Lombok/Sunda, Hormuz, Bab el-Mandeb, Suez, Panama), from geography, allied navies and basing | **Judgment** | 30 d | Baseline +7; +1 if an active interdiction regime is demonstrating the capability; −2 for each new Chinese escort or basing capability on those routes (Ream, Gwadar, Djibouti class); cap +8, floor +2 | 3 | 15 | 0.2 |

### Board K — Domestic health and institutions (w_all 8)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| h1 | US: federal debt ÷ GDP and 10-year yield (the pressure) | FRED `GFDEGDQ188S`, `DGS10` | 30 d | Debt 90% & 10y <4% → +1; 100% & 4–5% → 0; 110% or 10y >5% → −2 | 2 | | |
| h2 | China: youth unemployment, CPI (deflation), 70-city new-home prices y/y | FRED `CHNCPIALLMINMEI` + NBS via judgment | 30 d | Deflation & falling prices & youth >17% → +2; mixed → 0; recovery → −1 | 2 | | |
| h3 | Leadership risk: US polarization/shutdown status; China succession (any designated successor, Xi's health) | **Judgment** | 90 d | Default 0; US shutdown or constitutional crisis → −1; visible Chinese succession crisis → +2 | 1 | | |
| h4 | **Fiscal-dominance step** (the response): which step of the Fiscal board's staircase the Fed is on — 0 none; 1 reserve purchases outgrow reserves (s1); 2 a crisis purchase that outlasts the crisis (s2); 3 political pressure to hold yields down (s3); 4 a stated ceiling (s4) | **Mirror** of the existing Fiscal board's gate state, each run. If the Fiscal board also carries a "pressure" count (p1–p3 red), add 0.5 to the step for two or more red | each run | Step 0 → +1; 1 → 0; 2 → −1; 3 → −2.5; 4 → −4 | 3 | | |

Board K's `why` line: "Beijing said in 2021 that time is on its side. This board measures the US institutions — an independent Fed, a deep Treasury market, a solvent budget — that decide whether that is true."

### Food (supply-chain readings only)

| id | Indicator | Source | Cadence | Anchors | w_all | w_sc | u |
|---|---|---|---|---|---|---|---|
| s1 | China's soybean imports and US share | USDA FAS PSD + GAC via judgment | 90 d | US share 30% → +3; 20% → +2; 10% → +1; <5% → 0 (exposure moved to Brazil, sea exposure remains → floor +1) | | 5 | 0.4 |

**Derived lines (not indicators):**
- **Momentum**: each reading vs. 30, 90, 365 days ago from `balance_history.json`.
- **Substitution velocity**: "China exiting Western chokepoints: {365-day score change of c3, c4}; West exiting Chinese chokepoints: {365-day change of m3, m5}". Shown under the supply-chain dials with an arrow for whichever is moving faster.

---

## 4. The Decisive blows strip

Tripwire tiles (green/amber/red like the other boards), each with the points it would move the Overall dial when red. These are the events, not the positions.

| id | Tile | Red when | Move |
|---|---|---|---|
| b1 | Taiwan signs | A Taiwanese government agrees to a political framework with Beijing, or a contender running on one wins | −2.0 |
| b2 | Fabs go dark | Leading-edge production in Taiwan halted by blockade, strike or seizure | −2.0 (and freeze the dial with a banner: "war — position undefined") |
| b3 | US fiscal event | Failed Treasury auction, Fed yield cap or purchase program outside a crisis (mirror fiscal board s3/s4 red) | −2.0 |
| b4 | Japan hedges | Official Japanese statement or basing decision discounting the US guarantee | −1.5 |
| b5 | Chinese EUV | Domestic EUV tool in production use, or 3nm-class volume | −1.0 |
| b6 | Full mineral embargo | Chinese denial of rare earths/magnets/battery materials to US buyers as policy | −1.0 |
| b7 | Arizona N2 | TSMC N2 or better in volume in Arizona, or a third fab tool-in | +1.0 |
| b8 | Western magnets | Ex-China NdFeB capacity ≥ 10,000 t/yr announced and funded | +0.5 |
| b9 | Russia detached | A Russia–US arrangement that visibly pulls Moscow from Beijing (energy, UN votes, PoS-2 shelved) | +1.5 |
| b10 | Grid built | US data-center interconnection backlog falling and 12-month capacity additions ≥ 60 GW | +1.0 |
| b11 | Malacca regime | US-allied inspection or quarantine regime at Malacca/Lombok | +1.0 (and amber banner: escalation) |
| b12 | Any US–China shots fired | Direct kinetic exchange | Freeze the dial, red banner |
| b13 | India chooses | India signs a US trade-and-security framework with chip-export compliance (+1.0) — or joins a China-led settlement/payments bloc at scale (−1.0) | ±1.0 |
| b14 | Petro-yuan | Saudi Arabia or the UAE settling ≥ 20% of oil sales in yuan | −1.0 |

Each blow tile is a judgment check (30-day cadence, or triggered immediately by the engine's existing daily news check if that exists) with `evidence` and `source` like other tiles. The "move" numbers are estimates, labelled as such on the page — the dial is computed from indicators; blows do not add points. When a blow goes red, the page shows "Decisive blow: {name}. Expected effect {move}. Indicators will catch up as data arrives."

---

## 5. Page layout (the Balance tab)

Top to bottom, phone-width first:

1. **Overall dial.** A horizontal track −10…+10, center tick at 0, labels "China" left, "US" right. A solid marker at the reading, a translucent band for the uncertainty range, two ghost markers labelled "2016" (+3) and "2021" (+1) — seeds, tooltip says so. Under it: the number to one decimal, the band, and the 30/90/365-day deltas with arrows.
2. **Two sub-dials** side by side (stack on phone): "Supply chains — peace" and "Supply chains — war", same style, with one line under each: *peace* — "levers usable without a war, weighted by usability"; *war* — "all levers". Then the substitution-velocity line.
3. **Since last run** — same component as the other boards.
4. **Boards strip.** Eleven rows (A–K): board name, a mini-track with marker, the board score, a 90-day arrow, and the single `why` line from config. Tap a row to expand its indicators: value, unit, as-of date, score, weight, stale badge, source link, and for judgment tiles the evidence line. Board H expands to the actor table: each actor with its two tracks drawn as two small markers on one mini-track (security ■, trade ●), its supply weight, and the last judgment evidence line.
5. **Decisive blows** — a tile grid in the existing tripwire style, each showing name, status, the "move" number, one-line reading, source and checked date.
6. **Method** (collapsed): the weight table and the `u` values from config, the decay rule, and this sentence: "Scores are anchored judgments on public data. The band shows how much rests on judgments that have not been re-checked recently."
7. **History**: a 365-day sparkline of the three readings using the site's existing sparkline helper.

Tab label: **Balance**. Order: Plumbing, Market, AI cycle, Fiscal, Taiwan, **Balance**, Log.

---

## 6. Seed values (first run)

Write these into `balance.json` before the first live fetch so the page is never empty, with `asof` = 2026-12-05 and `seed: true`. Live fetches overwrite them tile by tile.

| id | value | score | | id | value | score |
|---|---|---|---|---|---|---|
| c1 | +21 pts (BenchLM composite, 2026-12-04) | +8 | | f1 | 58% | +6 |
| c2 | ~5× (Epoch, 75% vs 14%) | +5.6 | | f2 | ~4% | +2 |
| c3 | 7nm volume, no domestic HBM | +5 | | f3 | ~$750B | 0 |
| c4 | ~5% | −3 | | f4 | +150 t | −1.5 |
| t1 | mirror | (compute) | | f5 | ~1.1 | −0.3 |
| t2 | (fetch; else 8%) | −1.3 | | a1 | 1.8% | +2.7 |
| t3 | 11 days | −4 | | a2 | ~15% with carve-outs | 0 |
| t4 | no leading peace-framework contender | +2 | | a3 | PoS-2 moving, no détente | −3 |
| n1 | ~3,700 ÷ ~650 ≈ 5.7× | +3.9 | | a4 | none | +2 |
| e1 | ~+2.5 mb/d | +3.5 | | H actors | per §3H table | board ≈ −1.2 |
| e2 | ~72%, 11.6 mb/d (2025) | +3.4 | | g1 | 37 ÷ 24 ≈ 1.5 | −2 |
| e3 | ~6× | −5 | | g3 | dismantled | −2 |
| e4 | ~$93 | +0.9 | | d1 | ~275k | +2 |
| m1 | ~31% | −5.4 | | d2 | ~1.5M | +2.5 |
| m2 | ~90% processing share; 5–15-year horizon; licensing in force, no documented denials | −7 | | d3 | ~9M | +2 |
| m3 | ex-China magnets ~2,000 t; CIM flat | −1 | | d4 | ~55% | +3 |
| m4 | China >50%, allied program starting | −5 | | k1 | ~20 | +2.3 |
| m7 | ~78% average share | −6 | | | | |
| m5 | MOFCOM FDI down ~25% y/y; AmCham expansion intent at lows; Apple ~80% China | +2 | | k2 | baseline +7; Hormuz and Caribbean interdiction active (+1) | +8 |
| m6 | TLMFGCONS ~$210B and falling y/y; MANEMP flat; robot density ~1.6× | −1 | | h1 | ~100%, 4.2% | 0 |
| | | | | h2 | mixed | 0 |
| | | | | h3 | default | 0 |
| | | | | h4 | mirror — seed from the Fiscal board's current step at first run; do not hard-code | (compute) |
| | | | | s1 | US share ~15% | +1.5 |

**Basis of the seeds — read this before trusting any of them.**

Fetched from a dated source during the session that wrote this brief (fact, with URL to record in `source_url`): c1 (BenchLM, 2026-12-04), c2 and c3 (Epoch AI, Sept 2026), e2 volume (OIES, Nov 2026), e3 (BloombergNEF via Al Jazeera, May 2026), e4 (Brent, late Nov 2026), g1 (Newsweek, Oct 2026), d4 (MacroPolo via Al Jazeera), k2 (CBS/Wikipedia, Nov 2026), a4 and t4 (AEI, 20 Nov 2026), m4 share (Lowy/Clarksons, 2025).

Estimates from memory, not verified in that session — treat as placeholders: m7, c4, t2, t3, n1, e1, e2 dependence %, m1, m2, m3, m5, m6, f1 (likely ~56–57%, not 58%), f2, f3, f4, f5, a1, a2, a3, g3, d1, d2, d3, k1, h1, h2, s1, and every swing-actor sub-score in §3H.

**The unverified rule.** Every seed carries a `basis` field: `fetched` or `estimate`. An `estimate` tile shows an **Unverified** badge and counts at half weight until a fetch or a Claude check replaces it with a sourced value and date; the band widens accordingly. The first run must attempt every fetch and every judgment check regardless of cadence, so that the public page's first day carries as few estimates as possible. Print, in the PR body, the list of tiles still `estimate` after the first run.

Seed history rows: `2016-01-01 overall +3.0`, `2021-01-01 overall +1.0` (both `seed: true`, `basis: judgment`, sub-dials null, shown only as ghost markers labelled "judgment seed"), and the computed 2026-12-05 row.

**Check (v4.1):** with these seeds the Overall reading should land between +0.5 and +1.3, Supply chains — peace between −1.2 and −0.4, Supply chains — war between +0.2 and +0.9; Board H between −1.6 and −0.8. If a reading falls outside its range, print the per-indicator contributions and report it; do not tune anchors or weights to hit it — the table's answer stands and the range is changed.

---

## 7. Judgment tiles — the Claude check

Reuse the existing web-check function. Prompt template per tile:

> You are updating one indicator on a US–China balance scale. Indicator: {name}. Question: {question}. Previous value: {value} as of {asof}, score {score}. Mapping anchors: {anchors}. Search for the latest primary data (official statistics, company filings, named trackers) and reputable reporting. Return JSON: `{"value": <number or short phrase>, "unit": "", "asof": "YYYY-MM-DD", "score": <−10..10 using the anchors>, "evidence": "<one sentence with the figure and its source>", "source_url": "<url>", "changed": true|false}`. Keep the previous value and score unless you found evidence dated after {asof} that changes it. Do not round toward a narrative; use the anchors literally.

For swing actors, the "recent alignment moves" prompt returns `{"security_adj": −3..3, "trade_adj": −3..3, "evidence": "...", "source_url": "...", "asof": "..."}` and must name the move (a pact, a purchase, a membership, a settlement arrangement), not a mood.

Reject responses whose `score` is outside the anchors' range for the stated value (recompute from `value` where numeric). Log every judgment call in the Log tab with its evidence sentence.

---

## 8. Acceptance tests

1. Fresh clone, `python tripwires.py` completes with all existing boards unchanged (diff `docs/index.html` sections for the other tabs: identical except the shared tab strip).
2. `docs/balance.json` has every indicator in §3, each with value, score, weight, asof, source_url, stale flag; ten swing actors with two tracks each; readings and bands present; 14 blow tiles present.
3. Seed readings within the ranges in §6; Board H seed between −1.6 and −0.8; `h4` shows the same step the Fiscal tab shows, and changing the Fiscal board's step in a test moves `h4` and Board K on the next run.
4. Kill network for `epoch.ai`, `fred.stlouisfed.org` and `comtradeapi.un.org` in a test run: the run completes, those tiles show `stale: true` with the error in `note`, readings still computed.
5. Set a judgment tile's `asof` to 200 days ago: its effective weight is a quarter, the band widens, the tile shows a stale badge.
6. Force `b1` red in a test: alert fires, Log entry written, banner shows "Decisive blow".
7. Move `c1` by 25 points in a test: Overall shifts, changelog entry "Balance: Overall +0.4 (c1 frontier gap)". Move India's security track by +3: changelog entry "Balance: India security +3 (…)".
8. Page renders at 390px wide with no horizontal scroll; dials legible; expansion rows work including the actor table; dark mode matches the other tabs.
9. Tab order as specified; `#balance` deep link works; Standing Orders remains off the public site.
10. README gains a Balance section: what the three readings mean, the decay rule, the unverified rule, how to change a weight, anchor, `u` value or supply weight, and that those values are judgments recorded in config.
11. After the first run, every tile shows either a source URL with a date or an Unverified badge; no tile shows neither. The Method section lists every judgment parameter with its current value.

Commit on a branch, open a PR titled "Add Balance tab (US–China sliding scale)", and in the PR body paste the first-run readings, the swing-actor table, and the ten test results.
