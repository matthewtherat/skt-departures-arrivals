# SZKT Megállóóra

A custom Home Assistant integration for timetables from the SZKT xmap site.
Choose a stop, departures or arrivals, and a line and direction. For a departure,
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

Each entry provides separate **Next departure**, **Following departure**, and
**Third departure** countdown sensors, plus the existing timestamp and status
sensors. Each departure sensor exposes bus/line, direction, scheduled and
predicted times, delay/status, journey ID, live vehicle fields, and a
prediction source. The countdown sensor state is the first matching service and exposes
`departure_stop`, `line`, `direction`, and `status` attributes plus a
`next_three` attribute containing minutes until departure, scheduled and
predicted times, status, delay, and journey ID. The status is `Late` for a
reported positive delay, `On time` for a reported zero or negative delay, and
unknown when the timetable does not include a parseable delay. An optional
arrival stop adds the scheduled direct-journey duration from the departure stop
and an estimated arrival time at that selected stop. The integration polls every 60 seconds;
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
