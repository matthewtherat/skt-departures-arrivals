"""Fetch and combine the selected timetable and journey."""

from datetime import datetime, timedelta, timezone
import logging

from aiohttp import ClientError

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SktClient
from .const import (ALL_LINES, DESTINATION_ID, DESTINATION_NAME, LINE, MODE, ROUTE_ESTIMATES, STOP_ID, STOP_IDS, TERMINUS,
                    GOOGLE_API_KEY, TOMTOM_API_KEY, TRAFFIC_BUFFER_MINUTES, TRAFFIC_PROVIDER,
                    TRAFFIC_PROVIDER_GOOGLE, TRAFFIC_PROVIDER_TOMTOM)
from .parser import ParseError, journey_duration, timed_rows

_LOGGER = logging.getLogger(__name__)


class SktCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, client: SktClient, data: dict) -> None:
        super().__init__(hass, _LOGGER, name="SKT timetable", update_interval=timedelta(seconds=60))
        self.client = client
        self.config = data

    async def _async_update_data(self):
        try:
            rows = []
            for stop_id in self.config.get(STOP_IDS, [self.config[STOP_ID]]):
                rows.extend(await self.client.board(stop_id, self.config[MODE]))
            unique_rows = {}
            for row in rows:
                unique_rows[(row.time, row.line, row.delay, row.terminus, row.journey_id)] = row
            rows = list(unique_rows.values())
            now = datetime.now(timezone.utc)
            matches = [
                (row, scheduled, predicted)
                for row, scheduled, predicted in timed_rows(rows, now)
                if (self.config[LINE] == ALL_LINES or row.line == self.config[LINE])
                and (self.config[TERMINUS] == ALL_LINES or row.terminus == self.config[TERMINUS])
                and predicted.astimezone(timezone.utc) >= now
            ]
            if not matches:
                return None
            matches = sorted(matches, key=lambda match: match[2].astimezone(timezone.utc))
            row, scheduled, predicted = matches[0]
        except (ClientError, TimeoutError, ParseError) as err:
            raise UpdateFailed(f"Unable to fetch SKT timetable: {err}") from err
        live_departures = []
        for match_row, match_scheduled, match_predicted in matches[:3]:
            live_delay = None
            live_source = "timetable"
            vehicles = []
            try:
                vehicles = await self.client.live_vehicles(match_row.line, match_row.journey_id)
                live_delays = [vehicle.delay_minutes for vehicle in vehicles if vehicle.delay_minutes is not None]
                if live_delays:
                    live_delay = live_delays[0]
                    live_source = "live"
            except (ClientError, TimeoutError, ParseError, TypeError) as err:
                _LOGGER.debug("Live vehicle details unavailable: %s", err)
            effective_delay = live_delay if live_delay is not None else match_row.delay_minutes
            effective_predicted = (
                match_scheduled.astimezone(timezone.utc)
                + timedelta(minutes=effective_delay or 0)
            ).astimezone(match_scheduled.tzinfo)
            live_departures.append({
                "row": match_row,
                "scheduled": match_scheduled,
                "predicted": effective_predicted,
                "delay_minutes": effective_delay,
                "prediction_source": live_source,
                "vehicles": vehicles,
            })

        first_live = live_departures[0] if live_departures else None
        result = {
            "scheduled": scheduled,
            "predicted": first_live["predicted"] if first_live else predicted,
            "delay": f"{first_live['delay_minutes']} perc" if first_live and first_live["delay_minutes"] is not None else row.delay,
            "delay_minutes": first_live["delay_minutes"] if first_live else row.delay_minutes,
            "journey_id": row.journey_id,
            "duration": None,
            "live_departures": live_departures,
            "next_three": [
                {
                    "scheduled": match_scheduled,
                    "predicted": match_predicted,
                    "delay": match_row.delay,
                    "delay_minutes": match_row.delay_minutes,
                    "journey_id": match_row.journey_id,
                }
                for match_row, match_scheduled, match_predicted in matches[:3]
            ],
        }
        if destination_id := self.config.get(DESTINATION_ID):
            try:
                stops = await self.client.journey(row.journey_id)
                scheduled_duration = journey_duration(stops, self.config[STOP_ID], destination_id)
                traffic_buffer = max(0, int(self.config.get(TRAFFIC_BUFFER_MINUTES, 0) or 0))
                road_duration = None
                live_traffic_duration = None
                origin = None
                arrival = None
                if self.config.get(ROUTE_ESTIMATES):
                    origin = next((stop for stop in stops if stop.id == self.config[STOP_ID]), None)
                    arrival = next((stop for stop in stops if stop.id == destination_id), None)
                    if origin and arrival:
                        road_duration = await self.client.route_duration(origin, arrival)
                if (
                    self.config.get(TRAFFIC_PROVIDER) == TRAFFIC_PROVIDER_GOOGLE
                    and self.config.get(GOOGLE_API_KEY)
                    and origin
                    and arrival
                ):
                    try:
                        live_traffic_duration = await self.client.google_live_traffic_duration(
                            origin,
                            arrival,
                            self.config[GOOGLE_API_KEY],
                        )
                    except (ClientError, TimeoutError, ParseError, ValueError) as err:
                        _LOGGER.debug("Google Maps live traffic unavailable: %s", err)

                if (
                    live_traffic_duration is None
                    and self.config.get(TRAFFIC_PROVIDER) == TRAFFIC_PROVIDER_TOMTOM
                    and self.config.get(TOMTOM_API_KEY)
                    and origin
                    and arrival
                ):
                    try:
                        live_traffic_duration = await self.client.live_traffic_duration(
                            origin,
                            arrival,
                            self.config[TOMTOM_API_KEY],
                        )
                    except (ClientError, TimeoutError, ParseError, ValueError) as err:
                        _LOGGER.debug("TomTom live traffic unavailable: %s", err)

                estimated_duration = scheduled_duration
                if live_traffic_duration is not None:
                    estimated_duration = live_traffic_duration
                elif road_duration is not None:
                    estimated_duration = max(scheduled_duration or 0, road_duration)
                if estimated_duration is not None:
                    estimated_duration += traffic_buffer
                result["duration"] = estimated_duration
                result["scheduled_duration"] = scheduled_duration
                result["road_duration"] = road_duration
                result["live_traffic_duration"] = live_traffic_duration
                result["traffic_adjustment_minutes"] = (
                    (estimated_duration - scheduled_duration)
                    if scheduled_duration is not None and estimated_duration is not None
                    else traffic_buffer
                )
                if live_traffic_duration is not None:
                    provider = "google" if self.config.get(TRAFFIC_PROVIDER) == TRAFFIC_PROVIDER_GOOGLE else "tomtom"
                    result["journey_prediction_source"] = f"live_traffic_{provider}"
                elif road_duration is not None:
                    result["journey_prediction_source"] = "road_route"
                else:
                    result["journey_prediction_source"] = "timetable"
                result["arrival_stop_id"] = destination_id
                result["arrival_stop_name"] = self.config.get(DESTINATION_NAME, "")
            except (ClientError, TimeoutError, ParseError) as err:
                _LOGGER.warning("Unable to fetch SKT journey details: %s", err)
        return result
