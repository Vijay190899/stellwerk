<p align="center">
  <img src="assets/banner.svg" alt="Stellwerk: Echtzeit-Verspätungsprognosen für das deutsche Schienennetz, gemessen an der eigenen Prognose der Deutschen Bahn" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Vijay190899/stellwerk/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Vijay190899/stellwerk/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Lizenz: MIT" src="https://img.shields.io/badge/Lizenz-MIT-3fb68b"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-0f3a45">
  <img alt="Status: öffentlich im Aufbau" src="https://img.shields.io/badge/Status-%C3%B6ffentlich%20im%20Aufbau-F08A34">
  <img alt="Stufe 2 von 6: Streaming" src="https://img.shields.io/badge/Stufe-2%20von%206%20·%20Streaming-0b161c">
  <img alt="Daten: DB-Historie und GTFS-RT" src="https://img.shields.io/badge/Daten-DB--Historie%20·%20GTFS--RT-2c4752">
  <img alt="Netz: Deutschland" src="https://img.shields.io/badge/Netz-Deutschland%20·%20Schiene-2c4752">
  <a href="https://github.com/Vijay190899/stellwerk/commits/main"><img alt="Letzter Commit" src="https://img.shields.io/github/last-commit/Vijay190899/stellwerk"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Deutsch</b>
</p>

**Stellwerk** sagt voraus, mit welcher Verspätung jeder Zug im deutschen Schienennetz an seinen nächsten Halten ankommt, und misst jede Prognose an der, die die Deutsche Bahn im selben Moment für denselben Halt veröffentlicht hat. Dahinter steht die Frage, die sich jede Reisende stellt: Erreiche ich meinen Anschluss? Ein Beispiel aus den Testwochen: Am 27. November 2026 um 00:36 Uhr meldete die Live-Prognose der DB für den ICE mit planmäßiger Ankunft 02:05 in Köln Hbf eine pünktliche Ankunft. Derselbe Zug war an einem früheren Halt bereits mit 9 Minuten Verspätung gemeldet. Er kam 16 Minuten zu spät an. Über 923.539 solcher Prognosen im November 2026 lag die DB im Mittel 1,90 Minuten daneben, bei zwei bis vier Stunden Vorlauf 4,76 Minuten.

> [!NOTE]
> **Öffentlich im Aufbau.**
>
> - **Stufe 0 (Live-Collector)** ist gebaut, getestet und lief lokal 30 Minuten ohne Fehler. Sie ist **noch nicht auf einem Server im Betrieb**, das Gate von sieben lückenlosen Tagen ist daher offen.
> - **Stufe 1 (Baselines und Evaluation) ist abgeschlossen**, mit dem Bericht [Wie gut ist die Prognose der DB?](docs/writeups/wie-gut-ist-die-db-prognose.md) ([English](docs/writeups/how-good-is-db-forecast.md)):
>   - Im November 2026 lag die eigene Prognose der DB im Mittel **1,90 Min. [1,86; 1,94]** neben der gemeldeten Ankunft (n = 923.539).
>   - Ein LightGBM-Modell, das die DB-Prognose korrigiert, senkt den Fehler in den Testwochen von 1,98 auf **1,77 Min.** (gepaart −0,21 [−0,23; −0,19]).
>   - In einer vorab registrierten, wochenweisen Kreuzvalidierung von September bis November hält der Gewinn in jedem Monat (**−0,14, −0,14, −0,15 Min.**) und in allen neun Testwochen, aber nur bei mehr als einer Stunde Vorlauf.
>   - Ohne die DB-Prognose als Eingabe ist das Modell deutlich schlechter als die DB.
> - **Stufe 2** hat ohne Container begonnen. Ein einziges Feature-Modul berechnet jetzt alle Merkmale aus einem quellenneutralen Ereignisschema, für die DB-Historie wie für den gtfs.de-Livefeed:
>   - es baut die Datensätze von September, Oktober und November bitgleich nach;
>   - es liefert auf dem Livearchiv aus beiden Quellen identische Merkmale;
>   - DB-Bahnhöfe und -Züge werden auf gtfs.de abgebildet, mit unabhängig geprüfter Präzision von 99,5 % und 99,96 %.
>
> Jede Zahl stammt aus einer eingecheckten Ergebnisdatei, die Code-Version, Datenversion, Hardware und Seed nennt. Das [Build-Log](docs/BUILD_LOG.md) dokumentiert den Fortschritt, jede Entscheidung ist ein [ADR](docs/adr/README.md).

## Warum

