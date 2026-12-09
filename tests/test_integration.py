"""Focused tests for the SZKT timetable integration."""

from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import ClientConnectionError, ClientSession, web
import pytest

from custom_components.skt_departures.api import SktClient
from custom_components.skt_departures.config_flow import SktConfigFlow
from custom_components.skt_departures.const import ALL_LINES, DESTINATION_ID, LINE, MODE, STOP_ID, STOP_NAME, TERMINUS
from custom_components.skt_departures.coordinator import SktCoordinator
from custom_components.skt_departures.parser import (
    BoardRow, JourneyStop, LiveVehicle, ParseError, Stop, journey_duration, parse_board,
    parse_journey, parse_live_vehicles, parse_stops, timed_rows,
)
from custom_components.skt_departures.sensor import SktDepartureSensor, SktSensor

BOARD = """
<script>function GetTransDetail(id) {}</script>
<table id="stationLines"><thead><tr><th>Indul</th></tr></thead><tbody>
<tr class="odd low" onclick="GetTransDetail('6453851')">
<td class="time">09:06</td><td class="line">10</td><td class="delay">2 perc</td>
<td class="station">Tarj&#225;n, V&#237;ztorony t&#233;r</td></tr>
<tr onclick="GetTransDetail('6453691')"><td class="time">09:09</td>
<td class="line">8</td><td class="delay"></td><td class="station">Makkosh&#225;z</td></tr>
<tr onclick="GetTransDetail('6453852')"><td class="time">09:13</td>
<td class="line">10</td><td class="delay"></td><td class="station">Tarj&#225;n, V&#237;ztorony t&#233;r</td></tr>
<tr onclick="GetTransDetail('6453853')"><td class="time">09:21</td>
<td class="line">10</td><td class="delay"></td><td class="station">Tarj&#225;n, V&#237;ztorony t&#233;r</td></tr>
</tbody></table>
"""

JOURNEY = """
<div class="stationLinesDetails-infobox"><table><tr><td>ignored</td></tr></table></div>
<div class="stationLinesDetails-stations"><table>
<tr onclick="OnTransDetailClicked('1247')"><td class="time">09:06</td>
<td class="transDetailDelay delay"></td><td class="station">Klinik&#225;k</td></tr>
<tr onclick="OnTransDetailClicked('2901')"><td class="time">09:08</td>
<td class="transDetailDelay delay"></td><td class="station">Dugonics t&#233;r</td></tr>
<tr onclick="OnTransDetailClicked('2228')"><td class="time">09:19</td>
<td class="transDetailDelay delay"></td><td class="station">Tarj&#225;n</td></tr>
</table></div>
"""


def test_stop_alias_coordinates():
    stops = parse_stops('<script>var LocationList = [{"LocationId":"4501","value":"Bécsi krt.","Latitude":46.243485,"Longitude":20.1438},{"LocationId":"257","value":"Bécsi krt.","Latitude":46.243485,"Longitude":20.1438}];</script>')
    stop = stops[0]
    aliases = [candidate.id for candidate in stops if candidate.name == stop.name and round(candidate.latitude or 0, 5) == round(stop.latitude or 0, 5) and round(candidate.longitude or 0, 5) == round(stop.longitude or 0, 5)]
    assert aliases == ["4501", "257"]


def test_stop_list_and_missing_data():
    stops = parse_stops('<script>var LocationList = []; LocationList = [{"LocationId":"1247","value":"Klinikák"},{"LocationId":"42","value":"Klinikák"}];</script>')
    assert stops == [Stop("1247", "Klinikák"), Stop("42", "Klinikák")]
    with pytest.raises(ParseError):
        parse_stops("<html>error</html>")
    assert parse_live_vehicles("[]") == []
    assert parse_live_vehicles('[{"Latitude":46.25,"Longitude":20.15,"VehicleRegistrationNumber":"ABC-123","BusId":"42","Delay":3,"StopAreaName":"Test stop","StopPointRowId":"123"}]')[0] == LiveVehicle(
        latitude=46.25, longitude=20.15, registration_number="ABC-123", bus_id="42",
        delay_minutes=3, stop_area_row_id=None, stop_area_name="Test stop", stop_point_row_id="123",
    )


def test_timetable_and_journey_parsing():
    board = parse_board(BOARD)
    assert board[0] == BoardRow("09:06", "10", "2 perc", "Tarján, Víztorony tér", "6453851")
    assert board[0].delay_minutes == 2
    assert board[1].delay_minutes is None
    stops = parse_journey(JOURNEY)
    assert journey_duration(stops, "1247", "2228") == 13
    assert journey_duration(stops, "2228", "1247") is None
    assert journey_duration(stops, "1247", "missing") is None
    assert parse_board('<table id="stationLines"><tbody></tbody></table>') == []
    with pytest.raises(ParseError):
        parse_board("<html>error</html>")
    with pytest.raises(ParseError):
        parse_journey('<div class="stationLinesDetails-stations"><table></table></div>')


