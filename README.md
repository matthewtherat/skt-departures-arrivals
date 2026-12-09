# Szeged departures and arrivals

A custom Home Assistant integration for timetables from the SZKT xmap site.
Choose a stop, departures or arrivals, and a line and direction. For a departure,
you can also choose a downstream stop on the same journey.

The repository includes an SZKT wordmark-style icon in `icon.svg` and `icon.png`.

## Installation

Install this repository as a custom **Integration** repository in HACS, or copy
`custom_components/skt_departures` into your Home Assistant
`config/custom_components/` directory. Restart Home Assistant, then choose
**Settings → Devices & services → Add integration → Szeged departures and arrivals**.
Add the integration again for each stop, line, or direction you want to monitor.

The stop selector includes the site's stop IDs to distinguish stops with the
same name. Lines are selected from services currently returned for the stop;
if there are no services, try again when the timetable is available. To change
a selection, remove the entry and add it again.

## Sensors

Each entry provides the next departure or arrival timestamp, minutes until
that event, and an **On time status** sensor. The status is `Late` for a
reported positive delay, `On time` for a reported zero or negative delay, and
unknown when the timetable does not include a parseable delay. An optional
destination adds scheduled direct-journey duration and
an estimated destination arrival time. The integration polls every 60 seconds;
if there is no matching upcoming service, the sensors are unknown. Journey
estimates are unavailable if the selected destination is not on the next
journey. Transfers and journeys in reverse order are not supported.

The site sometimes returns a delay alongside a timetable row. A recognized
delay in minutes is added to the scheduled time; `has_reported_delay`,
`delay`, `delay_minutes`, and `scheduled_time` sensor attributes show its
source. When no delay is reported, the timestamp is **scheduled, not a live
prediction**. The destination estimate adds the scheduled journey duration to
that timestamp, assuming any reported delay remains unchanged; it does not
predict changes in traffic. The site's separately loaded live vehicle data has
not yet been verified and is not used.

The integration requires access from Home Assistant to
`http://xmap.szkt.hu` over unencrypted HTTP. Timetable times are interpreted in
the `Europe/Budapest` time zone. You can remove the old multiscrape sensor after
checking the new entities; it is not migrated automatically.