- **Verspätungsprognosen entscheiden über Anschlüsse, aber niemand veröffentlicht, wie gut die der DB sind.** Die DB-Apps zeigen für jeden fahrenden Zug eine prognostizierte Zeit. Wie weit diese Prognosen von der Wirklichkeit entfernt sind, nach Vorlauf, Zuggattung und Bahnhof, ist nicht öffentlich. Stellwerk misst es ([Bericht](docs/writeups/wie-gut-ist-die-db-prognose.md), [EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md)).
- **Die Baseline ist das Modell des Betreibers.** Die öffentliche Historie ([piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data)) speichert die prognostizierten Zeiten der DB zu jedem Abfragezeitpunkt. Jedes Modell wird deshalb mit der DB-Prognose auf denselben Halten zu denselben Zeitpunkten verglichen, nicht mit einer selbst gewählten Baseline. Arbeiten mit Graph Neural Networks zu Verspätungen nutzen bisher niederländische, britische und indische Netze; das bekannteste deutsche Projekt bewertet Anschlusssicherheit mit Baummodellen ([Prior Art](docs/PRIOR_ART.md)).
- **Eine Evaluation, die sich nicht selbst schönrechnet.** Bevor etwas gebaut wurde, wurden die Daten geprüft: Die meisten „endgültigen“ Zeiten in der Historie sind die letzte Prognose der DB, keine Beobachtung ([FAIL-002](docs/failures/FAIL-002-final-time-is-not-an-observation.md)). Labels zählen deshalb nur, wenn ein späterer Abruf die Ankunft gesehen hat; Features stammen nur aus Abrufen bis zum Prognosezeitpunkt, und Code erzwingt das; Konfidenzintervalle kommen aus einem Bootstrap über ganze Zugfahrten.
- **Eine offene Frage.** Kann ein gelerntes Modell der DB-Prognose etwas hinzufügen, und schlägt ein Modell, das das ganze Netz sieht (ein räumlich-zeitliches GNN, Stufe 3), eines, das nur einen Zug betrachtet? Die Antwort wird so oder so veröffentlicht.

## Was es enthält

| Teil | Name | Was es ist | Status |
|---|---|---|---|
| Live-Collector | `stellwerk collect` | Fragt den GTFS-RT-Feed von gtfs.de alle 30 s ab, behält Bahnfahrten und schreibt geänderte Halte stündlich als Parquet; Retries, atomare Schreibvorgänge, JSON-Logs, Prometheus-Metriken, systemd-Unit ([ADR-0010](docs/adr/0010-collector-design.md), [Runbook](docs/runbooks/collector.md)) | Gebaut; 30 Minuten lokal, 0 Fehler; noch nicht deployt |
| Historie | `stellwerk backfill`, `inspect` | Versionierter, per SHA-256 geprüfter Download der DB-Historie; Prüfung, was die Abrufe wirklich enthalten ([ADR-0003](docs/adr/0003-historical-source-piebro.md)) | Gebaut für 2026-09 bis 2026-11 |
| Datensatz | `stellwerk build-dataset` | Leckagefreie Prognose-Schnappschüsse: DB-Prognose zum Zeitpunkt *t*, zuletzt beobachtete Verspätung vor *t*, beobachtete Labels, zeitlicher Split mit Embargo ([ADR-0005](docs/adr/0005-db-forecast-reconstruction-and-leakage.md)) | Gebaut; 5.878.617 (Sep.), 3.953.083 (Okt.) und 923.539 (Nov.) Beispiele |
| Baselines und Modelle | `exp001` bis `exp004` | Fahrplan, Persistenz, DB-Prognose, LightGBM für Punkt- und Quantilprognosen, wochenweise geblockte Kreuzvalidierung ([ADR-0011](docs/adr/0011-baselines-and-model-selection.md)) | Gebaut; [EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md) bis [EXP-004](docs/experiments/EXP-004-without-db-forecast.md) |
| Evaluation | `stellwerk.evaluation` | Metriken nach Vorlauf, Zuggattung, Knotenbahnhof und Tagestyp, die schlechtesten zuerst; Cluster-Bootstrap über Fahrten; gepaarte Differenzen zur DB ([ADR-0009](docs/adr/0009-cluster-bootstrap.md)) | Gebaut |
| Feature-Modul | `stellwerk.features`, `stellwerk golden`, `stellwerk parity` | Alle Merkmale aus einem quellenneutralen Ereignisschema, mit Adaptern für die DB-Historie (piebro) und das GTFS-RT-Livearchiv ([ADR-0012](docs/adr/0012-train-serve-skew-and-station-mapping.md)) | Gebaut; 2026-09 bis 2026-11 bitgleich nachgebaut; Adapter-Parität auf dem Livearchiv |
| Bahnhofszuordnung | `stellwerk exp005` | DB-EVA-Nummern zu gtfs.de-Stationen über Namen, StaDa-Koordinaten und geprüfte Einzelfälle, gegen Fahrpläne geprüft ([EXP-005](docs/experiments/EXP-005-station-mapping.md)) | Gebaut; nach der vorab festgelegten Regel nicht angenommen ([FAIL-023](docs/failures/FAIL-023-wilson-bound-without-minimum-n.md)); die ausgelieferte Zuordnung ohne reine Namenstreffer hat einen zweiten Prüftag bestanden |
| Zugzuordnung | `stellwerk exp006` | DB-Züge zu gtfs.de-Fahrten über Gattung, Startbahnhof und erste Abfahrt, an den späteren Halten geprüft ([EXP-006](docs/experiments/EXP-006-ride-mapping.md)) | Gebaut; angenommen |
| Streaming und Auslieferung | — | Redpanda, Quix Streams, Feast/Redis, Live-LightGBM ([ADR-0013](docs/adr/0013-streaming-feature-pipeline.md)) | Geplant (Stufe 2); wartet auf eine Container-Laufzeit |
| Graphmodell | — | Räumlich-zeitliches GNN mit adaptiven konformen Intervallen und Anschlusswahrscheinlichkeit ([ADR-0016](docs/adr/0016-gnn-and-conformal-intervals.md)) | Geplant (Stufe 3) |
| MLOps-Kreislauf | — | Dagster, MLflow-Registry, Promotion-Gate mit 48 h Shadow-Betrieb, Drift-Alarme, k3s und Terraform ([ADR-0014](docs/adr/0014-dagster-registry-and-promotion.md), [ADR-0015](docs/adr/0015-hetzner-k3s-and-aws-spot.md)) | Geplant (Stufe 4) |

