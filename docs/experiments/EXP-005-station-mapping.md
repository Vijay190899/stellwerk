# EXP-005: Can every DB station be mapped to a gtfs.de station, and are the mappings right?

- **Date:** 2026-12-30 (pre-registered and run) · **Stage:** 2 · **Status:** done: **not accepted** under the pre-registered rule; follow-up per amendment 1 below
- **Results:** [`results/EXP-005.json`](../../results/EXP-005.json) (git `9bdc674`, map `sha256:fd072250…`); follow-up: [`results/EXP-005-FOLLOWUP-2026-12-18.json`](../../results/EXP-005-FOLLOWUP-2026-12-18.json) · **MLflow:** experiment `stellwerk-EXP-005`
- **Reproduce:** `uv run stellwerk backfill-raw --days 2026-12-17 2026-12-18`, `uv run stellwerk parse-raw --day 2026-12-17` (and `2026-12-18`), then `uv run stellwerk exp005` and `uv run stellwerk exp005-followup`; inputs are the 2026-11 history (`make data`), the dataset `data/work/snapshots-2026-11.parquet` (`make dataset`) and the static feeds in `data/raw/gtfs_static`

> **Pre-registration.** Everything above "Results" was committed and pushed before the precision check of EXP-005 was run. After the run only the sections from "Results" on are filled in; any later change above them is marked as an amendment with its date.

## Question

The model is trained on DB's history, where a station is an EVA number (`8000207`, Köln Hbf). It will be served from gtfs.de, where a station is an opaque parent `stop_id` (`cr0j`, Aachen Hbf) with one child per platform. Every station feature and the `station` categorical need the same identity in both ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md), decision 1).

1. How much of the history's traffic happens at EVA stations that can be mapped to a gtfs.de parent station, overall and at the busiest stations?
2. How often is a mapping right, for each mapping method, judged by a check that the methods never see?
3. Which stations stay unmapped, worst first by traffic?

## Hypothesis

Names and coordinates map almost all of the traffic: at least 95 % of 2026-11 stops and all 20 hubs. Exact names fail mostly on spelling variants ("Frankfurt(Main)Hbf" against "Frankfurt (Main) Hbf", "Aachen, Hbf"), which normalisation fixes, and coordinates fail where a station has several GTFS parents close together. Both methods are right well above 95 % of the time. What would change our mind: a method below 95 % precision, or a hub that cannot be mapped.

## Design

**Stations to map.** Every EVA number in piebro's `monthly_processed_data` for 2026-11 (5,271 stations), weighted by its planned stops in that month. Hub tiers by that volume:

| Tier | Stations |
|---|---|
| 1 | the 20 hubs of the evaluation protocol ([DATASET-2026-11](../../results/DATASET-2026-11.json), `hubs`) |
| 2 | the other stations among the 200 with most planned stops |
| 3 | ranks 201–1,000 |
| 4 | the rest |

**Sources, all checked for licence before use** (recorded in the [data card](../DATA_CARD.md) and [NOTICE](../../NOTICE)):

- DB station data (StaDa `station-data/v2/stations`: EVA numbers, names, coordinates) as archived in piebro's raw data on 2026-12-17 (5,416 stations, 5,467 EVA numbers with coordinates). piebro's dataset card and README state CC BY 4.0, Deutsche Bahn, for everything it collects.
- piebro's Timetables station names for the same EVA numbers (CC BY 4.0).
- gtfs.de static feeds `fv_free` and `rv_free`, feed version `latest-free-20261214` (CC BY 4.0, DELFI e.V.): 8,326 parent stations, all served by rail routes.

**Methods.** Each EVA is mapped to at most one GTFS parent station.

| Method | Rule | Confidence |
|---|---|---|
| `name+coord` | the name rule and the coordinate rule pick the same parent | high |
| `name` | the normalised DB name (StaDa name, else the Timetables name) equals the normalised name of exactly one parent or of its child stops; if StaDa has coordinates, the parent lies within 2 km | medium |
| `coord` | the nearest parent to the StaDa coordinates lies within 300 m | medium |
| `reviewed` | an entry in the reviewed exception list (`station_exceptions.csv`), written from names, coordinates and the GTFS stop list only, with a reason per entry; it may also say "no GTFS station" | high |

