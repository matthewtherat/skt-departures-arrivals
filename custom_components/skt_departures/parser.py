"""Parse the timetable pages returned by the SKT site."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
from zoneinfo import ZoneInfo

SZEGED_TIME = ZoneInfo("Europe/Budapest")
_ID = re.compile(r"(?:GetTransDetail|OnTransDetailClicked)\s*\(\s*['\"](\d+)['\"]\s*\)")
_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})$")
_DELAY = re.compile(r"^([+-]?\d+)\s*perc$", re.IGNORECASE)


class ParseError(ValueError):
    """The site returned an unexpected page."""


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class BoardRow:
    time: str
    line: str
    delay: str
    terminus: str
    journey_id: str

    @property
    def delay_minutes(self) -> int | None:
        match = _DELAY.fullmatch(self.delay.strip())
        return int(match.group(1)) if match else None


@dataclass(frozen=True)
class LiveVehicle:
    latitude: float | None = None
    longitude: float | None = None
    registration_number: str | None = None
    bus_id: str | None = None
    delay_minutes: int | None = None
    stop_area_row_id: str | None = None
    stop_area_name: str | None = None
    stop_point_row_id: str | None = None


@dataclass(frozen=True)
class JourneyStop:
    id: str
    name: str
    time: str
    latitude: float | None = None
    longitude: float | None = None


def parse_stops(html: str) -> list[Stop]:
    """Read the same stop list used by the site's autocomplete."""
    match = re.search(r"\bLocationList\s*=\s*(\[\s*\{.*?\}\s*\])\s*;", html, re.DOTALL)
    if not match:
        raise ParseError("Stop list not found")
    try:
        raw = json.loads(match.group(1))
        stops = [Stop(str(item["LocationId"]), item["value"]) for item in raw]
        if not stops or any(not stop.id or not isinstance(stop.name, str) or not stop.name for stop in stops):
            raise ValueError("Invalid stop")
        return stops
    except (ValueError, KeyError, TypeError) as err:
        raise ParseError("Invalid stop list") from err


