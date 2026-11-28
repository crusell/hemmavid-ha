"""The WebSocket bridge: only selected entities and allowlisted attributes leave; reconnects; commands."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import async_capture_events, async_mock_service

from homeassistant.core import HomeAssistant

from custom_components.hemmavid.bridge import backoff_delay
from custom_components.hemmavid.const import CLOSE_REPLACED, CLOSE_REVOKED, CONF_TOKEN, SNAPSHOT_CHUNK

from .conftest import WS_URL, FakeWS, make_entry


async def _setup(hass: HomeAssistant, fake_session, options, *results):
    fake_session.results.extend(results)
    entry = make_entry(options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _until(cond, timeout: float = 2) -> None:
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


async def test_only_selected_entities_and_allowlisted_attributes_leave(hass: HomeAssistant, fake_session) -> None:
    hass.states.async_set(
        "person.alex",
        "not_home",
        {"friendly_name": "Alex", "latitude": 59.4, "longitude": 18.2, "gps_accuracy": 12, "entity_picture": "/p.png", "user_id": "u1"},
    )
    hass.states.async_set("lock.front_door", "locked", {"friendly_name": "Front door", "code_format": "number"})
    hass.states.async_set("sensor.secret", "42", {"friendly_name": "Secret"})
    ws = FakeWS()
    entry = await _setup(
        hass, fake_session, {"entities": ["person.alex", "lock.front_door"], "commands": ["lock.lock"]}, ws
    )
    assert fake_session.calls[0]["url"] == WS_URL
    assert fake_session.calls[0]["headers"] == {"Authorization": "Bearer hvb_old"}

    hello = await ws.wait_for("hello")
    assert hello["commands"] == ["lock.lock"]
    snapshot = await ws.wait_for("snapshot")
    states = {s["entity_id"]: s for s in snapshot["states"]}
    assert set(states) == {"person.alex", "lock.front_door"}
    assert states["person.alex"]["attributes"] == {
        "friendly_name": "Alex",
        "latitude": 59.4,
        "longitude": 18.2,
        "gps_accuracy": 12,
    }
    assert states["lock.front_door"]["attributes"] == {}
    assert entry.runtime_data.connected

    hass.states.async_set("sensor.secret", "43")
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex", "entity_picture": "/p.png"})
    await hass.async_block_till_done()
    await ws.wait_for("state")
    assert [(m["entity_id"], m["state"], m["attributes"]) for m in ws.of_type("state")] == [
        ("person.alex", "home", {"friendly_name": "Alex"})
    ]
    await hass.config_entries.async_unload(entry.entry_id)


def test_backoff_doubles_with_jitter_and_caps() -> None:
    mid = lambda: 0.5  # noqa: E731 - no jitter
    assert [backoff_delay(n, mid) for n in range(10)] == [1, 2, 4, 8, 16, 32, 64, 128, 256, 300]
    assert backoff_delay(50, mid) == 300
    assert backoff_delay(0, lambda: 0.0) == pytest.approx(0.8)
    assert backoff_delay(0, lambda: 1.0) == pytest.approx(1.2)


async def test_reconnects_after_errors_and_drops_but_not_after_revoke(hass: HomeAssistant, fake_session) -> None:
    first, second = FakeWS(), FakeWS()
    delays: list[int] = []

    def fake_delay(attempt: int) -> float:
        delays.append(attempt)
        return 0

    with patch("custom_components.hemmavid.bridge.backoff_delay", side_effect=fake_delay):
        entry = await _setup(
            hass,
            fake_session,
            {},
            aiohttp.ClientConnectionError("down"),
            aiohttp.ClientConnectionError("still down"),
            first,
            second,
        )
        await first.wait_for("hello")
        # Two failures back off with growing attempts; a successful connect resets it.
        assert delays == [0, 1]
        first.server_close(CLOSE_REPLACED)
        await second.wait_for("hello")
        assert delays == [0, 1, 0]
        second.server_close(CLOSE_REVOKED)
        await _until(lambda: entry.runtime_data.revoked)
        await asyncio.sleep(0.05)
        assert len(fake_session.calls) == 4
        assert not entry.runtime_data.connected
    await hass.config_entries.async_unload(entry.entry_id)


async def test_rejected_token_stops_reconnecting(hass: HomeAssistant, fake_session) -> None:
    err = aiohttp.WSServerHandshakeError(request_info=None, history=(), status=401)
    entry = await _setup(hass, fake_session, {}, err)
    await _until(lambda: entry.runtime_data.revoked)
    assert len(fake_session.calls) == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_heartbeat_every_interval(hass: HomeAssistant, fake_session) -> None:
    ws = FakeWS()
    with patch("custom_components.hemmavid.bridge.HEARTBEAT_S", 0.01):
        entry = await _setup(hass, fake_session, {}, ws)
        await ws.wait_for("ping")
    await hass.config_entries.async_unload(entry.entry_id)


async def test_commands_run_only_from_the_menu_and_are_logged(hass: HomeAssistant, fake_session) -> None:
    calls = async_mock_service(hass, "lock", "lock")
    disarms = async_mock_service(hass, "alarm_control_panel", "alarm_disarm")
    logbook = async_capture_events(hass, "logbook_entry")
    ws = FakeWS()
    entry = await _setup(
        hass,
        fake_session,
        {
            "entities": ["lock.front_door", "alarm_control_panel.home"],
            "commands": ["lock.lock", "alarm_control_panel.disarm"],
        },
        ws,
    )
    await ws.wait_for("snapshot")
    ws.push({"type": "command", "id": "c1", "service": "lock.lock", "entity_id": "lock.front_door", "data": {}, "actor": "Alex"})
    ws.push({"type": "command", "id": "c2", "service": "lock.unlock", "entity_id": "lock.front_door", "data": {}, "actor": "Alex"})
    ws.push({"type": "command", "id": "c3", "service": "lock.lock", "entity_id": "lock.back_door", "data": {}, "actor": "Alex"})
    ws.push({"type": "command", "id": "c4", "service": "alarm_control_panel.disarm", "entity_id": "alarm_control_panel.home", "data": {}, "actor": "Alex"})
    ws.push({"type": "command", "id": "c5", "service": "lock.lock", "entity_id": "lock.front_door", "data": {"code": "1234"}, "actor": "Alex"})
    ws.push({"type": "command", "id": "c6", "service": "homeassistant.restart", "entity_id": "lock.front_door", "data": {}, "actor": "Alex"})
    await _until(lambda: len(ws.of_type("ack")) == 6)
    acks = {a["id"]: (a["ok"], a.get("error")) for a in ws.of_type("ack")}
    assert acks == {
        "c1": (True, None),
        "c2": (False, "not_enabled"),
        "c3": (False, "entity_not_allowed"),
        "c4": (False, "disarm_not_allowed"),
        "c5": (False, "data_not_allowed"),
        "c6": (False, "unknown_service"),
    }
    assert len(calls) == 1 and calls[0].data == {"entity_id": "lock.front_door"}
    assert disarms == []
    assert len(logbook) == 6
    assert logbook[0].data["message"] == "Alex: lock.lock (done)"
    assert logbook[0].data["entity_id"] == "lock.front_door"
    assert logbook[3].data["message"] == "Alex: alarm_control_panel.disarm (refused: disarm_not_allowed)"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_rotate_stores_the_new_token_without_reconnecting(hass: HomeAssistant, fake_session) -> None:
    ws = FakeWS()
    entry = await _setup(hass, fake_session, {}, ws)
    bridge = entry.runtime_data
    await ws.wait_for("snapshot")
    ws.push({"type": "rotate", "id": "r1", "token": "hvb_rotated"})
    ack = await ws.wait_for("ack")
    assert ack == {"type": "ack", "id": "r1", "ok": True}
    assert entry.data[CONF_TOKEN] == "hvb_rotated"
    await hass.async_block_till_done()
    assert entry.runtime_data is bridge and bridge.connected
    await hass.config_entries.async_unload(entry.entry_id)


async def test_consent_round_trip(hass: HomeAssistant, fake_session) -> None:
    ws = FakeWS()
    entry = await _setup(hass, fake_session, {}, ws)
    await ws.wait_for("snapshot")
    task = hass.async_create_task(entry.runtime_data.async_consent(["person.alex"]))
    req = await ws.wait_for("consent")
    assert req["entity_ids"] == ["person.alex"]
    ws.push({"type": "consent_result", "id": req["id"], "results": {"person.alex": {"status": "allowed"}}})
    assert await task == {"person.alex": {"status": "allowed"}}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_malformed_consent_answer_is_no_answer(hass: HomeAssistant, fake_session) -> None:
    ws = FakeWS()
    entry = await _setup(hass, fake_session, {}, ws)
    await ws.wait_for("snapshot")
    task = hass.async_create_task(entry.runtime_data.async_consent(["person.alex"]))
    req = await ws.wait_for("consent")
    ws.push({"type": "consent_result", "id": req["id"], "results": ["allowed"]})
    assert await task is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_large_snapshot_goes_in_chunks(hass: HomeAssistant, fake_session) -> None:
    ids = [f"sensor.s_{i}" for i in range(SNAPSHOT_CHUNK + 5)]
    for i, e in enumerate(ids):
        hass.states.async_set(e, str(i))
    ws = FakeWS()
    await _setup(hass, fake_session, {"entities": ids, "commands": []}, ws)
    await ws.wait_for("snapshot")
    await _until(lambda: len(ws.of_type("snapshot")) == 2)
    chunks = ws.of_type("snapshot")
    assert [len(c["states"]) for c in chunks] == [SNAPSHOT_CHUNK, 5]
    assert len({c["id"] for c in chunks}) == 2
    assert sorted(s["entity_id"] for c in chunks for s in c["states"]) == sorted(ids)