If the name rule and the coordinate rule pick different parents and no reviewed entry exists, the EVA stays unmapped as a conflict. The exception list covers stations among the 200 busiest that the automatic rules leave unmapped or in conflict, and anything else found while reading names. Normalisation (case, umlauts and ß, punctuation, "Hauptbahnhof"/"Hbf" and similar abbreviations) is part of the method; it and the exception list may be developed on names and coordinates, and are frozen before the check below is run. The map's content digest is recorded in the results file.

**The independent check: do the same trains stop there at the same minutes?** The methods use names and coordinates only. The check uses timetables only. On Thursday 17 December 2026 both of these describe the timetable after the change of 13/14 December:

- DB's plan: piebro's archived `timetables/v1/plan` responses for 2026-12-17, hours 02–23, for all 5,466 stations piebro queries (471 of 120,252 requests failed and are missing);
- the gtfs.de timetable: trips running on that day by `calendar.txt` and `calendar_dates.txt` (including trips of the service day 2026-12-16 that run past midnight).

For an EVA *e*, let *D(e)* be the multiset of its planned event minutes on 17 December between 02:00 and 23:59: the planned departure, or the planned arrival where there is no departure, one per train. Calls by replacement buses and trams (DB category `Bus` or `STR`, any case) are left out, because the gtfs.de rail feeds contain neither. For a GTFS parent *p*, let *G(p)* be the same for all its child stops, from `departure_time` truncated to the minute. The agreement of a mapping is

  *A(e, p) = |D(e) ∩ G(p)| / |D(e)|*,

the share of DB's train calls at *e* that the timetable also has at *p* at the same minute. A wrong mapping to a neighbouring station fails because trains reach a neighbour at other minutes.

- A mapping is **checked** if *|D(e)| ≥ 10*; with fewer calls it is reported as unchecked.
- A checked mapping is **confirmed** if *A ≥ 0.5* and **refuted** otherwise.
- **Precision** of a method = confirmed / checked, with a 95 % Wilson interval (stations are counted, not weighted). Also reported weighted by 2026-11 stops.
- Sensitivity: precision at thresholds 0.3 and 0.7.
- Diagnostic for unmapped stations, reported but never used to change the map within EXP-005: the best-agreeing parent within 5 km and its agreement.

**Coverage.** Share of 2026-11 planned stops at mapped EVA numbers (primary), share of EVA numbers, share of the 923,539 examples of the 2026-11 dataset, and the stop share per hub tier. These are counts over the whole month, not samples, so they carry no interval.

**Unmapped stations.** The 25 unmapped EVA numbers with the most 2026-11 stops, with name, stops per day and reason (no candidate, conflict, name match too far away, no coordinates).

**Decision rule (fixed before the check is run).** The station map is accepted for stage 2 if all three hold:

1. every method with at least 30 checked stations has precision ≥ 95 % with a Wilson lower bound ≥ 90 %;
2. at least 95 % of 2026-11 planned stops are at mapped stations;
3. all 20 hubs are mapped and confirmed.

**Negative result.** If any condition fails, the map is not accepted for serving: the failing method or stations are named, and any repair (more reviewed entries, a stricter rule) is a dated amendment followed by a new check on a different day, never a silent edit.

## Results

The map was frozen and pushed (commit `9bdc674`, content digest `sha256:fd072250…`) before the check ran. Run on an Apple M5 in 3.7 s.

**Methods.** 5,271 EVA numbers: 4,994 mapped by name and coordinates, 157 by coordinates only, 32 by name only, 9 by reviewed entries; 79 unmapped.

**Coverage (2026-11, whole month, no sampling):**

| | Stations | Mapped | Share of stops at mapped stations |
|---|---|---|---|
| Hubs (tier 1) | 20 | 20 | 100 % |
| Other top-200 stations (tier 2) | 184 | 184 | 100 % |
| Ranks 201–1,000 (tier 3) | 796 | 792 | 99.66 % |
| The rest (tier 4) | 4,271 | 4,196 | 98.64 % |
| **All** | **5,271** | **5,192** | **99.30 %** (14,322,009 of 14,423,067 stops) |

Examples of the 2026-11 dataset at mapped stations: 99.17 % of 923,539.

