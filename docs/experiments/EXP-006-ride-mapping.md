# EXP-006: Can DB's trains be matched to gtfs.de trips, without train numbers?

- **Date:** 2026-12-30 (pre-registered) · **Stage:** 2 · **Status:** pre-registered, not yet run
- **Results:** `results/EXP-006.json` once run
- **Reproduce:** the exact commands are added here after the run

> **Pre-registration.** Everything above "Results" was committed and pushed before EXP-006 was run. After the run only the sections from "Results" on are filled in; any later change above them is marked as an amendment with its date.

> **How small this evaluation is.** The only time for which both DB's history and our own GTFS-RT archive exist is the first local collector run: 30 minutes on one evening, 22:57–23:27 on Thursday 17 December 2026, about 6,000 gtfs.de trips. DB's side for that evening comes from piebro's raw archive, which holds DB's timetable for the day and three snapshots of DB's changes (none during the 30 minutes; the nearest is two hours later). The timetable-level part below covers the whole day but says nothing about live data. The full evaluation waits for the collector to run on a server.

## Question

To score our live predictions against DB's, and to train on history while serving on gtfs.de, a DB ride (one train on one day) and a gtfs.de trip (`trip_id` on a service day) must be recognised as the same train ([ADR-0012](../adr/0012-train-serve-skew-and-station-mapping.md), decision 2).

1. What share of DB's rides on 17 December 2026 can be matched to exactly one gtfs.de trip, and how often is a match right?
2. On the 30-minute overlap: what share of the trains in our live archive can be matched to a DB ride, and what share of DB's trains running then?
3. Descriptive: for matched trains, do DB and gtfs.de report the same times?

## What changed from ADR-0012 before the design was fixed

ADR-0012 proposed the key (train category, train number, service date, first planned departure ± 2 min). The free gtfs.de feeds have no train numbers: `trips.txt` has only `route_id`, `service_id` and `trip_id`, and the GTFS-RT trip descriptor only `trip_id` and `start_date` ([FAIL-020](../failures/FAIL-020-gtfs-has-no-train-numbers.md)). The origin station takes the place of the train number.

## Hypothesis

At least 80 % of DB's rides that start in Germany are matched, with precision above 95 %: two trains of the same category rarely leave the same station within two minutes of each other. Misses concentrate on trains that start abroad, on private operators whose category labels differ between the sources, and on stations without a mapping. What would change our mind: precision below 95 %, or fewer than 80 % matched.

## Design

**DB rides.** From piebro's archived `timetables/v1/plan` responses for 2026-12-17 (hours 02–23, all 5,466 stations piebro queries; 471 of 120,252 requests failed). A ride is a DB stop id without its stop index. Its key needs the stop with index 1 (the origin):

- origin station: the EVA of that stop, mapped to a GTFS parent station with the EXP-005 station map;
- first departure: its planned departure (local time, minute);
- category: `stellwerk.categories` of DB's category label, falling back to the line as in the history ([FAIL-014](../failures/FAIL-014-operator-brand-as-train-type.md)).

Rides whose origin stop is not in the data (trains starting abroad, before 02:00, or at a station whose request failed) or whose origin is unmapped have no key and are counted as such. Replacement buses and trams (DB category `Bus` or `STR`) are left out.

**gtfs.de trips.** Trips of the static feeds `fv_free` and `rv_free` (version `latest-free-20261214`) running on service day 2026-12-16 or 2026-12-17 whose first departure falls on 17 December between 02:00 and 23:59. Key: parent station of the first stop, its departure time (local, truncated to the minute), category of `route_short_name`.

**Matching.** A DB ride and a trip are candidates if category and origin station are equal and the first departures differ by at most 2 min. Each ride takes its nearest candidate in time, each trip its nearest ride, and a pair is matched only if each is the other's choice. A tie in time is ambiguous and stays unmatched.

**Independent check: do the later stops agree?** The key uses only the origin. The check uses the other stops: a DB stop with index > 1 at a mapped station *agrees* if the trip calls at that parent station with a planned arrival or departure within ±1 min of DB's planned arrival or departure there. For a matched pair with at least 2 comparable stops:

- **confirmed** if at least 80 % of them agree;
- **refuted** if fewer than 50 % agree;
- **unclear** otherwise (reported).

**Precision** = confirmed / (confirmed + refuted), with a 95 % Wilson interval. Pairs with fewer than 2 comparable stops are reported as unchecked. The check depends on the station map; EXP-005 measures that map's errors separately.

**Part A: the whole day (timetable level).** Share of DB rides with a key, share matched, share ambiguous, share without candidate; precision; all by category.

**Part B: the live overlap.**

- Live trains: the (`trip_id`, `start_date`) pairs in the archive of run `20261217T215718Z-efc1113c`. Share matched to a DB ride, also weighted by archived rows. Trains whose first departure lies outside DB's window (before 02:00 on 17 December, or on 18 December) are counted separately as not evaluable.
- DB trains running then: DB rides with a planned call between 22:57 and 23:27 local time. Share matched to a trip that appears in the archive.
- Precision of the matched live pairs, as above.
- Descriptive, no decision attached: DB's changed times (`ct`) from piebro's `fchg` snapshot fetched at 01:31–01:37 local on 18 December, against the last archived gtfs.de time for the same call, for calls planned within the 30 minutes that both report. Median absolute difference and share within ±1 min.

**Decision rule (fixed before the run).** Ride matching is accepted for stage 2 (joining live predictions to DB's forecasts, and later live training data to history) if, in Part A, precision ≥ 95 % with a Wilson lower bound ≥ 90 % and at least 80 % of keyed rides are matched, and Part B shows no contradiction: if at least 30 live pairs are checked, their precision is also ≥ 95 %. Part B is a sanity check on one evening, not the evaluation of live matching; that waits for the server run.

**Negative result.** If a condition fails, the matching is not used for stage 2; the misses and refuted pairs are analysed by category and origin, and a revised key is a new pre-registered experiment.

## Results

Not yet run.

## Analysis

## Failure slices

## What this does not show

## Decision