## Wie es funktioniert

```mermaid
flowchart LR
    subgraph Live["Live-Spur"]
        RT[gtfs.de GTFS-RT<br/>alle 30 s] --> C[Collector<br/>nur Bahn, nur Änderungen]
        C --> A[(Stündliches<br/>Parquet-Archiv)]
        C -.-> S[Stream + Features<br/>Stufe 2]
        S -.-> P[Prognose<br/>LightGBM, dann GNN]
    end
    subgraph Batch["Batch-Spur"]
        H[DB-Historie<br/>~3 Abrufe pro Tag] --> D[Datensatz<br/>DB-Prognose zu t,<br/>beobachtete Labels]
        D --> E[Baselines, LightGBM,<br/>Bootstrap über Fahrten]
        E --> R[(results/*.json<br/>+ MLflow)]
    end
    subgraph Feedback["Feedback-Spur (geplant)"]
        P -.-> L[(Prognose-Log)] -.-> SC[Bewertung bei Ankunft] -.-> G{Promotion-Gate}
        G -.-> P
    end
    A -.-> SC
    classDef built fill:#1f7a5a,stroke:#3fb68b,color:#fff
    classDef planned fill:#6b7280,stroke:#9ca3af,color:#fff
    class RT,C,A,H,D,E,R built
    class S,P,L,SC,G planned
```

Ein **Prognosebeispiel** ist ein Halt einer Zugfahrt zusammen mit einem Zeitpunkt *t*, zu dem die DB-Schnittstelle für diesen Bahnhof abgefragt wurde und der Zug nach Einschätzung der DB noch nicht angekommen war. Alles, was ein Modell nutzen darf, war zu *t* bekannt: die prognostizierte Verspätung der DB für diesen Halt, die zuletzt beobachtete Verspätung an einem bereits verlassenen Halt und der Fahrplan. Das Label ist die später von der DB gemeldete Ankunftsverspätung, und es zählt nur, wenn ein späterer Abruf die Ankunft tatsächlich gesehen hat. In EXP-002 wird auf den ersten zwei Novemberwochen trainiert, auf der dritten abgestimmt und einmalig auf den letzten neun Tagen bewertet. EXP-003 wiederholt das Woche für Woche von September bis November, immer nur mit Training auf früheren Wochen.

Nur ein Drittel der Prognosen besteht diese Prüfung. Für den Rest gab es nach der Ankunft keinen Abruf mehr, die „endgültige“ Zeit ist also die eigene Prognose der DB ([FAIL-002](docs/failures/FAIL-002-final-time-is-not-an-observation.md)):

<p align="center"><img src="assets/data-label-funnel.svg" alt="Nur ein Drittel der Prognosen lässt sich an einer beobachteten Ankunft messen: von 3.242.541 offenen Prognosen hatten 1.013.879 (31,3 %) einen Abruf nach der Ankunft, nach dem Embargo bleiben 923.539" width="100%"></p>

Details: [Architektur](docs/ARCHITECTURE.md) · [Evaluationsprotokoll](docs/EVAL_PROTOCOL.md) · [Data Card](docs/DATA_CARD.md) · [Model Card](docs/MODEL_CARD.md) · [Collector-Runbook](docs/runbooks/collector.md) (Dokumente auf Englisch)

## Fahrplan

