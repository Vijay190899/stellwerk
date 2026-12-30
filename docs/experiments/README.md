# Experiment records

One record per experiment that was actually run, or pre-registered before running (the record then says so). Each states the question, hypothesis, setup (data version, split, seeds, hardware, command), results with 95 % CIs and n, analysis, the worst slices, what it does not show, and the decision taken. Numbers are pasted from `make tables`, which renders them from the committed `results/*.json`. Template: [TEMPLATE.md](TEMPLATE.md).

| EXP | Question | Data | Results | Status |
|---|---|---|---|---|
| [001](EXP-001-how-good-is-db-forecast.md) | How good is Deutsche Bahn's own forecast? | 2026-11, all weeks and test weeks | [EXP-001.json](../../results/EXP-001.json) | done |
| [002](EXP-002-can-a-tabular-model-beat-db.md) | Can a tabular model beat it? | 2026-11, test weeks 22–30 Nov | [EXP-002.json](../../results/EXP-002.json) | done |
| [003](EXP-003-does-the-gain-hold.md) | Does LightGBM's gain over DB hold from September to November? | 2026-09 to 2026-11, nine test weeks, week-level blocked CV | [EXP-003.json](../../results/EXP-003.json), [REPRO](../../results/EXP-003-REPRO.json), [CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json) | done (pre-registered 2026-12-30) |
| [004](EXP-004-without-db-forecast.md) | How much of LightGBM's gain is DB's own information? | as EXP-003 | [EXP-004.json](../../results/EXP-004.json) | done (pre-registered 2026-12-30) |
| [005](EXP-005-station-mapping.md) | Can every DB station be mapped to a gtfs.de station, and are the mappings right? | 2026-11 stations; timetables of 2026-12-17 (follow-up 2026-12-18) | [EXP-005.json](../../results/EXP-005.json), [follow-up](../../results/EXP-005-FOLLOWUP-2026-12-18.json) | done: not accepted under its rule; served map without name-only mappings passed on a second day |
| [006](EXP-006-ride-mapping.md) | Can DB's trains be matched to gtfs.de trips, without train numbers? | 2026-12-17; live overlap 22:57–23:27 | [EXP-006.json](../../results/EXP-006.json) | done: accepted |

Supporting runs that are not experiments but feed them: [INSPECT-2026-11](../../results/INSPECT-2026-11.json) (snapshot semantics), [DATASET-2026-11](../../results/DATASET-2026-11.json) (dataset build), [COLLECTOR-2026-12-17](../../results/COLLECTOR-2026-12-17.json) (first collector run).
