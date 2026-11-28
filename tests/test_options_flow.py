"""Options flow: whitelist per domain, person consent, command menu."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import FakeWS, make_entry


async def _setup(hass: HomeAssistant, fake_session, consent):
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex"})
    hass.states.async_set("person.robin", "home", {"friendly_name": "Robin"})
    hass.states.async_set("person.guest", "home", {"friendly_name": "Guest"})
    hass.states.async_set("sensor.outdoor_temperature", "4.5")
    fake_session.results.append(FakeWS())
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.async_consent = AsyncMock(return_value=consent)
    return entry


def _selector(result, key):
    for marker, selector in result["data_schema"].schema.items():
        if str(marker) == key:
            return selector
    raise KeyError(key)


CONSENT = {
    "person.alex": {"status": "allowed"},
    "person.robin": {"status": "not_consented", "name": "Robin"},
    "person.guest": {"status": "unmapped"},
}


async def test_whitelist_and_commands_saved(hass: HomeAssistant, fake_session) -> None:
    entry = await _setup(hass, fake_session, CONSENT)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    # One multi-select per domain, nothing pre-selected.
    assert _selector(result, "entities_sensor").config["multiple"] is True
    assert _selector(result, "entities_sensor").config["domain"] == ["sensor"]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"entities_person": ["person.alex", "person.guest"], "entities_sensor": ["sensor.outdoor_temperature"]},
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "commands"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"commands": ["lock.lock"], "scripts": ["script.goodnight"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        "entities": ["person.alex", "person.guest", "sensor.outdoor_temperature"],
        "commands": ["lock.lock"],
        "scripts": ["script.goodnight"],
        "allow_disarm": False,
    }
    await hass.async_block_till_done()


async def test_person_without_consent_is_greyed_and_refused(hass: HomeAssistant, fake_session) -> None:
    entry = await _setup(hass, fake_session, CONSENT)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    labels = {o["value"]: o["label"] for o in _selector(result, "entities_person").config["options"]}
    assert labels["person.alex"] == "Alex"
    assert labels["person.robin"] == "Robin – Robin hasn't allowed location sharing in Hemmavid"
    entry.runtime_data.async_consent.assert_awaited_once_with(["person.alex", "person.guest", "person.robin"])

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities_person": ["person.alex", "person.robin"]}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    assert result["errors"] == {"entities_person": "not_consented"}
    assert result["description_placeholders"]["names"] == "Robin"


async def test_people_cannot_be_selected_while_disconnected(hass: HomeAssistant, fake_session) -> None:
    entry = await _setup(hass, fake_session, None)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities_person": ["person.alex"]}
    )
    assert result["errors"] == {"entities_person": "not_consented"}


async def test_unknown_consent_answer_blocks(hass: HomeAssistant, fake_session) -> None:
    entry = await _setup(hass, fake_session, {"person.alex": {"status": "maybe"}})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities_person": ["person.alex"]}
    )
    assert result["errors"] == {"entities_person": "not_consented"}


async def test_a_persons_tracker_needs_that_persons_consent(hass: HomeAssistant, fake_session) -> None:
    entry = await _setup(hass, fake_session, CONSENT)
    hass.states.async_set(
        "person.robin", "home", {"friendly_name": "Robin", "device_trackers": ["device_tracker.robin_phone"]}
    )
    hass.states.async_set(
        "person.alex", "home", {"friendly_name": "Alex", "device_trackers": ["device_tracker.alex_phone"]}
    )
    hass.states.async_set("device_tracker.robin_phone", "home")
    hass.states.async_set("device_tracker.alex_phone", "home")
    hass.states.async_set("device_tracker.dog", "home")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities_device_tracker": ["device_tracker.robin_phone", "device_tracker.dog"]}
    )
    assert result["errors"] == {"entities_device_tracker": "not_consented"}
    assert result["description_placeholders"]["names"] == "Robin"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"entities_device_tracker": ["device_tracker.alex_phone", "device_tracker.dog"]}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "commands"