| Stufe | Ziel | Gate | Status |
|---|---|---|---|
| 0 · Live-Collector | Bahn-Updates aus GTFS-RT auf einem kleinen VPS als Parquet archivieren | 7 Tage ohne Lücken | 🔄 gebaut und lokal gelaufen (30 min, 0 Fehler); noch nicht deployt |
| 1 · Baselines | Historie, Rekonstruktion der DB-Prognose, Baselines, LightGBM, Evaluations-Harness | Baseline-Tabelle mit CIs; Text „Wie gut ist die Prognose der DB?“ | ✅ Tabellen ([EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md) bis [EXP-004](docs/experiments/EXP-004-without-db-forecast.md)); [Bericht](docs/writeups/wie-gut-ist-die-db-prognose.md) im Repository veröffentlicht |
| 2 · Streaming | Redpanda, Stream-Prozessor, Feast/Redis, Live-LightGBM, Bahnhofszuordnung | Online/Offline-Paritätstest besteht; Live-MAE auf einer Statusseite | 🔄 Feature-Modul, Bahnhofs- und Zugzuordnung gebaut und gemessen ([ADR-0012](docs/adr/0012-train-serve-skew-and-station-mapping.md)); Stream, Feature-Store und Live-Betrieb nicht begonnen (noch keine Container-Laufzeit) |
| 3 · GNN | Räumlich-zeitliches GNN, konforme Intervalle, Anschlusswahrscheinlichkeit | Schlägt LightGBM bei ≥ 1 Vorlauf, oder ein dokumentiertes Negativergebnis | ⚪ |
| 4 · MLOps | Dagster, Registry, Shadow und Canary, Drift-Alarme, Retraining, Terraform, k3s | Ein dokumentierter Drift-Vorfall mit Erkennung und Erholung | ⚪ |
| 5 · Störungen (optional) | Anomalie-Scores pro Korridor | Vorlaufzeit gegenüber den Störungsmeldungen der DB, mit CIs | ⚪ |

Der vollständige Plan mit Zeitplan, Kürzungsreihenfolge und Budget steht in [docs/PLAN.md](docs/PLAN.md).

## Ergebnisse

November 2026, sofern nicht anders angegeben; 95-%-Intervalle aus 1.000 Bootstrap-Stichproben ganzer Zugfahrten; alle Verfahren auf identischen Zeilen bewertet. Verspätungen in Minuten; ein negativer Bias heißt, dass das Verfahren den Zug früher erwartet, als er ankommt.

**Wie gut ist die eigene Prognose der Deutschen Bahn?** ([EXP-001](docs/experiments/EXP-001-how-good-is-db-forecast.md), alle Wochen, n = 923.539 Prognosen aus 119.261 Fahrten)

| Verfahren | MAE (min) | RMSE (min) | Innerhalb ±2 min | Innerhalb ±5 min |
|---|---|---|---|---|
| Fahrplan (Verspätung 0) | 4,67 [4,60; 4,75] | 12,23 [11,91; 12,55] | 65,0 % [64,7; 65,3] | 79,6 % [79,3; 79,8] |
| Persistenz (zuletzt beobachtete Verspätung) | 3,86 [3,79; 3,92] | 10,43 [10,11; 10,75] | 68,8 % [68,6; 69,2] | 83,1 % [82,8; 83,3] |
| **DB-Prognose** | **1,90 [1,86; 1,94]** | 6,86 [6,61; 7,12] | 84,2 % [84,0; 84,5] | 91,3 % [91,1; 91,4] |

**In der ersten Stunde ist die DB nahezu perfekt, danach gewöhnlich.** Ihr MAE beträgt 0,05 min bei 0–15 min Vorlauf, 0,28 bei 30–60 min, 2,45 bei 60–120 min und 4,76 bei 120–240 min, wo schon der Fahrplan allein 5,35 erreicht. In der ersten Stunde stammen DB-Prognose und gemeldete Ankunft aus demselben System, dieser Teil schmeichelt der DB also; die längeren Vorläufe zeigen das eigentliche Prognosekönnen. Fahrende Züge sagt die DB gut voraus (MAE 0,95), noch nicht abgefahrene kaum besser als der Fahrplan (2,43 gegenüber 3,40).

**Am schlechtesten schneidet der Fernverkehr ab.** ICE 6,44 [6,13; 6,76] und IC 7,05 [6,18; 7,94] gegenüber S-Bahn 0,89 [0,84; 0,93]; die schwächsten Knoten sind Frankfurt Flughafen Fernbahnhof (7,40), Dortmund (6,72) und Fulda (6,58). Der Bias der DB ist in allen 40 Teilmengen negativ: Sie ist durchgehend zu optimistisch.

