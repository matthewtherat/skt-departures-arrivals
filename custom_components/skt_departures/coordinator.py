"""Fetch and combine the selected timetable and journey."""

from datetime import datetime, timedelta, timezone
import logging

from aiohttp import ClientError

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SktClient
from .const import DESTINATION_ID, DESTINATION_NAME, LINE, MODE, STOP_ID, TERMINUS
from .parser import ParseError, journey_duration, timed_rows

_LOGGER = logging.getLogger(__name__)


class SktCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, client: SktClient, data: dict) -> None:
        super().__init__(hass, _LOGGER, name="SKT timetable", update_interval=timedelta(seconds=60))
        self.client = client
        self.config = data

    async def _async_update_data(self):
        try:
            rows = await self.client.board(self.config[STOP_ID], self.config[MODE])
            now = datetime.now(timezone.utc)
            matches = [
                (row, scheduled, predicted)
                for row, scheduled, predicted in timed_rows(rows, now)
                if row.line == self.config[LINE]
                and row.terminus == self.config[TERMINUS]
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
                result["duration"] = journey_duration(stops, self.config[STOP_ID], destination_id)
                result["arrival_stop_id"] = destination_id
                result["arrival_stop_name"] = self.config.get(DESTINATION_NAME, "")
            except (ClientError, TimeoutError, ParseError) as err:
                _LOGGER.warning("Unable to fetch SKT journey details: %s", err)
        return result
