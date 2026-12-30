# Risk register

Likelihood and impact: low, medium, high. Owner: the author, unless stated.

| # | Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|---|
| R1 | The collector is not running 24/7 yet, so live archive days are lost | high | high | Deploy on a VPS with the systemd unit this week; alert on poll gaps | Open: not deployed |
| R2 | Labels are DB-reported times; some are frozen forecasts, flattering DB at short horizons | high | high | Observed-label rule ([ADR-0005](adr/0005-db-forecast-reconstruction-and-leakage.md)); report horizons ≥ 60 min separately; state it in every write-up | Mitigated in part |
| R3 | The observed-label filter selects examples non-randomly | high | medium | Record observation rates per cell; reweighting check in EXP-001 | Mitigated in part |
| R4 | Train/serve skew between DB history and GTFS-RT | high | high | One feature module, mapping table, parity test, PSI monitor ([ADR-0012](adr/0012-train-serve-skew-and-station-mapping.md)) | Planned |
| R5 | EVA ↔ GTFS station mapping takes longer than a week | medium | medium | Map the 200 busiest stations first; report unmapped share | Planned |
| R6 | The GNN does not beat LightGBM | medium | low | Publish the negative result; the system and DB comparison stand on their own | Accepted |
| R7 | gtfs.de changes the URL, cadence or licence, or rate-limits | medium | high | Conditional GET, polite interval, failure metrics by kind; runbook steps | Monitored |
| R8 | Results depend on one month (November 2026) | high | medium | Backfill more months; week-level cross-validation | Mitigated: September to November, EXP-003 ([FAIL-025](failures/FAIL-025-db-forecast-equals-reported-delay.md) limits month comparisons) |
| R9 | Corrupt or implausible upstream timestamps distort metrics | medium | high | Plausibility rule and row contract with counters ([FAIL-004](failures/FAIL-004-implausible-db-times.md)) | Mitigated |
| R10 | Licence breach when publishing predictions derived from CC BY-SA data | low | high | NOTICE; publish derived predictions under CC BY-SA 4.0 | Mitigated |
| R11 | Memory pressure on the shared development machine | medium | low | DuckDB limit 4 GB, lazy loading, single-threaded LightGBM, narrow evaluation frames | Open: EXP-003 and EXP-004 peaked at about 6.8 GB ([FAIL-024](failures/FAIL-024-exp003-over-memory-budget.md)); a streamed bootstrap is proposed, not measured |
| R12 | Missing hours in the piebro history (up to 102 h in 2026-07) | medium | medium | Mask gaps, never impute labels; check the source's missing-hours list per month | Open for months other than 2026-11 |
| R13 | Labels are DB's own forecast more often in some months (September and October: 90.1 % and 78.2 % of delayed, not-yet-departed trains at 1–2 h, against 7.3 % in November), so DB's accuracy is not comparable between months | high | high | `check-db-exact` for every month built; build the write-up on November; an independent arrival signal from the live archive ([FAIL-025](failures/FAIL-025-db-forecast-equals-reported-delay.md)) | Open: cause not established |
| R14 | The gtfs.de rail feeds lack some trains that DB's history has (tram-trains, some private operators, lines with other minutes), so live serving will not see them and features at those stations differ from training | medium | medium | The EXP-005 check names these lines; the planned PSI skew monitor | Open |
| R15 | Live serving depends on the ride key (category, origin station, first departure); a timetable change that moves origins or splits trains differently lowers the match rate | medium | high | Re-run EXP-006 on every new static feed version | Open |
