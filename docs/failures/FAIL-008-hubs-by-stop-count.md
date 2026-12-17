# FAIL-008: "Busiest hubs" by stop count picked S-Bahn trunk stations

- **Date:** 2026-12-17
- **Stage:** 1
- **Type:** wrong slice definition
- **Severity:** would have changed a reported number (hub slice)

## Symptom

The first hub list (top 20 stations by planned arrivals per day) began with Berlin Ostkreuz (1,635 per day), Berlin Friedrichstraße and München Donnersbergerbrücke: S-Bahn trunk stations, while Köln Hbf, Hamburg Hbf and Frankfurt (Main) Hbf were missing because their S-Bahn platforms have separate EVA numbers.

## How it was detected

Printing the hub names instead of only their EVA numbers.

## Root cause

Raw stop counts measure S-Bahn frequency, not where long-distance passengers change trains, and DB splits large stations into several EVA numbers.

## Fix

Hubs are the 20 stations with the most planned ICE/IC/EC arrivals per day, computed from the timetable only (never from outcomes): Hannover Hbf, Frankfurt Flughafen Fernbahnhof, Mannheim, Berlin Hbf, Frankfurt Hbf, Hamburg Hbf, Köln Hbf, Düsseldorf, Stuttgart, Erfurt, Augsburg, Berlin Südkreuz, Dortmund, Fulda, Duisburg, Hamburg-Harburg, Nürnberg, Kassel-Wilhelmshöhe, Göttingen, Leipzig.

## Prevention

The hub list is written into every dataset report ([DATASET-2026-11](../../results/DATASET-2026-11.json)) and slice tables show station names. The definition is in [EVAL_PROTOCOL](../EVAL_PROTOCOL.md).