def test_midnight_and_delay():
    rows = [BoardRow("23:58", "10", "3 perc", "End", "1"), BoardRow("00:05", "10", "", "End", "2")]
    parsed = timed_rows(rows, datetime(2026, 12, 8, 22, 57, tzinfo=timezone.utc))
    assert parsed[0][2].isoformat() == "2026-12-09T00:01:00+01:00"
    assert parsed[1][1].isoformat() == "2026-12-09T00:05:00+01:00"
    assert timed_rows(rows[1:], datetime(2026, 12, 8, 22, 59, tzinfo=timezone.utc))[0][1].day == 9
    assert journey_duration([JourneyStop("a", "A", "23:58"), JourneyStop("b", "B", "00:05")], "a", "b") == 7


def test_all_lines_coordinator_matching():
    rows = parse_board("""
    <table id="stationLines"><tbody>
    <tr onclick="GetTransDetail('1')"><td class="time">09:00</td><td class="line">10</td><td class="station">Fecske</td></tr>
    <tr onclick="GetTransDetail('2')"><td class="time">09:02</td><td class="line">90</td><td class="station">Vasútállomás</td></tr>
    <tr onclick="GetTransDetail('3')"><td class="time">09:04</td><td class="line">10F</td><td class="station">Fecske</td></tr>
    </tbody></table>
    """)
    now = datetime(2026, 12, 9, 7, 55, tzinfo=timezone.utc)
    timed = timed_rows(rows, now)
    matches = [
        (row, scheduled, predicted)
        for row, scheduled, predicted in timed
        if (ALL_LINES == ALL_LINES or row.line == ALL_LINES)
        and (ALL_LINES == ALL_LINES or row.terminus == ALL_LINES)
        and predicted.astimezone(timezone.utc) >= now
    ]
    assert [row.line for row, _, _ in matches] == ["10", "90", "10F"]


def test_mixed_line_choices():
    html = """
    <table id="stationLines"><tbody>
    <tr onclick="GetTransDetail('1')"><td class="time">09:00</td><td class="line">10</td><td class="station">Fecske</td></tr>
    <tr onclick="GetTransDetail('2')"><td class="time">09:02</td><td class="line">10F</td><td class="station">Fecske</td></tr>
    <tr onclick="GetTransDetail('3')"><td class="time">09:04</td><td class="line">X10</td><td class="station">Fecske</td></tr>
    <tr onclick="GetTransDetail('4')"><td class="time">09:06</td><td class="line">90</td><td class="station">Vasútállomás</td></tr>
    </tbody></table>
    """
    rows = parse_board(html)
    choices = {(row.line, row.terminus): row.journey_id for row in reversed(rows)}
    assert set(choices) == {("10", "Fecske"), ("10F", "Fecske"), ("X10", "Fecske"), ("90", "Vasútállomás")}


@pytest.mark.asyncio
async def test_setup_choices_and_destination(monkeypatch):
    client = MagicMock()
    client.stops = AsyncMock(return_value=[Stop("1247", "Klinikák")])
    client.board = AsyncMock(return_value=parse_board(BOARD))
    client.journey = AsyncMock(return_value=parse_journey(JOURNEY))
    client.live_vehicles = AsyncMock(return_value=[])
    monkeypatch.setattr(SktConfigFlow, "_client", property(lambda _: client))
    flow = SktConfigFlow()
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    form = await flow.async_step_user()
    assert form["step_id"] == "user"
    form = await flow.async_step_user({STOP_ID: "1247", MODE: "departure"})
    assert form["step_id"] == "line"
    form = await flow.async_step_line({LINE: json.dumps(["10", "Tarján, Víztorony tér"], ensure_ascii=False)})
    assert form["step_id"] == "destination"
    result = await flow.async_step_destination({DESTINATION_ID: "2228"})
    assert result["type"] == "create_entry"
    assert result["data"][DESTINATION_ID] == "2228"
    assert result["data"][LINE] == "10"


