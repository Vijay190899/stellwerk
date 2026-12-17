# Prior art

| Work | What it does | How Stellwerk differs |
|---|---|---|
| [piebro/deutsche-bahn-data](https://github.com/piebro/deutsche-bahn-data) (Piet Brömmel) | Archives the DB Timetables API for all stations and publishes processed and parsed snapshots (CC BY 4.0); statistics site | Stellwerk's history source. Stellwerk reconstructs DB's forecast from the snapshots and evaluates it ([ADR-0003](adr/0003-historical-source-piebro.md)) |
| [Bahnvorhersage / next.bahnvorhersage.de](https://next.bahnvorhersage.de) | Scores the reliability of a connection from historical data with tree models | Stellwerk forecasts per stop and horizon in real time and benchmarks against DB's live forecast |
| TUM (2025), GNN-based delay prediction on the Dutch network, [arXiv:2510.09350](https://arxiv.org/abs/2510.09350) | Graph neural network for train delay propagation in the Netherlands | Same model family planned for stage 3, on the German network, with conformal intervals and DB's forecast as the baseline |
| David Kriesel, "BahnMining – Pünktlichkeit ist eine Zier" (36C3, 2019) | Exploratory analysis of scraped DB data | Descriptive; Stellwerk is predictive and evaluated |
| [zugfinder.net](https://www.zugfinder.net), [bahn.expert](https://bahn.expert), [zugspaet.de](https://zugspaet.de), [delaybahn](https://delaybahn.com) | Live positions, departure boards and historical punctuality per train | Consumer tools; no published forecast evaluation |
| DB official punctuality statistics ([deutschebahn.com](https://www.deutschebahn.com/de/konzern/konzernprofil/zahlen_fakten/puenktlichkeitswerte-6878476)) | Monthly share of stops < 6 min late | Stellwerk's "disrupted day" slice uses the same 6-minute threshold |
| GTFS Realtime reference ([gtfs.org](https://gtfs.org/documentation/realtime/reference/)) | Feed specification | Defines the live schema the collector validates |
| Gibbs & Candès (2021), "Adaptive Conformal Inference Under Distribution Shift" | Online-calibrated prediction intervals under drift | Planned for intervals that survive the timetable change ([ADR-0016](adr/0016-gnn-and-conformal-intervals.md)) |
| Ke et al. (2017), "LightGBM" | Gradient-boosted trees | Tabular baseline in EXP-002 |
| Field, C. & Welsh, A. (2007), "Bootstrapping clustered data" (JRSS B) | Cluster bootstrap for dependent observations | Basis for resampling train rides ([ADR-0009](adr/0009-cluster-bootstrap.md)) |
