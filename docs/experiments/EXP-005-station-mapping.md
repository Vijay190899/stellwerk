# EXP-005: Can every DB station be mapped to a gtfs.de station, and are the mappings right?

- **Date:** 2026-12-30 (pre-registered) · **Stage:** 2 · **Status:** pre-registered, not yet run
- **Results:** `results/EXP-005.json` once run
- **Reproduce:** the exact commands are added here after the run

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

Not yet run.

## Analysis

## Failure slices

## What this does not show

## Decision
