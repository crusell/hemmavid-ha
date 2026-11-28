"""Config flow: pairing code → bridge token."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.hemmavid.api import PairingError, async_pair
from custom_components.hemmavid.const import CONF_TOKEN, DEFAULT_OPTIONS, DOMAIN

from .conftest import FAMILY_ID, WS_URL, make_entry

PAIRED = {"family_id": FAMILY_ID, "bridge_token": "hvb_new", "scope": f"bridge:{FAMILY_ID}", "ws_url": WS_URL}


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_pairing_happy_path(hass: HomeAssistant) -> None:
    result = await _start(hass)
    with (
        patch("custom_components.hemmavid.config_flow.async_pair", return_value=PAIRED) as pair,
        patch("custom_components.hemmavid.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": " B7K2M9QD "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hemmavid"
    assert result["data"] == {
        "api_url": "https://api.hemmavid.app",
        "family_id": FAMILY_ID,
        "bridge_token": "hvb_new",
        "ws_url": WS_URL,
    }
    # Nothing is mirrored and no command is allowed until the options flow says so.
    assert result["options"] == DEFAULT_OPTIONS
    assert result["result"].unique_id == FAMILY_ID
    assert pair.call_args.args[1:3] == ("https://api.hemmavid.app", "B7K2M9QD")


@pytest.mark.parametrize("code", ["invalid_code", "code_expired", "rate_limited", "cannot_connect"])
async def test_pairing_errors(hass: HomeAssistant, code: str) -> None:
    result = await _start(hass)
    with patch("custom_components.hemmavid.config_flow.async_pair", side_effect=PairingError(code)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "BBBBBBBB"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": code}


async def test_pairing_again_replaces_the_token(hass: HomeAssistant) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await _start(hass)
    with (
        patch("custom_components.hemmavid.config_flow.async_pair", return_value=PAIRED),
        patch("custom_components.hemmavid.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "B7K2M9QD"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_TOKEN] == "hvb_new"


@pytest.mark.parametrize(
    ("status", "error"),
    [(404, "invalid_code"), (410, "code_expired"), (429, "rate_limited"), (500, "cannot_connect")],
)
async def test_api_maps_statuses(hass: HomeAssistant, aioclient_mock, status: int, error: str) -> None:
    aioclient_mock.post("https://api.example.test/ha/pair", status=status, json={"error": "x"})
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    with pytest.raises(PairingError) as err:
        await async_pair(async_get_clientsession(hass), "https://api.example.test/", "B7K2M9QD", "2026.2.0")
    assert err.value.code == error


async def test_api_returns_the_token(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post("https://api.example.test/ha/pair", json=PAIRED)
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    body = await async_pair(async_get_clientsession(hass), "https://api.example.test", "B7K2M9QD", "2026.2.0")
    assert body["bridge_token"] == "hvb_new"
    sent = aioclient_mock.mock_calls[0][2]
    assert sent["code"] == "B7K2M9QD"
    assert set(sent) == {"code", "integration_version", "ha_version"}
