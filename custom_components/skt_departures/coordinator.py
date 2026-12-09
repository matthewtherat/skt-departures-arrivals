"""Fetch and combine the selected timetable and journey."""

from datetime import datetime, timedelta, timezone
import logging

from aiohttp import ClientError

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SktClient
from .const import DESTINATION_ID, LINE, MODE, STOP_ID, TERMINUS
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
            row, scheduled, predicted = min(matches, key=lambda match: match[2].astimezone(timezone.utc))
        except (ClientError, TimeoutError, ParseError) as err:
            raise UpdateFailed(f"Unable to fetch SKT timetable: {err}") from err
        result = {
            "scheduled": scheduled,
            "predicted": predicted,
            "delay": row.delay,
            "delay_minutes": row.delay_minutes,
            "journey_id": row.journey_id,
            "duration": None,
        }
        if destination_id := self.config.get(DESTINATION_ID):
            try:
                stops = await self.client.journey(row.journey_id)
                result["duration"] = journey_duration(stops, self.config[STOP_ID], destination_id)
            except (ClientError, TimeoutError, ParseError) as err:
                _LOGGER.warning("Unable to fetch SKT journey details: %s", err)
        return result