class _TableParser(HTMLParser):
    """Extract rows and cell text from one known timetable table."""

    def __init__(self, *, board: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.board = board
        self.depth = 0
        self.in_container = False
        self.container_depth = 0
        self.found = False
        self.row: dict[str, str] | None = None
        self.cell: str | None = None
        self.parts: list[str] = []
        self.rows: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        classes = (attrs_dict.get("class") or "").split()
        if not self.board and tag == "div" and "stationLinesDetails-stations" in classes:
            self.in_container = True
            self.container_depth = 1
        elif self.in_container and tag == "div":
            self.container_depth += 1
        if tag == "table":
            if self.depth:
                self.depth += 1
            elif (self.board and attrs_dict.get("id") == "stationLines") or (not self.board and self.in_container):
                self.depth = 1
                self.found = True
        if self.depth == 1 and tag == "tr":
            match = _ID.search(attrs_dict.get("onclick") or "")
            self.row = {"id": match.group(1) if match else ""}
        elif self.depth == 1 and self.row is not None and tag == "td":
            self.cell = next((name for name in ("time", "line", "delay", "station") if name in classes), None)
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self.depth == 1 and tag == "td" and self.cell is not None:
            if self.row is not None:
                self.row[self.cell] = "".join(self.parts).strip()
            self.cell = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            if any(key in self.row for key in ("time", "line", "station")):
                self.rows.append(self.row)
            self.row = None
        if tag == "table" and self.depth:
            self.depth -= 1
        if tag == "div" and self.in_container:
            self.container_depth -= 1
            if not self.container_depth:
                self.in_container = False


def _check_time(value: str) -> None:
    match = _CLOCK.fullmatch(value)
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ParseError(f"Invalid timetable time: {value!r}")


def parse_board(html: str) -> list[BoardRow]:
    parser = _TableParser(board=True)
    parser.feed(html)
    if not parser.found:
        raise ParseError("Timetable table not found")
    rows = []
    for row in parser.rows:
        if not all(row.get(key) for key in ("id", "time", "line", "station")):
            raise ParseError("Incomplete timetable row")
        _check_time(row["time"])
        rows.append(BoardRow(row["time"], row["line"], row.get("delay", ""), row["station"], row["id"]))
    return rows


def parse_live_vehicles(content: str) -> list[LiveVehicle]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []

    vehicles = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        def number(key: str) -> float | None:
            value = item.get(key)
            return float(value) if isinstance(value, (int, float)) else None
        def integer(key: str) -> int | None:
            value = item.get(key)
            if isinstance(value, int):
                return value
            if isinstance(value, str) and value.lstrip("+-").isdigit():
                return int(value)
            return None
        vehicles.append(LiveVehicle(
            latitude=number("Latitude") if "Latitude" in item else number("latitude"),
            longitude=number("Longitude") if "Longitude" in item else number("longitude"),
            registration_number=item.get("VehicleRegistrationNumber") or item.get("registration_number") or item.get("DisplayCode"),
            bus_id=item.get("BusId") or item.get("bus_id") or item.get("UniqueId"),
            delay_minutes=integer("Delay") if "Delay" in item else integer("delay"),
            stop_area_row_id=item.get("StopAreaRowId") or item.get("stop_area_row_id"),
            stop_area_name=item.get("StopAreaName") or item.get("stop_area_name"),
            stop_point_row_id=item.get("StopPointRowId") or item.get("stop_point_row_id"),
        ))
    return vehicles


def parse_journey(html: str) -> list[JourneyStop]:
    parser = _TableParser(board=False)
    parser.feed(html)
    if not parser.found:
        raise ParseError("Journey stop table not found")
    coordinates = {}
    match = re.search(r"\bTransDetailStops\s*=\s*(\[.*?\])\s*;", html, re.DOTALL)
    if match:
        try:
            for item in json.loads(match.group(1)):
                location_id = str(item.get("LocationId", ""))
                latitude = item.get("Latitude")
                longitude = item.get("Longitude")
                if location_id:
                    coordinates[location_id] = (
                        float(latitude) if isinstance(latitude, (int, float)) else None,
                        float(longitude) if isinstance(longitude, (int, float)) else None,
                    )
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    stops = []
    for row in parser.rows:
        if not all(row.get(key) for key in ("id", "time", "station")):
            raise ParseError("Incomplete journey stop")
        _check_time(row["time"])
        latitude, longitude = coordinates.get(row["id"], (None, None))
        stops.append(JourneyStop(row["id"], row["station"], row["time"], latitude, longitude))
    if not stops:
        raise ParseError("Journey has no stops")
    return stops


def timed_rows(rows: list[BoardRow], now: datetime) -> list[tuple[BoardRow, datetime, datetime]]:
    """Attach the Szeged date and known delays to ordered board rows."""
    day = now.astimezone(SZEGED_TIME).date()
    previous_minutes = None
    result = []
    for row in rows:
        hour, minute = map(int, row.time.split(":"))
        minutes = hour * 60 + minute
        if previous_minutes is None:
            local_now = now.astimezone(SZEGED_TIME)
            if local_now.hour * 60 + local_now.minute - minutes > 12 * 60:
                day += timedelta(days=1)
        elif previous_minutes - minutes > 12 * 60:
            day += timedelta(days=1)
        previous_minutes = minutes
        scheduled = datetime(day.year, day.month, day.day, hour, minute, tzinfo=SZEGED_TIME)
        predicted = (scheduled.astimezone(timezone.utc) + timedelta(minutes=row.delay_minutes or 0)).astimezone(SZEGED_TIME)
        result.append((row, scheduled, predicted))
    return result


def journey_duration(stops: list[JourneyStop], origin_id: str, destination_id: str) -> int | None:
    """Return scheduled minutes between the first origin and subsequent destination."""
    origin = None
    for stop in stops:
        hour, minute = map(int, stop.time.split(":"))
        current = hour * 60 + minute
        if origin is None and stop.id == origin_id:
            origin = current
        elif origin is not None and stop.id == destination_id:
            return (current - origin) % (24 * 60)
    return None