**Kann ein tabellarisches Modell sie schlagen?** ([EXP-002](docs/experiments/EXP-002-can-a-tabular-model-beat-db.md), Testwochen 22.–30. November, n = 203.019 Prognosen aus 25.573 Fahrten; LightGBM auf der Validierungswoche ausgewählt, drei Seeds)

| Verfahren | MAE (min) | RMSE (min) | Bias (min) | Innerhalb ±2 min | gegenüber DB: Δ MAE (gepaart) |
|---|---|---|---|---|---|
| Fahrplan (Verspätung 0) | 4,50 [4,33; 4,67] | 12,24 [11,41; 13,18] | -4,42 [-4,58; -4,25] | 66,3 % [65,6; 67,0] | +2,53 [+2,41; +2,65] |
| Persistenz | 3,72 [3,58; 3,86] | 10,48 [9,66; 11,35] | -3,25 [-3,39; -3,12] | 70,0 % [69,3; 70,6] | +1,75 [+1,66; +1,83] |
| DB-Prognose | 1,98 [1,88; 2,07] | 6,87 [6,34; 7,51] | -1,79 [-1,89; -1,70] | 83,2 % [82,7; 83,8] | — |
| **LightGBM** (Seed 0; Seeds 1, 2: 1,77) | **1,77 [1,68; 1,86]** | 6,24 [5,72; 6,87] | -1,02 [-1,10; -0,93] | 82,7 % [82,2; 83,2] | **−0,21 [−0,23; −0,19]** |

<p align="center"><img src="assets/results-exp002-horizon.svg" alt="Der Fehler wächst mit dem Vorlauf; ab einer Stunde hat LightGBM den kleinsten MAE, 4,18 gegenüber 4,80 Minuten der DB bei 2–4 Stunden" width="100%"></p>

**LightGBM korrigiert die DB dort, wo sie schwach ist, und nur dort.** Bei zwei bis vier Stunden Vorlauf sinkt der Fehler von 4,80 auf 4,18 min (−0,62 [−0,67; −0,56]), bei ICE-Zügen von 6,63 auf 5,58, an Störungstagen um 0,38. Der Gewinn kommt überwiegend daher, dass der Optimismus der DB korrigiert wird (Bias −1,79 → −1,02). **In der ersten Stunde ist das Modell geringfügig schlechter als die DB** (+0,02 bis +0,04 min, Intervalle schließen null aus), daher liegt sein Anteil innerhalb ±2 min 0,5 Punkte niedriger: Dort sind DB-Prognose und gemeldete Ankunft weitgehend dieselbe Zahl. Ein Vorlauf-Schalter, der unter 120 Minuten die DB-Prognose beibehält, ist nach EXP-003 (unten) geplant; er wurde noch nicht getestet.

<p align="center"><img src="assets/results-exp002-delta.svg" alt="LightGBM schlägt die DB bei mehr als einer Stunde Vorlauf und verliert knapp darunter: gepaarte MAE-Differenz −0,62 Minuten bei 2–4 Stunden, +0,02 bis +0,04 Minuten in der ersten Stunde, −0,21 [−0,23; −0,19] über alle Testprognosen" width="100%"></p>

**Die 80-%-Intervalle stimmen im Mittel, nicht je Vorlauf:** Quantil-LightGBM deckt insgesamt 79,8 % ab, in der ersten Stunde aber 82–84 % und bei zwei bis vier Stunden nur 74,9 %.

<p align="center"><img src="assets/results-exp002-coverage.svg" alt="Die 80-%-Intervalle stimmen insgesamt und sind bei langen Vorläufen zu schmal: Quantil-LightGBM deckt 79,8 % aller Testankünfte ab, bei 2–4 Stunden 74,9 %; das DB-basierte Intervall ist zu breit" width="100%"></p>

**Hält der Gewinn über den November hinaus?** ([EXP-003](docs/experiments/EXP-003-does-the-gain-hold.md), vorab registriert; wochenweise geblockte Kreuzvalidierung von September bis November. Jede der neun Testwochen wird von einem Modell vorhergesagt, das nur auf den zwei Wochen vor seiner Validierungswoche trainiert wurde, mit der aus EXP-002 eingefrorenen Konfiguration. 6.225.867 Testprognosen.)

| Monat (Testwochen) | Prognosen | MAE DB-Prognose | MAE LightGBM | LightGBM − DB (gepaart) |
|---|---|---|---|---|
| September (1) | 1.551.336 | 1,18 [1,16; 1,20] | 1,04 [1,02; 1,06] | **−0,14 [−0,15; −0,14]** |
| Oktober (4) | 3.801.087 | 1,34 [1,32; 1,35] | 1,20 [1,18; 1,21] | **−0,14 [−0,14; −0,13]** |
| November (4) | 873.444 | 1,91 [1,87; 1,95] | 1,76 [1,72; 1,80] | **−0,15 [−0,16; −0,14]** |
| Alle, Monate gleich gewichtet | 6.225.867 | 1,48 [1,46; 1,49] | 1,33 [1,32; 1,35] | −0,14 [−0,15; −0,14] |

