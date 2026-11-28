"""Command menu enforcement (pure)."""

from __future__ import annotations

import pytest

from custom_components.hemmavid.commands import CommandRejected, validate
from custom_components.hemmavid.const import BROADCAST_SERVICES, COMMAND_MENU

OPTIONS = {
    "entities": ["climate.living_room", "tts.cloud", "media_player.kitchen", "alarm_control_panel.home"],
    "commands": ["climate.set_temperature", "tts.speak", "script.turn_on", "alarm_control_panel.disarm"],
    "scripts": ["script.goodnight"],
    "allow_disarm": True,
}


def cmd(service, entity_id, **data):
    return {"service": service, "entity_id": entity_id, "data": data}


def test_allowed_commands() -> None:
    assert validate(OPTIONS, cmd("climate.set_temperature", "climate.living_room", temperature=21)) == (
        "climate",
        "set_temperature",
        {"temperature": 21, "entity_id": "climate.living_room"},
    )
    assert validate(OPTIONS, cmd("script.turn_on", "script.goodnight"))[:2] == ("script", "turn_on")
    assert validate(OPTIONS, cmd("tts.speak", "tts.cloud", message="Dinner", media_player_entity_id="media_player.kitchen"))
    # With allow_disarm on, disarm passes HA's side (Hemmavid requires an admin + biometrics).
    assert validate(OPTIONS, cmd("alarm_control_panel.disarm", "alarm_control_panel.home"))


@pytest.mark.parametrize(
    ("command", "options", "code"),
    [
        (cmd("script.turn_on", "script.other"), OPTIONS, "entity_not_allowed"),
        (cmd("script.turn_on", "climate.living_room"), OPTIONS, "entity_not_allowed"),
        (cmd("tts.speak", "tts.cloud", message="x", media_player_entity_id="media_player.bedroom"), OPTIONS, "entity_not_allowed"),
        (cmd("climate.set_temperature", "climate.living_room", hvac_mode="off"), OPTIONS, "data_not_allowed"),
        (cmd("alarm_control_panel.disarm", "alarm_control_panel.home"), {**OPTIONS, "allow_disarm": False}, "disarm_not_allowed"),
        (cmd("alarm_control_panel.disarm", "alarm_control_panel.home"), {**OPTIONS, "allow_disarm": None}, "disarm_not_allowed"),
        (cmd("vacuum.start", "vacuum.robot"), OPTIONS, "not_enabled"),
        (cmd("shell_command.run", "x.y"), OPTIONS, "unknown_service"),
    ],
)
def test_refused(command, options, code) -> None:
    with pytest.raises(CommandRejected) as err:
        validate(options, command)
    assert err.value.code == code


def test_disarm_defaults_off() -> None:
    opts = {k: v for k, v in OPTIONS.items() if k != "allow_disarm"}
    with pytest.raises(CommandRejected, match="disarm_not_allowed"):
        validate(opts, cmd("alarm_control_panel.disarm", "alarm_control_panel.home"))


BROADCAST_OPTIONS = {
    "entities": ["assist_satellite.kitchen", "media_player.living_room", "tts.cloud"],
    "commands": ["assist_satellite.announce", "tts.speak"],
    "scripts": [],
}


def test_broadcast_services_in_menu() -> None:
    # Hemmavid's intercom broadcast (P2-10) sends exactly these, with these data keys.
    assert COMMAND_MENU["assist_satellite.announce"] == ("assist_satellite", ("message",))
    assert COMMAND_MENU["tts.speak"] == ("tts", ("message", "media_player_entity_id"))
    assert set(BROADCAST_SERVICES) <= set(COMMAND_MENU)


def test_broadcast_on_selected_speakers() -> None:
    assert validate(BROADCAST_OPTIONS, cmd("assist_satellite.announce", "assist_satellite.kitchen", message="Middagen är klar!")) == (
        "assist_satellite",
        "announce",
        {"message": "Middagen är klar!", "entity_id": "assist_satellite.kitchen"},
    )
    assert validate(
        BROADCAST_OPTIONS,
        cmd("tts.speak", "tts.cloud", message="Dinner is ready!", media_player_entity_id="media_player.living_room"),
    ) == (
        "tts",
        "speak",
        {"message": "Dinner is ready!", "media_player_entity_id": "media_player.living_room", "entity_id": "tts.cloud"},
    )


@pytest.mark.parametrize(
    ("command", "code"),
    [
        # Speakers the family didn't select.
        (cmd("assist_satellite.announce", "assist_satellite.bedroom", message="Hej"), "entity_not_allowed"),
        (cmd("tts.speak", "tts.cloud", message="Hej", media_player_entity_id="media_player.bedroom"), "entity_not_allowed"),
        (cmd("tts.speak", "tts.google", message="Hej", media_player_entity_id="media_player.living_room"), "entity_not_allowed"),
        # A media player is required, and must be one: no default output, no other domain.
        (cmd("tts.speak", "tts.cloud", message="Hej"), "entity_not_allowed"),
        (cmd("tts.speak", "tts.cloud", message="Hej", media_player_entity_id="assist_satellite.kitchen"), "entity_not_allowed"),
        (cmd("tts.speak", "tts.cloud", message="Hej", media_player_entity_id=["media_player.living_room"]), "entity_not_allowed"),
        # A message is required; only the menu's data keys.
        (cmd("assist_satellite.announce", "assist_satellite.kitchen"), "data_not_allowed"),
        (cmd("assist_satellite.announce", "assist_satellite.kitchen", message="  "), "data_not_allowed"),
        (cmd("assist_satellite.announce", "assist_satellite.kitchen", message="Hej", media_id="http://x"), "data_not_allowed"),
        # Wrong target domain for the service.
        (cmd("assist_satellite.announce", "media_player.living_room", message="Hej"), "entity_not_allowed"),
    ],
)
def test_broadcast_refused(command, code) -> None:
    with pytest.raises(CommandRejected) as err:
        validate(BROADCAST_OPTIONS, command)
    assert err.value.code == code


def test_broadcast_needs_the_command_enabled() -> None:
    opts = {**BROADCAST_OPTIONS, "commands": ["tts.speak"]}
    with pytest.raises(CommandRejected, match="not_enabled"):
        validate(opts, cmd("assist_satellite.announce", "assist_satellite.kitchen", message="Hej"))


def test_logbook_actor_is_plain_text() -> None:
    from unittest.mock import MagicMock

    from custom_components.hemmavid.commands import log_command

    hass = MagicMock()
    log_command(hass, {"actor": "Alex\n(evil): lock.unlock", "service": "lock.lock"}, "ok")
    entry = hass.bus.async_fire.call_args.args[1]
    assert entry["message"] == "Alex evil lock.unlock: lock.lock (ok)"
    log_command(hass, {"actor": "::()", "service": "lock.lock"}, "ok")
    assert hass.bus.async_fire.call_args.args[1]["message"] == "Hemmavid: lock.lock (ok)"
