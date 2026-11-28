"""Command menu enforcement (pure)."""

from __future__ import annotations

import pytest

from custom_components.hemmavid.commands import CommandRejected, validate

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