<p align="center"><img src="assets/results-exp003-weeks.svg" alt="LightGBM schlägt die DB-Prognose in allen neun Testwochen von September bis November: gepaarte MAE-Differenz −0,14 im September und Oktober, −0,15 im November, in einzelnen Wochen zwischen −0,06 und −0,22" width="100%"></p>

**Der Gewinn hält in jedem Monat und jeder Woche, und nur jenseits einer Stunde.** Die vorab festgelegte Regel wird im Code angewandt:

- Bei 2–4 Stunden Vorlauf hält der Gewinn in jedem Monat.
- Unter einer Stunde ist LightGBM in jedem Monat schlechter als die DB, um 0,01–0,07 min.
- Bei 1–2 Stunden ist das Bild gemischt: −0,10 im November, geringfügig schlechter im September und Oktober. Das ist ein Negativergebnis gegen die Hypothese.

Der letzte Durchlauf reproduziert Modell und Test-MAE von EXP-002 exakt ([Prüfung](results/EXP-003-REPRO.json)).

**Monate lassen sich nicht vergleichen, weil sich die Labels ändern.** Im September und Oktober wirkt der Fehler der DB viel kleiner (1,23 und 1,32 min über alle Prognosen, gegenüber 1,90 im November). Doch bei verspäteten Zügen, die ihren ersten Bahnhof noch nicht verlassen hatten, stimmt die DB-Prognose ein bis zwei Stunden im Voraus im September in 90,1 % und im Oktober in 78,2 % der Fälle genau mit der später gemeldeten Verspätung überein, im November in 7,3 % ([Prüfung](results/CHECK-DB-EXACT.json)). Das kann keine Prognose wissen. Die „tatsächliche“ Ankunft ist dort meist die fortgeschriebene Prognose der DB ([FAIL-025](docs/failures/FAIL-025-db-forecast-equals-reported-delay.md)); der [Bericht](docs/writeups/wie-gut-ist-die-db-prognose.md) zu Stufe 1 stützt sich deshalb auf den November.

**Ohne die DB-Prognose als Eingabe** ([EXP-004](docs/experiments/EXP-004-without-db-forecast.md), vorab registriert, dieselben Durchläufe) erreicht dasselbe Modell 3,18, 3,15 und 3,38 Min. im September, Oktober und November. Das ist in jedem Monat schlechter als die DB (+2,00, +1,81, +1,46) und in jedem Monat besser als die Persistenz (−0,52, −0,54, −0,51). Es erreicht nur 21,6 % [21,4; 21,9] dessen, was das vollständige Modell gegenüber der Persistenz gewinnt. Die DB-Prognose enthält Information, die das Archiv nicht nachbilden kann; LightGBM bleibt daher eine Korrekturschicht, kein Ersatz. Die einzige Ausnahme sind zwei bis vier Stunden Vorlauf im November: Dort schlägt das Modell ohne DB die DB um 0,24 [0,19; 0,29] Min.

**DB auf gtfs.de abbilden** (Stufe 2, [EXP-005](docs/experiments/EXP-005-station-mapping.md), [EXP-006](docs/experiments/EXP-006-ride-mapping.md)). Der Live-Betrieb in Stufe 2 hängt davon ab, gtfs.de-Fahrten über Startbahnhof und erste Abfahrt den Zügen der DB zuzuordnen, weil die freien gtfs.de-Feeds keine Zugnummern enthalten ([FAIL-020](docs/failures/FAIL-020-gtfs-has-no-train-numbers.md)).

- **Bahnhöfe.** Namen und StaDa-Koordinaten ordnen Bahnhöfe zu, an denen 99,30 % der geplanten Halte im November liegen, alle 20 Knoten eingeschlossen. Eine unabhängige Prüfung fragt, ob am 17. Dezember dort dieselben Züge zur selben Minute halten; nach dieser Prüfung sind 99,49 % [99,26; 99,66] von 5.148 geprüften Zuordnungen bestätigt. Die widerlegten liegen auf Strecken, auf denen DB-Plan und gtfs.de-Fahrplan verschiedene Züge beschreiben, etwa die RegioTram rund um Kassel, die in den gtfs.de-Bahnfeeds fehlt.
  - **Nach der vorab festgelegten Regel wurde die Zuordnung nicht angenommen.** Die 32 Zuordnungen allein über den Namen waren alle bestätigt, doch 32 Fälle können die geforderte Konfidenzgrenze nicht erreichen ([FAIL-023](docs/failures/FAIL-023-wilson-bound-without-minimum-n.md)).
  - Der Live-Betrieb lässt sie deshalb weg, was 0,34 Prozentpunkte der Halte kostet, und die Zuordnung ohne sie hat dieselbe Prüfung am 18. Dezember bestanden.
