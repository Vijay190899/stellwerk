# Glossary (Deutsch – English)

| Deutsch | English | Meaning in Stellwerk |
|---|---|---|
| Stellwerk | signal box, interlocking | The installation that sets points and signals; the project's name |
| Fahrplan | timetable | Planned times; in data: `planned_arrival`, GTFS `stop_times.txt` |
| Fahrplanwechsel | timetable change | Annual change on the second Sunday of December (13/14 Dec 2026); the first drift event for stage 4 |
| Verspätung | delay | Arrival delay in minutes, the target |
| Prognose | forecast | DB's predicted time (`ct`, "changed time") in a snapshot |
| Ankunft / Abfahrt | arrival / departure | `ar` / `dp` events in the DB Timetables API |
| Halt | stop | One stop of a train ride at one station |
| Zusatzhalt | additional stop | Stop not in the plan (`is_additional_stop`) |
| Ausfall | cancellation | Excluded from the regression target |
| Ersatzzug | replacement train | `is_replacement_train` |
| Anschluss | connection | Changing trains; connection probability is planned for stage 3 |
| Umstiegszeit | transfer time | Minimum time needed to change trains at a station |
| Bahnhof / Hauptbahnhof (Hbf) | station / main station | Identified by EVA number in DB data, by `stop_id` in GTFS |
| EVA-Nummer | EVA number | DB's station identifier (e.g. 8000207 Köln Hbf) |
| Zugnummer | train number | `train_number`; with type and date identifies a ride |
| Zuglauf / Fahrt | train ride, run | One train on one day; Stellwerk's bootstrap cluster (`ride_key`) |
| Fernverkehr (ICE, IC, EC) | long-distance traffic | Category slices ICE, IC, EC; hubs are ranked by these arrivals |
| Regionalverkehr (RE, RB) | regional traffic | Category slices RE, RB |
| S-Bahn | suburban rail | Category slice S |
| Pünktlichkeit | punctuality | DB counts a stop as punctual if less than 6 minutes late |
| Störung | disruption | Disrupted day: top-quartile share of arrivals ≥ 6 min late |
| Strecke / Korridor | line / corridor | Edges of the planned GNN graph |
| Gleis | platform, track | Platform changes are in the change snapshots, not used yet |
