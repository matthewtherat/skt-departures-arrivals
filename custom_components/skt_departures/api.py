"""HTTP client for the SKT timetable."""

import asyncio
from datetime import datetime, timezone

from aiohttp import ClientSession

from .const import BASE_URL
from .parser import BoardRow, JourneyStop, LiveVehicle, Stop, parse_board, parse_journey, parse_live_vehicles, parse_stops


class SktClient:
    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def stops(self) -> list[Stop]:
        async with asyncio.timeout(20):
            async with self._session.get(f"{BASE_URL}/") as response:
                response.raise_for_status()
                return parse_stops(await response.text())

    async def board(self, stop_id: str, mode: str) -> list[BoardRow]:
        payload = {
            "Target": stop_id,
            "IsArrival": "1" if mode == "arrival" else "0",
            "StopPointSearchDate": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        }
        async with asyncio.timeout(20):
            async with self._session.post(f"{BASE_URL}/Intercity/LineIndex", data=payload) as response:
                response.raise_for_status()
                return parse_board(await response.text())

    async def live_vehicles(self, line: str, journey_id: str) -> list[LiveVehicle]:
        async with asyncio.timeout(20):
            async with self._session.get(
                f"{BASE_URL}/Home/BusInLineIndex",
                params={"lineCode": line, "vehicleJournayRowId": journey_id},
            ) as response:
                response.raise_for_status()
                return parse_live_vehicles(await response.text())

    async def journey(self, journey_id: str) -> list[JourneyStop]:
        async with asyncio.timeout(20):
            async with self._session.get(
                f"{BASE_URL}/Intercity/TransDetailIndex",
                params={"vehicleJournayRowId": journey_id},
            ) as response:
                response.raise_for_status()
                return parse_journey(await response.text())