- **Züge.** gtfs.de veröffentlicht keine Zugnummern, deshalb werden Züge über Gattung, Startbahnhof und erste Abfahrt (± 2 Min.) zugeordnet. Am 17. Dezember werden 88,7 % der DB-Züge mit Schlüssel eindeutig zugeordnet, und 99,96 % [99,93; 99,98] von 29.961 geprüften Zuordnungen stimmen an den späteren Halten überein. Gemeinsam abfahrende Zugteile bleiben unzugeordnet (9 % der Züge mit Schlüssel).
  - In der bisher einzigen Live-Überschneidung, 30 Minuten an einem Abend, sind alle 3.545 geprüften Zuordnungen bestätigt, und DB und gtfs.de melden für 89 % der Halte dieselbe Zeit auf die Minute genau.

**Was das nicht zeigt:**

- **Eine unabhängige Messung.** Das Label ist die von der DB selbst gemeldete Ankunft, gesehen in einem späteren Abruf. Das begünstigt die DB vor allem bei kurzem Vorlauf, im September und Oktober bis zu zwei Stunden im Voraus ([FAIL-025](docs/failures/FAIL-025-db-forecast-equals-reported-delay.md)).
- **Jede Prognose.** Bewertet werden nur Beispiele mit beobachtetem Label: 31 % der Kandidaten im November, 69 % im Oktober und 80 % im September. Im November verschiebt eine Umgewichtung den MAE der DB von 1,90 auf 1,88.
- **Jahreszeiten.** Die drei Monate unterscheiden sich in Jahreszeit, Abfragerhythmus und darin, wie oft das Label die Prognose der DB selbst ist; Unterschiede zwischen ihnen sind daher keine jahreszeitlichen Effekte.
- **Winter oder den neuen Fahrplan.** Alle Daten liegen vor dem Fahrplanwechsel im Dezember 2026.
- **Exakte Intervalle.** Fahrten desselben Tages teilen Wetter und Störungen, die Intervalle sind daher etwas zu optimistisch.
- **Den Live-Betrieb.** Nichts davon lief bisher live. Die Bahnhofs- und Zugzuordnung wurde an zwei Tagen und in einer halben Stunde Live-Betrieb geprüft. Live-Zuordnung darüber hinaus ist ungeprüft, und die Prüfung kann einen falschen Bahnhof nicht von zwei widersprüchlichen Fahrplänen unterscheiden. Serving, GNN und MLOps-Kreislauf sind geplant.

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [Bericht](docs/writeups/wie-gut-ist-die-db-prognose.md) · [Write-up](docs/writeups/how-good-is-db-forecast.md) | Wie gut ist die Prognose der DB? Bericht zu Stufe 1 für Leserinnen und Leser außerhalb des maschinellen Lernens (Deutsch, Englisch) |
| [PLAN](docs/PLAN.md) | Stufen, Gates, nächste Schritte, Kürzungen, Budget |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | C4-Kontext, Container und Komponenten, Datenfluss, Sequenzdiagramme, Deployment |
| [EVAL_PROTOCOL](docs/EVAL_PROTOCOL.md) | Beispiele, Labels, Leckage-Regeln, Splits, Metriken, Bootstrap, Teilmengen |
| [DATA_CARD](docs/DATA_CARD.md) | Quellen, Lizenzen, Schema, Abdeckung, Fingerabdrücke, bekannte Lücken |
| [MODEL_CARD](docs/MODEL_CARD.md) | Das LightGBM-Modell: Einsatzzweck, Daten, Metriken, Grenzen |
| [COMPUTE](docs/COMPUTE.md) | Wo welcher Job läuft, Speicher, Kosten |
| [RISKS](docs/RISKS.md) | Risikoregister |
| [ADRs](docs/adr/README.md) | 16 Architekturentscheidungen (12 angenommen, 4 vorgeschlagen) |
| [Experimente](docs/experiments/README.md) · [Fehler](docs/failures/README.md) · [Ergebnisse](docs/results/README.md) | Experimentberichte, Fehleranalysen, Ergebnisindex |
| [Runbook](docs/runbooks/collector.md) | Betrieb des Collectors auf einem VPS, Alarme, Fehlersuche |
| [BUILD_LOG](docs/BUILD_LOG.md) · [CHANGELOG](CHANGELOG.md) | Datierter Fortschritt, Versionen |
| [PRIOR_ART](docs/PRIOR_ART.md) · [GLOSSARY](docs/GLOSSARY.md) | Verwandte Arbeiten; Bahnbegriffe Deutsch–Englisch |

## Aufbau des Repositorys

