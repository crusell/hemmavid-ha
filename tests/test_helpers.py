"""Derived helpers: any window open, house summary."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant

from .conftest import make_entry


async def test_window_and_summary(hass: HomeAssistant, fake_session) -> None:
    hass.states.async_set("binary_sensor.kitchen_window", "off", {"device_class": "window", "friendly_name": "Kitchen window"})
    hass.states.async_set("binary_sensor.front_door", "on", {"device_class": "door", "friendly_name": "Front door"})
    hass.states.async_set("alarm_control_panel.home", "disarmed")
    hass.states.async_set("climate.living_room", "heat", {"current_temperature": 21})
    hass.states.async_set("climate.bedroom", "heat", {"current_temperature": 19.5})
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.hemmavid_any_window_open").state == "off"
    summary = hass.states.get("sensor.hemmavid_house_summary")
    assert json.loads(summary.state) == {"open": 1, "alarm": "disarmed", "avg_temp": 20.2}

    hass.states.async_set("binary_sensor.kitchen_window", "on", {"device_class": "window", "friendly_name": "Kitchen window"})
    await hass.async_block_till_done()
    window = hass.states.get("binary_sensor.hemmavid_any_window_open")
    assert window.state == "on"
    assert window.attributes["open"] == ["Kitchen window"]
    assert json.loads(hass.states.get("sensor.hemmavid_house_summary").state)["open"] == 2
    await hass.config_entries.async_unload(entry.entry_id)
