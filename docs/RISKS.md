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
| R8 | Results depend on one month (November 2026) | high | medium | Backfill more months; week-level cross-validation | Open |
| R9 | Corrupt or implausible upstream timestamps distort metrics | medium | high | Plausibility rule and row contract with counters ([FAIL-004](failures/FAIL-004-implausible-db-times.md)) | Mitigated |
| R10 | Licence breach when publishing predictions derived from CC BY-SA data | low | high | NOTICE; publish derived predictions under CC BY-SA 4.0 | Mitigated |
| R11 | Memory pressure on the shared development machine | medium | low | DuckDB limit 4 GB, lazy loading, single-threaded LightGBM | Mitigated |
| R12 | Missing hours in the piebro history (up to 102 h in 2026-07) | medium | medium | Mask gaps, never impute labels; check the source's missing-hours list per month | Open for months other than 2026-11 |