**Precision against the timetable check** (2026-12-17; 511,773 DB calls, 616,506 gtfs.de calls; a mapping is checked with at least 10 DB calls and confirmed at an agreement of at least 0.5; 95 % Wilson intervals):

| Method | Mapped | Checked | Confirmed | Refuted | Precision | 95 % CI | Weighted by stops |
|---|---|---|---|---|---|---|---|
| name+coord | 4,994 | 4,951 | 4,927 | 24 | 99.52 % | [99.28, 99.67] | 99.66 % |
| coord | 157 | 156 | 154 | 2 | 98.72 % | [95.45, 99.65] | 98.28 % |
| name | 32 | 32 | 32 | 0 | 100 % | [89.28, 100] | 100 % |
| reviewed | 9 | 9 | 9 | 0 | 100 % | [70.09, 100] | 100 % |
| **All** | **5,192** | **5,148** | **5,122** | **26** | **99.49 %** | **[99.26, 99.66]** | **99.62 %** |

Sensitivity to the agreement threshold: at 0.3, name+coord 99.62 %, coord 98.72 %; at 0.7, 99.33 % and 98.08 %; name and reviewed stay at 100 %. All 20 hubs are mapped and confirmed.

**Decision rule, condition by condition:**

1. Methods with at least 30 checked stations: name+coord passes, coord passes, **name fails**: 32 of 32 confirmed, but the Wilson lower bound of 32/32 is 89.28 %, under the required 90 %.
2. Stops at mapped stations: 99.30 % ≥ 95 %: passes.
3. All 20 hubs mapped and confirmed: passes.

**Verdict: not accepted under the pre-registered rule.** The failing condition cannot be met by any method with 30 to 34 checked stations, even when all are right: the rule set the bar on the interval without a feasible minimum *n* ([FAIL-023](../failures/FAIL-023-wilson-bound-without-minimum-n.md)). The verdict stands as registered.

**Unmapped stations, worst first** (stops per day in 2026-11): Kassel-Harleshausen 124.7, Vellmar-Osterberg/EKZ 124.0, Kassel-Jungfernkopf 123.9, Kassel-Kirchditmold 123.9 (no candidate); Kirchen 100.1 (name match more than 2 km away); Brachbach 100.0, Lutherstadt Eisleben 87.0, Röblingen am See 86.9, Wissen (Sieg) 84.1, Hennef Im Siegbogen 78.6, Blankenberg (Sieg) 78.4, Eitorf 77.3, Herchen 75.7, Schladern (Sieg) 75.7, Niederschelden 66.6, Siegen-Eiserfeld 66.6, Friedberg (b Augsburg) 65.7, Immenhausen (Hess) 64.8, Espenau-Mönchehof 64.4, Grebenstein 64.3, Hofgeismar-Hümme 64.0, Sieg-Niederschelden Nord 62.9, Freusburg Siedlung 62.8, Mudersbach 62.8, Wolferode 51.0. All but Kirchen have no gtfs.de rail station within 300 m and no matching name.

## Analysis

1. **Where names and coordinates agree (4,994 of 5,192 mapped stations), the mapping is right 99.5 % of the time by the check.** Where only one rule fires, precision is no worse within what the check can resolve: 98.7 % for coordinates (156 checked), 100 % for names (32 checked).
2. **The refutations are timetable disagreements, not wrong stations.** The 25 refuted mappings listed in the results file (of 26) all join stations of the same place name, 15 of them within 1 m and all within 60 m. They cluster on four lines: the RegioTram around Kassel (Vellmar-Obervellmar, Baunatal, Guxhagen, Hofgeismar, Körle, Melsungen), the Murrbahn (Murrhardt, Gaildorf West, Oppenweiler, Sulzbach, Fichtenberg, Fornsbach), the Uelzen–Stendal line (Salzwedel, Hohenwulsch, Fleetmark, Schnega and others) and Nürnberg-Frankenstadion. Read after the check, the two timetables there describe different trains: tram-trains and some operators that DB's plan lists are not in the gtfs.de rail feeds, and some lines run at other minutes. The follow-up results file records, for every refuted mapping, the calls per train category on both sides. The check therefore gives a **lower bound** on precision.
3. **The unmapped traffic is mostly traffic gtfs.de does not have.** The Sieg line around Wissen, Eitorf and Herchen, the RegioTram stops in Kassel and the line through Lutherstadt Eisleben have no rail station within 300 m in the gtfs.de timetable of 14 December; "Kirchen" matches only a station of that name more than 2 km away. The diagnostic found no unmapped station whose best gtfs.de station within 5 km agrees on at least half of its calls (6 evaluated, 0 found).

