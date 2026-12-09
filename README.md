# SZKT Megállóóra

A custom Home Assistant integration for timetables from the SZKT xmap site.
Choose a stop, departures or arrivals, and either **All lines** or a specific
line and direction. When the SKT source exposes multiple IDs for the same
physical stop, exact name-and-coordinate aliases are merged automatically. For a departure,
you can also choose an arrival stop downstream on the same journey.

The repository includes an SZKT wordmark-style icon in `icon.svg` and `icon.png`.

## Installation

Install this repository as a custom **Integration** repository in HACS, or copy
`custom_components/skt_departures` into your Home Assistant
`config/custom_components/` directory. Restart Home Assistant, then choose
**Settings → Devices & services → Add integration → SZKT Megállóóra**.
Add the integration again for each stop, line, or direction you want to monitor.

The stop selector includes the site's stop IDs to distinguish stops with the
same name. Lines are selected from services currently returned for the stop;
if there are no services, try again when the timetable is available. To change
a selection, remove the entry and add it again.

## Sensors

Each entry provides separate **1st departure**, **2nd departure**, and
**3rd departure** sensors. These names keep them ordered in Home Assistant
device screens, which generally sort entities alphabetically. The state of each sensor is its predicted
departure timestamp. Automation users can rely on these attributes:

- `slot`: `1st`, `2nd`, or `3rd`
- `departure_stop` and `departure_stop_id`
- `line`, `bus_number`, and `direction`
- `minutes_until`
- `scheduled_departure`, `scheduled_time`, `predicted_departure`, and `departure_time`
- `status`, `delay_minutes`, and `journey_id`
- `arrival_stop`, `arrival_stop_id`, and `estimated_arrival`
- `prediction_source` and vehicle position fields when available

The slots rotate together after each 60-second refresh. When the 1st trip
passes, 2nd becomes 1st, 3rd becomes 2nd, and the first newly available trip
becomes 3rd. The status is `Late` for a reported positive
delay, `On time` for a reported zero or negative delay, and `Unknown` when
no parseable delay is available. An optional arrival stop adds the scheduled
direct-journey duration from the departure stop and an estimated arrival time.
The **Scheduled segment duration** sensor shows the unsupplemented schedule.
The **Estimated arrival including delay** sensor starts from the 1st service's
predicted departure and adds the selected journey duration, counting delay once.
if there is no matching upcoming service, the sensors are unknown. Journey
estimates are unavailable if the selected arrival stop is not on the next
journey. Transfers and journeys in reverse order are not supported.

The site sometimes returns a delay alongside a timetable row. A recognized
delay in minutes is added to the scheduled time; `has_reported_delay`,
`delay`, `delay_minutes`, and `scheduled_time` sensor attributes show its
source. When no delay is reported, the timestamp is **scheduled, not a live
prediction**. The arrival estimate adds the scheduled journey duration to
that timestamp, assuming any reported delay remains unchanged; it does not
predict changes in traffic. The public page exposes `VehicleMonitoringSignalRURL` as empty and contains a
legacy private host at `10.0.11.10/PAX/DataServices/`. `/Home/BusInLineIndex`
has been checked for 119 bus and trolleybus journeys and returned `[]`, so live
vehicle positions are not currently available. The integration therefore uses
timetable delays only and labels this source as `timetable`. Live fields remain
null until a public vehicle feed is configured.

## Road and traffic estimates

When an arrival stop is selected, integration options can enable public OSRM
road routing. The integration sends the origin and arrival-stop coordinates from
the journey-detail response to OSRM and compares the resulting road duration
with the scheduled journey time. The estimated duration is the longer value,
plus an optional fixed traffic buffer from 0 to 60 minutes.

These values are exposed as `scheduled_duration`, `road_duration`,
`traffic_adjustment_minutes`, and `journey_prediction_source` attributes.
OSRM road duration is a route estimate, not live congestion data. Google Maps
Directions can provide `duration_in_traffic` with a Google API key, and TomTom
can provide live routing with a TomTom API key. Configure either provider under
**Configure → Live traffic provider**.

Both providers use car routing rather than SZKT vehicle-specific position data
and serve as road-traffic adjustments. They fall back to OSRM or the timetable
duration when the API key is missing or the provider request fails.

The fixed
traffic buffer is the conservative way to allow for actual road conditions;
it should be set manually for the user's normal route and time of day.

## Verify a journey ID

A journey ID is the numeric value passed to `GetTransDetail()` in the timetable
HTML. For example, `onclick="GetTransDetail('6453851')"` has journey ID
`6453851`. In browser Developer Tools, open **Network**, select a stop and line,
then click a currently active timetable row. Look for requests to
`/Intercity/TransDetailIndex` or `/Home/BusInLineIndex` and inspect the request
parameters and response. The expected stop-detail request is:

```bash
curl -sS -D - --max-time 20 \
  'http://xmap.szkt.hu/Intercity/TransDetailIndex?vehicleJournayRowId=6453851'
```

Replace `6453851` with a fresh ID from a scheduled or active trip. An empty
response or an empty data table means the site did not return detail for that
moment or journey. Try a currently active service and compare the HTTP status,
response size, and returned stop data before drawing a conclusion.

The integration requires access from Home Assistant to
`http://xmap.szkt.hu` over unencrypted HTTP. Timetable times are interpreted in
the `Europe/Budapest` time zone. You can remove the old multiscrape sensor after
checking the new entities; it is not migrated automatically.
