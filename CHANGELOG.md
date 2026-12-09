# Changelog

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
