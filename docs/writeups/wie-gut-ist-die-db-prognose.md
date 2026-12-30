# Wie gut ist die Prognose der DB?

*Stellwerk-Bericht zu Stufe 1 · 30. Dezember 2026 · English: [How good is Deutsche Bahn's own forecast?](how-good-is-db-forecast.md)*

**Die Antwort vorweg: In der ersten Stunde ist die Prognose der DB nahezu exakt. Zwei bis vier Stunden im Voraus liegt sie fast fünf Minuten daneben, kaum besser als der Fahrplan, und sie ist durchgehend zu optimistisch.**

Jeder fahrende Zug in Deutschland hat eine prognostizierte Ankunftszeit, angezeigt in den Apps der DB und auf den Bahnsteiganzeigen. Reisende planen damit ihre Anschlüsse, und wer Busse, Straßenbahnen und Anschlusszüge disponiert, richtet sich danach. Wie nah diese Prognosen an dem liegen, was dann passiert, wird nicht veröffentlicht. Dieser Bericht misst es: an 923.539 Prognosen, die die DB im November 2026 für noch nicht angekommene Züge abgegeben hat. Jede wird mit der Ankunft verglichen, die die DB danach gemeldet hat. September und Oktober kommen als Gegenprobe hinzu.

## Kurz gesagt

- **Im Mittel lag die DB-Prognose 1,90 Minuten daneben** (95-%-Intervall 1,86–1,94), im November 2026. Wer gar keine Verspätung annimmt, liegt 4,67 Minuten daneben; wer die zuletzt bekannte Verspätung fortschreibt, 3,86.
- **Der Vorlauf entscheidet fast alles.** In der ersten Stunde ist die DB nahezu exakt, auch weil Prognose und gemeldete Ankunft aus demselben System stammen. Zwei bis vier Stunden im Voraus liegt sie 4,76 Minuten daneben, nur 0,59 besser als der Fahrplan.
- **Die DB prognostiziert fahrende Züge, nicht künftige.** Für Züge, die schon unterwegs sind, beträgt der Fehler 0,95 Minuten. Für Züge, die ihren ersten Bahnhof noch nicht verlassen haben, sind es 2,43, gegenüber 3,40 für den Fahrplan.
- **Der Fernverkehr ist die Schwachstelle, und die DB ist durchgehend zu optimistisch.** ICE 6,44 und IC 7,05 Minuten gegenüber 0,89 bei der S-Bahn. Am schlechtesten sind Frankfurt Flughafen Fernbahnhof (7,40), Dortmund (6,72) und Fulda (6,58). In allen 40 für November berichteten Teilmengen erwartet die DB die Züge früher, als sie ankommen.
- **Der Fehler ist teilweise systematisch, und ein Modell kann einen Teil davon korrigieren, aber nur mit Hilfe der DB.** Ein Modell, das die DB-Prognose korrigiert, war in jeder von neun Testwochen zwischen September und November besser, um 0,14 bis 0,15 Minuten je Monat, ausschließlich bei mehr als einer Stunde Vorlauf. Ohne die DB-Prognose als Eingabe ist dasselbe Modell deutlich schlechter als die DB.

## Warum das messen

Eine Verspätungsprognose nützt nur, wenn man weiß, wie weit man ihr trauen kann. Eine Prognose, die zehn Minuten vorher exakt ist, zwei Stunden vorher aber nicht besser als der Fahrplan, verlangt andere Entscheidungen als eine, die langsam schlechter wird. Das gilt für Reisende, die zwischen zwei Anschlüssen wählen, ebenso wie für eine Disposition, die entscheidet, ob ein Anschluss wartet. Wer eine bessere Prognose bauen will, bekommt so außerdem einen fairen Maßstab: die Prognose des Betreibers selbst, an denselben Halten zu denselben Zeitpunkten, statt eines Strohmanns.

## Wie gemessen wurde

**Die Daten.** Die Deutsche Bahn veröffentlicht Fahrplan und Echtzeitänderungen über die Timetables-API. Das offene Archiv [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data) (CC BY 4.0) fragt diese API drei- bis viermal täglich ab und speichert jede Antwort; seit November 2025 deckt es alle Bahnhöfe ab. Eine Antwort ist ein Schnappschuss. Für jeden Zug, der in den nächsten Stunden an einem Bahnhof erwartet wird, enthält er die Planzeit und die aktuell prognostizierte Zeit der DB.

**Eine Prognose.** Zum Abfragezeitpunkt *t* ist für einen Halt, den der Zug noch nicht erreicht hat, die prognostizierte minus die geplante Ankunft die Verspätungsprognose der DB. Der Vorlauf gibt an, wie lange vor der planmäßigen Ankunft die Prognose abgegeben wurde, von bereits überfälligen Zügen bis zu vier Stunden.

**Die Wahrheit und eine Falle.** Die „endgültige“ Ankunftszeit im Archiv sieht aus wie die beobachtete Ankunft. Für die meisten Halte ist sie es nicht. Sie ist einfach der letzte Wert, den die DB gemeldet hat, und wenn nach der Ankunft kein Schnappschuss mehr kam, ist dieser Wert die letzte Prognose der DB. Die DB daran zu messen hieße, sie an sich selbst zu messen ([FAIL-002](../failures/FAIL-002-final-time-is-not-an-observation.md)). Gewertet wird eine Prognose deshalb nur, wenn ein späterer Schnappschuss den Zug angekommen gesehen hat. Auch dann ist die „tatsächliche“ Zeit die von der DB gemeldete, keine unabhängige Messung.

<p align="center"><img src="../../assets/data-label-funnel.svg" alt="Nur ein Drittel der November-Prognosen lässt sich an einer beobachteten Ankunft messen: von 3.242.541 offenen Prognosen hatten 1.013.879 (31,3 %) einen Abruf nach der Ankunft" width="100%"></p>

*Die Grafiken sind englisch beschriftet.*

**Zwei einfache Vergleichsregeln.** Die *Fahrplanregel* sagt keine Verspätung voraus. Die *Persistenz* schreibt die Verspätung fort, die zuletzt an einem bereits verlassenen Halt beobachtet wurde. Bei Schnappschüssen im Abstand von Stunden kann diese Beobachtung veraltet sein.

**Unsicherheit.** Bereiche in eckigen Klammern sind 95-%-Intervalle aus 1.000 Bootstrap-Stichproben ganzer Zugfahrten, weil Prognosen für denselben Zug nicht unabhängig sind ([Evaluationsprotokoll](../EVAL_PROTOCOL.md)).

## Ergebnisse

### 1. Im Mittel unter zwei Minuten, weniger als halb so viel Fehler wie die einfachen Regeln

November 2026, 923.539 Prognosen aus 119.261 Zugfahrten ([EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md)):

| Verfahren | Mittlerer absoluter Fehler (Min.) | Innerhalb ±2 Min. | Innerhalb ±5 Min. |
|---|---|---|---|
| Fahrplan (keine Verspätung) | 4,67 [4,60; 4,75] | 65,0 % | 79,6 % |
| Persistenz (zuletzt beobachtete Verspätung) | 3,86 [3,79; 3,92] | 68,8 % | 83,1 % |
| **Prognose der DB** | **1,90 [1,86; 1,94]** | **84,2 %** | **91,3 %** |

Der größte Teil des Abstands zu den einfachen Regeln stammt von Zügen, die schon unterwegs sind: Die DB weiß, wo sie sind, während die letzte Beobachtung im Archiv Stunden alt sein kann.

### 2. Der Vorlauf entscheidet

| Vorlauf (Planankunft minus Prognosezeitpunkt) | Prognosen | Fehler der DB (Min.) | Fehler des Fahrplans (Min.) | DB innerhalb ±2 Min. |
|---|---|---|---|---|
| Überfällig (Planzeit schon vorbei) | 35.176 | 0,32 [0,24; 0,40] | 22,05 | 99,0 % |
| 0–15 Min. | 131.608 | 0,05 [0,03; 0,06] | 3,45 | 99,8 % |
| 15–30 Min. | 122.299 | 0,06 [0,05; 0,07] | 3,26 | 99,7 % |
| 30–60 Min. | 180.334 | 0,28 [0,25; 0,30] | 3,09 | 98,0 % |
| 60–120 Min. | 208.372 | 2,45 [2,38; 2,51] | 3,92 | 76,9 % |
| 120–240 Min. | 245.750 | 4,76 [4,65; 4,88] | 5,35 | 62,2 % |

In der ersten Stunde ist die DB nahezu exakt. Dieser Teil schmeichelt ihr. Bei so kurzem Vorlauf stammen Prognose und gemeldete Ankunft aus demselben System, und an Bahnhöfen ohne automatische Zugerkennung kann die gemeldete Ankunft die letzte Prognose sein. Jenseits einer Stunde zeigt sich das eigentliche Prognosekönnen: 2,45 Minuten bei ein bis zwei Stunden, 4,76 bei zwei bis vier, wo schon der Fahrplan allein 5,35 erreicht. Weit im Voraus sagt die DB meist „pünktlich“ voraus, solange ein Zug nicht schon verspätet ist.

### 3. Die DB schreibt fahrende Züge fort

| Zustand des Zuges zum Prognosezeitpunkt | Prognosen | Fehler der DB (Min.) | Fehler des Fahrplans (Min.) |
|---|---|---|---|
| Bereits unterwegs | 328.594 | 0,95 [0,90; 1,00] | 6,99 |
| Noch nicht am ersten Bahnhof abgefahren | 594.945 | 2,43 [2,37; 2,48] | 3,40 |

Für einen Zug, der noch nicht gestartet ist, ist die DB-Prognose kaum besser als der Fahrplan. Ihre Stärke ist es, eine bereits bestehende Verspätung fortzuschreiben.

### 4. Der Fernverkehr und seine Knoten sind die Schwachstelle, und die DB ist immer zu optimistisch

| Zuggattung | Prognosen | Fehler der DB (Min.) | Bias der DB (Min.) |
|---|---|---|---|
| IC | 6.443 | 7,05 [6,18; 7,94] | −6,42 |
| ICE | 30.399 | 6,44 [6,13; 6,76] | −5,56 |
| EC | 1.075 | 6,43 [5,26; 7,60] | −5,26 |
| RE | 189.741 | 2,86 [2,75; 2,98] | −2,60 |
| RB | 300.711 | 1,82 [1,75; 1,89] | −1,69 |
| S-Bahn | 378.601 | 0,89 [0,84; 0,93] | −0,77 |

Am schlechtesten ist die DB-Prognose an Fernverkehrsknoten auf stark belasteten Strecken:

- Frankfurt Flughafen Fernbahnhof, 7,40 Minuten;
- Dortmund, 6,72;
- Fulda, 6,58;
- Duisburg, 6,33;
- Hannover, 5,98.

<p align="center"><img src="../../assets/results-exp001-slices.svg" alt="Die DB-Prognose ist im Fernverkehr und an seinen Knoten am schlechtesten: IC 7,05, ICE 6,44 und Frankfurt Flughafen Fernbahnhof 7,40 Minuten MAE gegenüber 1,90 über alle Prognosen" width="100%"></p>

Ein negativer Bias heißt, dass die Prognose den Zug früher erwartet, als er ankommt. Er ist in allen 40 für November berichteten Teilmengen negativ: nach Vorlauf, Zuggattung, Bahnhof und Tagestyp.

### 5. Störungstage

An den acht am stärksten gestörten Tagen im November steigt der Fehler der DB von 1,80 [1,76; 1,84] auf 2,32 [2,19; 2,45] Minuten. Das ist das Viertel der Tage mit dem höchsten Anteil an Ankünften mit sechs oder mehr Minuten Verspätung. Ihr Vorsprung vor den einfachen Regeln bleibt an diesen Tagen bestehen.

### 6. September und Oktober: eher eine Warnung als ein Vergleich

Dieselbe Messung für September und Oktober ergibt einen deutlich kleineren Fehler: 1,23 [1,21; 1,24] und 1,32 [1,31; 1,34] Minuten, gegenüber 1,90 im November ([EXP-003](../experiments/EXP-003-does-the-gain-hold.md)). Es liegt nahe, das als Herbsteffekt zu lesen. Die Daten erlauben das nicht. Eine Prüfung des Archivs ([CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json)) betrachtet Züge, die mit mindestens drei Minuten Verspätung ankamen, zum Prognosezeitpunkt aber ihren ersten Bahnhof noch nicht verlassen hatten, ein bis zwei Stunden im Voraus. Im September stimmt die DB-Prognose bei 90,1 % von ihnen genau mit der später gemeldeten Verspätung überein, im Oktober bei 78,2 %, im November bei 7,3 %. Das kann keine Prognose wissen. In diesen Monaten ist die „tatsächliche“ Ankunft im Archiv meist die fortgeschriebene Prognose der DB selbst, bis zu zwei Stunden im Voraus. Das lässt die DB besser aussehen, als sie ist ([FAIL-025](../failures/FAIL-025-db-forecast-equals-reported-delay.md)). Das Archiv wurde in diesen Monaten auch häufiger abgefragt, 3,9- und 3,6-mal täglich gegenüber 3,0.

Was in allen drei Monaten gilt:

- die DB ist in der ersten Stunde nahezu exakt und zwei bis vier Stunden im Voraus am schwächsten (3,02, 3,14 und 4,76 Minuten);
- der Fernverkehr ist am schwierigsten;
- der Bias der DB ist in allen 51 Teilmengen auf Monatsebene negativ und in jedem Monat insgesamt.

### 7. Der Fehler ist teilweise systematisch: lässt er sich korrigieren?

Der Optimismus der DB ist so beständig, dass ein Modell ihn lernen kann. Ein Gradient-Boosting-Modell (LightGBM), das die DB-Prognose als Eingabe nimmt und korrigiert, wurde von September bis November Woche für Woche getestet; jede Woche wurde von einem Modell vorhergesagt, das nur auf früheren Wochen trainiert war ([EXP-003](../experiments/EXP-003-does-the-gain-hold.md)).

- **Es war in allen neun Testwochen besser als die DB-Prognose**, um 0,14 Minuten im September und Oktober und 0,15 im November, vor allem indem es den Optimismus korrigiert. Im November ging der Bias von −1,72 auf −1,13 Minuten zurück.
- **Der Gewinn entsteht ausschließlich bei langem Vorlauf.** Zwei bis vier Stunden im Voraus senkt das Modell den Fehler in jedem Monat um 0,39 bis 0,59 Minuten. In der ersten Stunde ist es in jedem Monat geringfügig schlechter als die DB. Zwischen einer und zwei Stunden hilft es nur im November.

<p align="center"><img src="../../assets/results-exp003-weeks.svg" alt="LightGBM schlägt die DB-Prognose in allen neun Testwochen von September bis November: gepaarte MAE-Differenz −0,14 im September und Oktober, −0,15 im November" width="100%"></p>

Ohne die DB-Prognose als Eingabe ist dasselbe Modell deutlich schlechter als die DB: 3,15 bis 3,38 Minuten gegenüber 1,18 bis 1,91 der DB in denselben Wochen ([EXP-004](../experiments/EXP-004-without-db-forecast.md)). Es schlägt das Fortschreiben der letzten Verspätung noch um etwa eine halbe Minute. Es erreicht aber nur etwa ein Fünftel (21,6 % [21,4; 21,9]) dessen, was das Modell mit DB-Prognose gegenüber dieser Regel gewinnt. Die DB-Prognose enthält Information, die das Archiv nicht nachbilden kann, vor allem, wo jeder Zug gerade ist. Nur zwei bis vier Stunden im Voraus und nur im November schlug das Modell ohne DB die DB, um 0,24 Minuten.

Die DB-Prognose ist also der richtige Ausgangspunkt, und ihr Optimismus bei langem Vorlauf ist die deutlichste Stelle, an der sie sich verbessern lässt.

## Was das nicht zeigt

- **Eine unabhängige Pünktlichkeitsmessung.** Die „tatsächliche“ Ankunft ist die von der DB gemeldete Zeit, gesehen in einem späteren Schnappschuss. Wo ein Bahnhof keine automatische Zugerkennung hat, kann diese Zeit selbst eine Schätzung sein. Das begünstigt die DB vor allem in der ersten Stunde, im September und Oktober bis zu zwei Stunden im Voraus (Abschnitt 6).
- **Jede Prognose der DB.** Gewertet werden nur Prognosen, deren Ankunft ein späterer Schnappschuss gesehen hat: 31 % der Kandidaten im November, 69 % im Oktober und 80 % im September. Eine Umgewichtung für November verschob den Fehler der DB von 1,90 auf 1,88 Minuten ([EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md)), korrigiert aber nur nach Vorlauf und prognostizierter Verspätung.
- **Jahreszeitliche Effekte.** Die drei Monate unterscheiden sich in der Jahreszeit, darin, wie oft das Archiv die DB abgefragt hat, und darin, wie oft die „tatsächliche“ Ankunft die Prognose der DB selbst ist. Ein Unterschied zwischen Monaten kann aus jedem davon stammen.
- **Winter oder den neuen Fahrplan.** Alle Daten liegen vor dem Fahrplanwechsel am 13./14. Dezember 2026.
- **Was Reisende gesehen haben.** Gemessen werden die Werte der API, nicht die Anzeige in Apps oder auf Bahnsteigen.
- **Ausfälle.** Ausgefallene Ankünfte sind nicht enthalten.
- **Exakte Intervalle.** Züge desselben Tages teilen Wetter und Störungen, und das Resampling ganzer Fahrten behandelt Tage als unabhängig. Die Intervalle sind daher etwas zu schmal.
- **Die Zeitumstellung.** Am 25. Oktober wurde die Uhr zurückgestellt. Die Zeitstempel sind Ortszeit, daher haben 268 Oktober-Prognosen, deren Vorlauf oder Ankunft in die doppelte Stunde fällt, einen Fehler von bis zu 60 Minuten. Sie bleiben enthalten.

## Quellen und Reproduktion

- **Daten:** [piebro/deutsche-bahn-data](https://huggingface.co/datasets/piebro/deutsche-bahn-data), Revision `c1d8050d…`, Daten der Deutschen Bahn AG unter CC BY 4.0. Die Fingerabdrücke stehen in der [Data Card](../DATA_CARD.md).
- **Zahlen:**
  - [EXP-001](../experiments/EXP-001-how-good-is-db-forecast.md) ([Ergebnisse](../../results/EXP-001.json)): November.
  - [EXP-003](../experiments/EXP-003-does-the-gain-hold.md) ([Ergebnisse](../../results/EXP-003.json)): September und Oktober, dazu der wöchentliche Vergleich.
  - [EXP-004](../experiments/EXP-004-without-db-forecast.md) ([Ergebnisse](../../results/EXP-004.json)): das Modell ohne DB-Prognose.
  - [CHECK-DB-EXACT](../../results/CHECK-DB-EXACT.json): die Prüfung auf Übereinstimmung.
  - Jede Ergebnisdatei nennt Code-Version, Daten-Fingerabdruck, Hardware und den Befehl, der sie erzeugt hat.
- **Nachrechnen:** `make setup data dataset eval` für November, dann `make cv-data cv` für September bis November.