```text
stellwerk/
├── src/stellwerk/
│   ├── collector/        # Stufe 0: GTFS-RT-Client, Bahn-Index, Flatten, Deduplizierung, Parquet, Metriken
│   ├── history/          # Download von Hugging Face, DuckDB-Staging, Prüfung der Abrufe
│   ├── dataset/          # leckagefreier Datensatz-Builder, Pipeline-Schritte
│   ├── features/         # Stufe 2: quellenneutrales Ereignisschema, Adapter für piebro und GTFS-RT, Parität
│   ├── mapping/          # Stufe 2: Bahnhofs- und Zugzuordnung DB zu gtfs.de
│   ├── models/           # Baselines und LightGBM
│   ├── evaluation/       # Metriken, Cluster-Bootstrap, Teilmengen-Berichte
│   ├── experiments/      # EXP-001 bis EXP-006, wochenweise Kreuzvalidierung, Datenprüfungen
│   ├── reporting/        # Abbildungen und Tabellen aus den Ergebnis-JSONs
│   ├── tracking.py       # Provenienz, Ergebnis-JSON, MLflow
│   └── cli.py            # Kommando `stellwerk`
├── tests/                # Unit- und End-to-End-Tests auf synthetischen Daten (ohne Downloads)
├── results/              # eingecheckte Ergebnis-JSONs (Quelle jeder Zahl)
├── assets/               # Banner und Ergebnisgrafiken
├── deploy/systemd/       # Collector-Unit
├── docs/                 # Plan, Architektur, Protokoll, Cards, ADRs, Experimente, Fehler, Runbook, Berichte
└── .github/              # CI, Issue- und Pull-Request-Vorlagen
```

## Entwicklung

```bash
make setup      # uv python install 3.12 && uv sync --locked (LightGBM ohne OpenMP gebaut)
make lint       # ruff check, ruff format --check, mypy --strict
make test       # pytest mit 85-%-Coverage-Grenze, nur synthetische Daten
make data       # versionierte Historie 2026-11 herunterladen (~1,4 GB)
make dataset    # Abrufe prüfen, Datensatz bauen
make eval       # EXP-001 und EXP-002 -> results/*.json und MLflow (sqlite:///mlflow.db)
make cv-data    # 2026-09 bis 2026-11 Monat für Monat herunterladen, prüfen und bauen (je ~1,5 GB)
make cv         # EXP-003 (wochenweise Kreuzvalidierung), dessen EXP-002-Prüfung, die Übereinstimmungsprüfung, EXP-004
make golden     # die Monate mit dem Feature-Modul nachbauen und bitgenau vergleichen
make parity     # das Livearchiv durch beide Feature-Adapter schicken
make figures    # die sieben Ergebnisgrafiken in assets/, aus den Ergebnis-JSONs
make tables     # die Markdown-Tabellen dieser README aus den Ergebnis-JSONs
make collect    # Live-Collector starten (standardmäßig DURATION=1800; Metriken auf 127.0.0.1:9108)
```

Python 3.12 über uv. Entwickelt auf einem Apple-M5-Laptop (16 GB, geteilt mit anderen Jobs, daher DuckDB auf 4 GB begrenzt); CI läuft auf Ubuntu. Siehe [COMPUTE](docs/COMPUTE.md).

## Daten und Recht

- **Historie:** [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data), Daten der Deutschen Bahn AG unter **CC BY 4.0**, Revision `c1d8050d…`.
- **Rohdaten einzelner Tage:** piebros Rohdatenarchiv der API für einzelne Tage (DB-Stationsdaten, Plan und Änderungen), Revision `c974f367…`, unter **CC BY 4.0** der Deutschen Bahn, laut Datensatzkarte und README von piebro (geprüft am 2026-12-30). Es dient der Bahnhofs- und Zugzuordnung; die Bahnhofszuordnung selbst wird nicht veröffentlicht.
- **Live:** GTFS-RT von gtfs.de unter **CC BY-SA 4.0**; statischer Bahn-GTFS (DELFI e.V.) unter **CC BY 4.0** (geprüft am 17.12.2026). Das Live-Archiv wird nicht veröffentlicht; was daraus veröffentlicht wird, steht unter CC BY-SA 4.0.
- Eingecheckt sind keine Rohdaten, Archive oder Modelle, nur kleine Ergebniszusammenfassungen. Namensnennung und Details: [NOTICE](NOTICE) und [Data Card](docs/DATA_CARD.md).
- Stellwerk steht in keiner Verbindung zur Deutschen Bahn, zu DELFI oder zu gtfs.de.

## Zitieren

Wer Stellwerk nutzt, zitiert es bitte mit den Metadaten in [CITATION.cff](CITATION.cff).

## Lizenz

Code: [MIT](LICENSE). Daten: siehe [NOTICE](NOTICE).
