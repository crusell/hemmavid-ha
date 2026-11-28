"""Commands from Hemmavid: only the menu enabled in the options flow, only selected targets."""

from __future__ import annotations

import re

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    BROADCAST_SERVICES,
    COMMAND_MENU,
    DISARM,
    DOMAIN,
    OPT_ALLOW_DISARM,
    OPT_COMMANDS,
    OPT_ENTITIES,
    OPT_SCRIPTS,
)


class CommandRejected(Exception):
    """A command outside what the options allow; `code` goes back to Hemmavid."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def validate(options: dict[str, Any], msg: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Check a command against the options. Returns (domain, service, service data)."""
    service = msg.get("service")
    entity_id = msg.get("entity_id")
    data = msg.get("data") or {}
    if service not in COMMAND_MENU:
        raise CommandRejected("unknown_service")
    if service not in options.get(OPT_COMMANDS, []):
        raise CommandRejected("not_enabled")
    if service == DISARM and not options.get(OPT_ALLOW_DISARM, False):
        raise CommandRejected("disarm_not_allowed")
    target_domain, data_keys = COMMAND_MENU[service]
    if not isinstance(entity_id, str) or not entity_id.startswith(f"{target_domain}."):
        raise CommandRejected("entity_not_allowed")
    allowed_targets = (
        options.get(OPT_SCRIPTS, []) if target_domain == "script" else options.get(OPT_ENTITIES, [])
    )
    if entity_id not in allowed_targets:
        raise CommandRejected("entity_not_allowed")
    if not isinstance(data, dict) or any(key not in data_keys for key in data):
        raise CommandRejected("data_not_allowed")
    if service in BROADCAST_SERVICES and not (isinstance(data.get("message"), str) and data["message"].strip()):
        raise CommandRejected("data_not_allowed")
    player = data.get("media_player_entity_id")
    # tts.speak broadcasts (Hemmavid intercom): only on a selected media player, never HA's default output.
    if service == "tts.speak" and player is None:
        raise CommandRejected("entity_not_allowed")
    if player is not None and (
        not isinstance(player, str) or not player.startswith("media_player.") or player not in options.get(OPT_ENTITIES, [])
    ):
        raise CommandRejected("entity_not_allowed")
    domain, name = service.split(".", 1)
    return domain, name, {**data, "entity_id": entity_id}


def log_command(hass: HomeAssistant, msg: dict[str, Any], outcome: str) -> None:
    """Every command (run or refused) in HA's logbook, with the Hemmavid member's name."""
    # The member's name comes from the server: keep it to plain name characters so it can't forge log text.
    actor = " ".join(re.sub(r"[^\w.'-]+", " ", str(msg.get("actor") or "")).split())[:64] or "Hemmavid"
    entity_id = msg.get("entity_id")
    entry: dict[str, Any] = {
        "name": "Hemmavid",
        "message": f"{actor}: {msg.get('service')} ({outcome})",
        "domain": DOMAIN,
    }
    if isinstance(entity_id, str):
        entry["entity_id"] = entity_id
    hass.bus.async_fire("logbook_entry", entry)


async def execute(hass: HomeAssistant, options: dict[str, Any], msg: dict[str, Any]) -> None:
    """Validate, run and log a command. Raises CommandRejected with the reason."""
    try:
        domain, service, data = validate(options, msg)
    except CommandRejected as err:
        log_command(hass, msg, f"refused: {err.code}")
        raise
    try:
        await hass.services.async_call(domain, service, data, blocking=True)
    except HomeAssistantError as err:
        log_command(hass, msg, "failed")
        raise CommandRejected("service_failed") from err
    log_command(hass, msg, "done")
