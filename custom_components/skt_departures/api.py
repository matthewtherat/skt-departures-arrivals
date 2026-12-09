"""HTTP client for the SKT timetable."""

import asyncio
from datetime import datetime, timezone

from aiohttp import ClientSession

from .const import BASE_URL, GOOGLE_DIRECTIONS_URL, ROUTING_URL, TOMTOM_ROUTING_URL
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

    async def route_duration(self, origin: JourneyStop, destination: JourneyStop) -> int | None:
        if origin.latitude is None or origin.longitude is None or destination.latitude is None or destination.longitude is None:
            return None
        coordinates = f"{origin.longitude},{origin.latitude};{destination.longitude},{destination.latitude}"
        async with asyncio.timeout(20):
            async with self._session.get(
                f"{ROUTING_URL}/route/v1/driving/{coordinates}",
                params={"overview": "false", "steps": "false"},
            ) as response:
                response.raise_for_status()
                payload = await response.json()
                routes = payload.get("routes") if isinstance(payload, dict) else None
                if not routes:
                    return None
                duration = routes[0].get("duration")
                return max(0, round(duration / 60)) if isinstance(duration, (int, float)) else None

    async def live_traffic_duration(self, origin: JourneyStop, destination: JourneyStop, api_key: str) -> int | None:
        if not api_key or origin.latitude is None or origin.longitude is None or destination.latitude is None or destination.longitude is None:
            return None
        locations = f"{origin.latitude},{origin.longitude}:{destination.latitude},{destination.longitude}"
        async with asyncio.timeout(20):
            async with self._session.get(
                f"{TOMTOM_ROUTING_URL}/routing/1/calculateRoute/{locations}/json",
                params={
                    "key": api_key,
                    "routeType": "fastest",
                    "traffic": "true",
                    "travelMode": "car",
                    "departAt": "now",
                },
            ) as response:
                response.raise_for_status()
                payload = await response.json()
                routes = payload.get("routes") if isinstance(payload, dict) else None
                if not routes:
                    return None
                summary = routes[0].get("summary")
                duration = summary.get("travelTimeInSeconds") if isinstance(summary, dict) else None
                return max(0, round(duration / 60)) if isinstance(duration, (int, float)) else None

    async def google_live_traffic_duration(self, origin: JourneyStop, destination: JourneyStop, api_key: str) -> int | None:
        if not api_key or origin.latitude is None or origin.longitude is None or destination.latitude is None or destination.longitude is None:
            return None
        async with asyncio.timeout(20):
            async with self._session.get(
                GOOGLE_DIRECTIONS_URL,
                params={
                    "origin": f"{origin.latitude},{origin.longitude}",
                    "destination": f"{destination.latitude},{destination.longitude}",
                    "mode": "driving",
                    "departure_time": "now",
                    "traffic_model": "best_guess",
                    "key": api_key,
                },
            ) as response:
                response.raise_for_status()
                payload = await response.json()
                routes = payload.get("routes") if isinstance(payload, dict) else None
                if payload.get("status") != "OK" or not routes:
                    return None
                legs = routes[0].get("legs") if isinstance(routes[0], dict) else None
                if not legs:
                    return None
                duration = legs[0].get("duration_in_traffic", {}).get("value")
                return max(0, round(duration / 60)) if isinstance(duration, (int, float)) else None

    async def journey(self, journey_id: str) -> list[JourneyStop]:
        async with asyncio.timeout(20):
            async with self._session.get(
                f"{BASE_URL}/Intercity/TransDetailIndex",
                params={"vehicleJournayRowId": journey_id},
            ) as response:
                response.raise_for_status()
                return parse_journey(await response.text())