## Failure slices

The worst slices are lines, not methods: the 26 refuted mappings cluster on four lines (RegioTram Kassel, Murrbahn, Uelzen–Stendal, Nürnberg S-Bahn), and the unmapped stations on three (Sieg line, RegioTram Kassel, Halle–Eisleben). For stage 2 these are the places where live data and the training data describe different trains.

## What this does not show

- That a refuted mapping is wrong: the check cannot tell a wrong station from a correct station whose two timetables disagree.
- That the timetables agree on other days: one check day (amendment 1 adds a second).
- Mappings for stations outside 2026-11's history, or for gtfs.de stations that no EVA maps to: live trains there keep `gtfs:<id>` station identities.
- Anything about stations served only by modes outside the gtfs.de rail feeds (trams, buses); they are not in the GTFS side at all.

## Decision

- The pre-registered verdict is **not accepted**, and it stands.
- The rule's flaw is recorded as FAIL-023, and EXP-006 was amended before it measured anything: a minimum *n* of 35 and an "insufficient evidence" outcome.
- Amendment 1 below decides what is served.

> **Amendment 1 (2026-12-30, decided after EXP-005's result; a forward-looking decision, not a regrade of EXP-005).**
>
> - **Served map.** Live serving uses only the methods whose precision condition was met: name+coord, coord and reviewed. The 32 name-only mappings stay in the map table with `served = false` and are listed in the follow-up results file.
> - **Its cost is measured, not estimated:** the share of 2026-11 stops and dataset examples at stations that are mapped but not served.
> - **A new check day.** As the negative-result clause requires, the check is repeated on 2026-12-18 with the rule unchanged (at least 10 DB calls, agreement at least 0.5, conditions 1–3 for the served methods) and reported next to EXP-005 as a follow-up, not as a replacement.
> - **Name-only mappings** return only under a new pre-registered rule with a feasible *n*, for example a per-station confirmation on several independent check days.

## Follow-up (amendment 1): the served map, checked again on 2026-12-18

[EXP-005-FOLLOWUP-2026-12-18.json](../../results/EXP-005-FOLLOWUP-2026-12-18.json), git `4e20537`, the same map (`sha256:fd072250…`), the rule unchanged; 513,598 DB calls and 618,228 gtfs.de calls on 18 December.

**What withholding the name-only mappings costs** (measured on 2026-11): 32 stations, **0.34 percentage points of planned stops** (served: 98.95 %) and **0.47 points of dataset examples** (served: 98.70 %). All 20 hubs and all other top-200 stations stay served; tier 3 loses 2 stations, tier 4 30.

| Method | Checked | Confirmed | Precision | 95 % CI |
|---|---|---|---|---|
| name+coord | 4,949 | 4,925 | 99.52 % | [99.28, 99.67] |
| coord | 156 | 154 | 98.72 % | [95.45, 99.65] |
| reviewed | 9 | 9 | 100 % | [70.09, 100] |
| **Served, all** | **5,114** | **5,088** | **99.49 %** | **[99.26, 99.65]** |

All 20 hubs are confirmed again. Under the unchanged rule the served map meets all three conditions on the second day. The reviewed entries (9 checked) are below the minimum *n* that FAIL-023 introduces for new rules; by that standard their precision is "insufficient evidence", and they are served on the strength of their written reasons.

The same 26 mappings are refuted on both days. The results file now records their calls by train category on both sides, which shows the disagreement directly: at Vellmar-Obervellmar DB's plan has 34 RB and 140 RegioTram (`RT`) calls, the gtfs.de timetable the 34 RB calls only; at Murrhardt DB's plan has 55 + 14 calls by two operators (`TRI`, `ARV`) and 6 RE, the gtfs.de timetable 20 RE; at Salzwedel both have 38 RE and 2 IC calls, but at different minutes (agreement 0.10); at Nürnberg-Frankenstadion DB's plan has 190 S-Bahn calls, the gtfs.de timetable 13.

This follow-up stands next to EXP-005; it does not change EXP-005's verdict.
