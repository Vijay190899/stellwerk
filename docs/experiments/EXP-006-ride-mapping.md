# EXP-006: Can DB's trains be matched to gtfs.de trips, without train numbers?

- **Date:** 2026-12-30 (pre-registered and run) · **Stage:** 2 · **Status:** done: **accepted** under the pre-registered rule with amendments 1 and 2
- **Results:** [`results/EXP-006.json`](../../results/EXP-006.json) (git `71c68a5`, station map `sha256:fd072250…`)
- **Reproduce:** `uv run stellwerk backfill-raw --days 2026-12-17`, `uv run stellwerk parse-raw --day 2026-12-17`, then `uv run stellwerk exp006`; inputs as for [EXP-005](EXP-005-station-mapping.md) plus the collector archive `data/live/stop_time_updates` (run `20261217T215718Z-efc1113c`)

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

> **Amendment 1 (2026-12-30, before any ride was matched): the replacement key, how it can fail, and how the criterion treats the change.**
>
> - **The key.** (train category, origin station, first planned departure ± 2 min), with the origin station taken through the EXP-005 station map and the pair kept only if each side is the other's nearest candidate. The origin station replaces ADR-0012's train number, which gtfs.de does not publish ([FAIL-020](../failures/FAIL-020-gtfs-has-no-train-numbers.md)). `route_short_name` cannot stand in for it: it is the line (`RE1`, `ICE 23`), shared by every train on the line. No train numbers are assumed anywhere in this design; the stop sequence and planned times at the later stops are the check, not the key.
> - **Expected failure modes, each reported as a count:**
>   1. *No key on DB's side:* the train starts abroad, before 02:00 or at a station whose plan request failed, so its origin stop is not in the data.
>   2. *Station map errors:* an unmapped origin gives no candidate; a wrongly mapped one can give a wrong candidate, which the later-stop check should refute.
>   3. *Category labels that differ between the sources,* mostly private operators (DB's `HLB` with line `RB90` against gtfs.de's `RB90`) and products outside the six categories: no candidate.
>   4. *Two trains of the same category leaving the same station within 2 min,* such as coupled trains that split later or S-Bahn lines that share a trunk: ambiguous, or a wrong pair that the check refutes once the routes part. Coupled portions that stay together over every compared stop cannot be told apart by either key or check; this blind spot is counted as matched pairs that have a second DB ride with the same origin, category, departure (± 2 min) and later stops.
>   5. *Timetables that differ:* DB's plan carries short-term construction timetables that the static feed of 14 December may not, so a train can be missing on one side or leave more than 2 min apart: no candidate.
>   6. *Trains split differently:* one gtfs.de trip for two DB rides (or the reverse) changes the origin of one side: no candidate.
> - **How the pre-registered criterion handles the change.** The change was made before the design was fixed and is part of the pre-registration published on 2026-12-30 (pull request #3); the decision rule above is unchanged and applies to this key as written. Because the key no longer carries a train-level identifier, precision is judged only by the later stops, which is why pairs with fewer than 2 comparable stops are left unchecked rather than counted as confirmed. Failure modes 1, 3, 5 and 6 lower the match rate, not the precision; modes 2 and 4 can lower the precision. A train number from another source (for example a timetable export that fills `trip_short_name`) would be a new key and a new experiment.

> **Amendment 2 (2026-12-30, before any ride was matched): a minimum n for every bound, and "insufficient evidence" below it.**
>
> - **Why.** EXP-005's rule required a Wilson lower bound of at least 90 % without a minimum number of checked stations. For *n* out of *n* the lower bound is *n* / (*n* + 1.96²), which stays below 0.90 until *n* = 35, so a method with fewer checked cases could not pass even when every case was right ([FAIL-023](../failures/FAIL-023-wilson-bound-without-minimum-n.md)).
> - **Rule for EXP-006.** Any condition that uses a Wilson bound, overall or for a slice (a category, the live overlap), is evaluated only if at least **35** pairs are checked (confirmed + refuted). Below 35 its outcome is **insufficient evidence**: neither pass nor fail, reported with its counts.
> - **Effect on the decision.** Part A decides only if its precision condition has at least 35 checked pairs; otherwise the decision is "insufficient evidence". Part B's sanity condition, which already applied only from 30 checked live pairs, now applies from 35; below that Part B is "insufficient evidence" and does not block Part A. Slices by category are descriptive and carry the same label when below 35.
> - Thresholds (95 % precision, 90 % lower bound, 80 % matched) are unchanged.

## Results

Run on an Apple M5 in 3.6 s; the station map is EXP-005's (all mapped stations, as registered; 94 keyed rides start at one of the 32 stations amendment 1 of EXP-005 withholds from serving).

**What the sources offer** (recorded in the results file): `trips.txt` of both feeds has exactly `route_id`, `service_id`, `trip_id`; the realtime trip descriptor sets `trip_id`, `start_date` and `schedule_relationship`. No train number anywhere ([FAIL-020](../failures/FAIL-020-gtfs-has-no-train-numbers.md)).

### Part A: the whole day (17 December 2026, 02:00–24:00)

40,204 DB rides (without replacement buses and trams); 42,884 gtfs.de trips start in the window.

| Outcome | Rides | Share of all |
|---|---|---|
| Matched | 32,016 | 79.6 % |
| Ambiguous (a tie) | 3,365 | 8.4 % |
| No candidate | 715 | 1.8 % |
| No key: origin not in DB's plan (starts abroad, before 02:00 or at a failed request) | 3,891 | 9.7 % |
| No key: origin station unmapped | 217 | 0.5 % |

**Matched share of keyed rides: 88.7 %** (32,016 of 36,096).

**Check of the matched pairs on their later stops:** 29,950 confirmed, 11 refuted, 34 unclear, 2,021 unchecked (fewer than 2 comparable stops). **Precision 99.96 %, 95 % Wilson interval [99.93, 99.98]**, 29,961 checked.

| Category | Keyed | Matched | Matched share | Checked | Precision | 95 % CI |
|---|---|---|---|---|---|---|
| ICE | 563 | 542 | 96.3 % | 521 | 98.85 % | [97.51, 99.47] |
| S | 14,098 | 12,914 | 91.6 % | 12,405 | 100 % | [99.97, 100] |
| RB | 13,680 | 12,209 | 89.3 % | 11,197 | 100 % | [99.97, 100] |
| EC | 55 | 48 | 87.3 % | 35 | 100 % | [90.11, 100] |
| IC | 141 | 117 | 83.0 % | 110 | 100 % | [96.63, 100] |
| RE | 7,034 | 5,789 | 82.3 % | 5,594 | 99.91 % | [99.79, 99.96] |
| other | 525 | 397 | 75.6 % | 99 | 100 % | [96.26, 100] |

Every category has at least 35 checked pairs, so none is "insufficient evidence".

**Where the ambiguity comes from** (descriptive, added after the first run): in 3,305 of the 3,365 ambiguous rides, two or more gtfs.de trips leave the same station in the same category at the same minute. The timetable of the day has 2,131 such pairs of gtfs.de trips and DB's plan 1,680 such pairs of rides. The pairs read by hand have different numbers of stops from the same start, as trains that run coupled and split later do when each portion is published as its own trip; the results file does not classify every pair. The mutual-nearest rule leaves them unmatched rather than guessing; the blind-spot count (a matched ride with a coupled twin that shares its later stops) is 0.

### Part B: the live overlap (22:57–23:27 on 17 December)

- **Archived trains:** 6,091 (`trip_id`, service day) pairs; 1,532 are not evaluable (first departure before 02:00 or on 18 December, outside DB's plan window); of the 4,559 evaluable, **3,778 are matched (82.9 %; 80.3 % of their archived rows)**.
- **DB's trains running then** (a planned call between 22:57 and 23:27): 1,842, of which **1,497 (81.3 %) are matched to a trip that appears in the archive**.
- **Check:** 3,545 confirmed, 0 refuted, 233 unchecked: **precision 100 %, [99.89, 100]**, 3,545 checked.
- **Reported times, descriptive:** for 6,287 calls of matched trains planned in the 30 minutes, DB's changed times from the snapshot fetched at 01:31–01:37 and the last archived gtfs.de time give 11,204 arrival or departure comparisons: median absolute difference 0 min, **89.1 % within ±1 min**.

### Decision rule

- Part A: precision 99.96 % ≥ 95 %, lower bound 99.93 % ≥ 90 %, 29,961 checked ≥ 35, matched 88.7 % ≥ 80 %: **pass**.
- Part B: 3,545 checked ≥ 35, precision 100 % ≥ 95 %: **pass** (no contradiction).
- **Verdict: accepted.**

## Analysis

1. **Without train numbers, the origin and the minute identify a train almost always.** When the key finds exactly one partner, the later stops agree in 99.96 % of checked pairs. The 11 refuted pairs are 6 ICE and 5 RE.
2. **The cost of the missing train number is ambiguity, not error.** About one keyed ride in eleven is left unmatched because two trains of the same category leave the same station at the same minute, apparently mostly portions of coupled trains. Resolving them needs information the key does not use, such as the later stops, at the price of an independent check.
3. **About a tenth of DB's rides have no key at all.** Their first stop is not in DB's plan for the day: trains from abroad, trains that started before 02:00 and stations whose plan request failed. Live serving sees these trains, so a live key needs the origin from the static timetable, not from DB's plan.
4. **DB and gtfs.de report nearly the same times for the same train.** For matched trains in the 30 minutes, 89 % of reported arrival and departure times agree within a minute, median difference 0, which suggests that gtfs.de's realtime for these trains comes from the same source as DB's. The other 11 % differ by more; with one evening and one DB snapshot two hours later, this is not separated into rounding, late updates and genuine disagreement.

## Failure slices

- **RE (82.3 % matched) and "other" (75.6 %)** match least often; private operators' category labels differ between the sources (DB's operator brands against gtfs.de's line names; EXP-005's follow-up lists, for example, `NX` calls that gtfs.de carries as `RE`), which turns a correct partner into "no candidate".
- **ICE** has the lowest precision (98.85 %, 6 refuted of 521): long-distance trains are where two timetables of the same train are most likely to differ in a later stop.

## What this does not show

- **Live matching in general.** Part B is one 30-minute window on one evening with one DB snapshot two hours later. The full evaluation waits for the collector to run on a server.
- **Matching on other days.** Part A is one Thursday of the timetable that started on 14 December.
- **Train numbers.** gtfs.de publishes none, so no match was checked against a train number.
- **Coupled trains.** They are left unmatched; this experiment does not say which portion is which.
- **Trains without a key.** Trains that start abroad or before 02:00 are counted, not matched.

## Decision

Ride matching on (category, origin station, first departure ± 2 min) is accepted for stage 2: live predictions can be joined to DB's forecasts and to the history through it, with about 99.96 % precision on matched trains and about 89 % of keyed trains matched. Two follow-ups, both new experiments rather than changes to this one: keys for trains whose origin is outside DB's plan, and a pre-registered rule for coupled portions.
