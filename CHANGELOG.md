# Changelog

## 1.0.5 — 2026-12-09

- Renamed the journey duration entity to **Scheduled segment duration**.
- Added **Estimated arrival including delay** for the 1st/next departure.
- Ensured timetable/live departure delay is applied once, not double-counted.

## 1.0.4 — 2026-12-09

- Merged exact duplicate stop IDs that share the same name and coordinates.
- Merged timetable boards across alias IDs and removed duplicate departures.
- Kept nearby or platform-specific stops separate, including Fecske variants.

## 1.0.3 — 2026-12-09

- Added an **All lines** stop option for mixed bus and trolleybus departures.
- Kept specific line/direction entries compatible with existing installations.
- Added mixed-line and Fecske stop coverage.

## 1.0.2 — 2026-12-09

- Renamed departure entities to **1st departure**, **2nd departure**, and **3rd departure**.
- Added explicit automation attributes: `bus_number`, `departure_time`, and `scheduled_time`.
- Improved attribute visibility and stable 1st/2nd/3rd slot values.

## 1.0.1 — 2026-12-09

- Changed Next, Following, and Later sensors to use the predicted departure timestamp as their state.
- Kept countdown, stop, line, direction, status, delay, journey, and arrival details in automation attributes.
- Renamed departure slots and removed duplicate legacy entities.

## 1.0.0 — 2026-12-09

- Renamed departure slots to **Next departure**, **Following departure**, and **Later departure**.
- Added stable automation attributes for line, direction, countdown, scheduled/predicted departure, delay, journey ID, and arrival estimate.
- Added automatic removal of legacy duplicate sensor entities.

## 1.0.0 — 2026-12-09

- Renamed the integration to **SZKT Megállóóra**.
- Added separate next-departure sensors for the next three matching services.
- Added timetable delay, journey duration, arrival-stop, and bus/departure attributes.
- Added SZKT live-vehicle polling with timetable fallback.
- Added OSRM road-routing estimates and a configurable traffic buffer.
- Added optional TomTom live traffic routing.
- Added HACS/HA integration artwork and human-readable release metadata.