@pytest.mark.asyncio
async def test_coordinator_selects_next_and_handles_failed_journey():
    client = MagicMock()
    client.board = AsyncMock(return_value=parse_board(BOARD))
    client.journey = AsyncMock(return_value=parse_journey(JOURNEY))
    client.live_vehicles = AsyncMock(return_value=[])
    config = {STOP_ID: "1247", STOP_NAME: "Klinikák", MODE: "departure", LINE: "10",
              TERMINUS: "Tarján, Víztorony tér", DESTINATION_ID: "2228"}
    coordinator = SktCoordinator(MagicMock(), client, config)
    with patch("custom_components.skt_departures.coordinator.datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 9, 8, 5, tzinfo=timezone.utc)
        data = await coordinator._async_update_data()
        assert data["duration"] == 13
        assert data["scheduled_duration"] == 13
        assert data["road_duration"] is None
        assert data["traffic_adjustment_minutes"] == 0
        assert data["journey_prediction_source"] == "timetable"
        assert data["arrival_stop_id"] == "2228"
        assert data["arrival_stop_name"] == ""
        assert data["predicted"].hour == 9 and data["predicted"].minute == 8
        assert [departure["journey_id"] for departure in data["next_three"]] == ["6453851", "6453852", "6453853"]
        client.journey.side_effect = ClientConnectionError("offline")
        data = await coordinator._async_update_data()
        assert data["duration"] is None
        assert data["journey_id"] == "6453851"


@pytest.mark.asyncio
async def test_http_requests_and_sensor_attributes(monkeypatch, unused_tcp_port):
    seen = {}

    async def home(request):
        return web.Response(text='LocationList = [{"LocationId":"1247","value":"Klinikák"}];')

    async def board(request):
        seen.update(await request.post())
        return web.Response(text=BOARD)

    async def journey(request):
        seen["journey"] = request.query["vehicleJournayRowId"]
        return web.Response(text=JOURNEY)

    async def live(request):
        seen["live"] = dict(request.query)
        return web.Response(text="[]")

    async def route(request):
        seen["route"] = request.match_info["coordinates"]
        return web.json_response({"routes": [{"duration": 900}]})

    async def google_route(request):
        seen["google"] = dict(request.query)
        return web.json_response({
            "status": "OK",
            "routes": [{"legs": [{"duration_in_traffic": {"value": 1200}}]}],
        })

    async def tomtom_route(request):
        seen["tomtom"] = dict(request.query)
        seen["tomtom_locations"] = request.match_info["locations"]
        return web.json_response({"routes": [{"summary": {"travelTimeInSeconds": 1080}}]})

    app = web.Application()
    app.router.add_get("/", home)
    app.router.add_post("/Intercity/LineIndex", board)
    app.router.add_get("/Intercity/TransDetailIndex", journey)
    app.router.add_get("/Home/BusInLineIndex", live)
    app.router.add_get("/route/v1/driving/{coordinates}", route)
    app.router.add_get("/routing/1/calculateRoute/{locations}/json", tomtom_route)
    app.router.add_get("/maps/api/directions/json", google_route)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", unused_tcp_port)
    await site.start()
    monkeypatch.setattr("custom_components.skt_departures.api.BASE_URL", f"http://127.0.0.1:{unused_tcp_port}")
    monkeypatch.setattr("custom_components.skt_departures.api.ROUTING_URL", f"http://127.0.0.1:{unused_tcp_port}")
    monkeypatch.setattr("custom_components.skt_departures.api.TOMTOM_ROUTING_URL", f"http://127.0.0.1:{unused_tcp_port}")
    monkeypatch.setattr("custom_components.skt_departures.api.GOOGLE_DIRECTIONS_URL", f"http://127.0.0.1:{unused_tcp_port}/maps/api/directions/json")
    try:
        async with ClientSession() as session:
            client = SktClient(session)
            assert (await client.stops())[0].id == "1247"
            assert (await client.board("1247", "arrival"))[0].line == "10"
            assert seen["Target"] == "1247" and seen["IsArrival"] == "1"
            assert seen["StopPointSearchDate"].endswith(".000Z")
            assert (await client.journey("6453851"))[-1].id == "2228"
            assert seen["journey"] == "6453851"
            assert await client.live_vehicles("90", "1101506") == []
            assert seen["live"] == {"lineCode": "90", "vehicleJournayRowId": "1101506"}
            assert await client.route_duration(
                JourneyStop("1247", "Start", "09:00", 46.25, 20.15),
                JourneyStop("2228", "End", "09:13", 46.26, 20.16),
            ) == 15
            assert seen["route"] == "20.15,46.25;20.16,46.26"
            assert await client.live_traffic_duration(
                JourneyStop("1247", "Start", "09:00", 46.25, 20.15),
                JourneyStop("2228", "End", "09:13", 46.26, 20.16),
                "test-key",
            ) == 18
            assert seen["tomtom_locations"] == "46.25,20.15:46.26,20.16"
            assert seen["tomtom"]["key"] == "test-key"
            assert seen["tomtom"]["traffic"] == "true"
            assert await client.google_live_traffic_duration(
                JourneyStop("1247", "Start", "09:00", 46.25, 20.15),
                JourneyStop("2228", "End", "09:13", 46.26, 20.16),
                "google-test-key",
            ) == 20
            assert seen["google"]["departure_time"] == "now"
            assert seen["google"]["traffic_model"] == "best_guess"
            assert seen["google"]["key"] == "google-test-key"
    finally:
        await runner.cleanup()

    entry = SimpleNamespace(entry_id="entry", title="Klinikák 10", data={
        STOP_ID: "1247", STOP_NAME: "Klinikák", MODE: "departure", LINE: "10",
        TERMINUS: "Tarján", DESTINATION_ID: "2228", "destination_name": "Tarján",
    })
    coordinator = MagicMock()
    coordinator.data = {
        "predicted": datetime(2026, 12, 9, 8, 8, tzinfo=timezone.utc),
        "scheduled": datetime(2026, 12, 9, 8, 6, tzinfo=timezone.utc),
        "delay": "2 perc", "delay_minutes": 2, "journey_id": "6453851", "duration": 13,
        "scheduled_duration": 13, "road_duration": None,
        "traffic_adjustment_minutes": 0, "journey_prediction_source": "timetable",
    }
    coordinator.data["live_departures"] = [
        {"row": BoardRow("09:06", "10", "2 perc", "Tarján", "6453851"),
         "scheduled": datetime(2026, 12, 9, 8, 6, tzinfo=timezone.utc),
         "predicted": datetime(2026, 12, 9, 8, 8, tzinfo=timezone.utc),
         "delay_minutes": 2, "prediction_source": "timetable", "vehicles": []},
    ]
    departure = SktDepartureSensor(coordinator, entry, 0)
    with patch("custom_components.skt_departures.sensor.dt_util.utcnow", return_value=datetime(2026, 12, 9, 8, 5, tzinfo=timezone.utc)):
        assert departure.native_value == datetime(2026, 12, 9, 8, 8, tzinfo=timezone.utc)
        assert departure.extra_state_attributes["slot"] == "1st"
        assert departure.extra_state_attributes["line"] == "10"
        assert departure.extra_state_attributes["bus_number"] == "10"
        assert departure.extra_state_attributes["departure_time"] == "2026-12-09T08:08:00+00:00"
        assert departure.extra_state_attributes["direction"] == "Tarján"
        assert departure.extra_state_attributes["delay_minutes"] == 2
        assert departure.extra_state_attributes["prediction_source"] == "timetable"

    coordinator.data["next_three"] = [
        {"scheduled": datetime(2026, 12, 9, 8, 6, tzinfo=timezone.utc),
         "predicted": datetime(2026, 12, 9, 8, 8, tzinfo=timezone.utc),
         "delay": "2 perc", "delay_minutes": 2, "journey_id": "6453851"},
        {"scheduled": datetime(2026, 12, 9, 8, 9, tzinfo=timezone.utc),
         "predicted": datetime(2026, 12, 9, 8, 9, tzinfo=timezone.utc),
         "delay": "", "delay_minutes": None, "journey_id": "6453691"},
    ]
    departures = SktSensor(coordinator, entry, "departures")
    with patch("custom_components.skt_departures.sensor.dt_util.utcnow", return_value=datetime(2026, 12, 9, 8, 5, tzinfo=timezone.utc)):
        assert departures.native_value == 3
        assert departures.extra_state_attributes["departure_stop"] == "Klinikák"
        assert departures.extra_state_attributes["direction"] == "Tarján"
        assert departures.extra_state_attributes["status"] == "Late"
        assert [departure["journey_id"] for departure in departures.extra_state_attributes["next_three"]] == ["6453851", "6453691"]
        assert [departure["minutes_until"] for departure in departures.extra_state_attributes["next_three"]] == [3, 4]
    sensor = SktSensor(coordinator, entry, "arrival")
    assert sensor.native_value == datetime(2026, 12, 9, 8, 21, tzinfo=timezone.utc)
    assert sensor.extra_state_attributes["has_reported_delay"] is True
    assert sensor.extra_state_attributes["arrival_stop_id"] == "2228"
    assert sensor.extra_state_attributes["arrival_stop_name"] == "Tarján"
    duration = SktSensor(coordinator, entry, "duration")
    assert duration.native_value == 13
    delayed = SktSensor(coordinator, entry, "arrival_delayed")
    assert delayed.native_value == datetime(2026, 12, 9, 8, 21, tzinfo=timezone.utc)
    assert sensor.extra_state_attributes["scheduled_duration"] == 13
    assert sensor.extra_state_attributes["journey_prediction_source"] == "timetable"
    status = SktSensor(coordinator, entry, "status")
    assert status.native_value == "Late"
    assert status.icon == "mdi:clock-alert-outline"
    coordinator.data["delay_minutes"] = 0
    assert status.native_value == "On time"
    assert status.icon == "mdi:clock-check-outline"
    coordinator.data["delay_minutes"] = None
    assert status.native_value is None
    assert status.icon == "mdi:clock-outline"
    coordinator.data["duration"] = None
    assert sensor.native_value is None
