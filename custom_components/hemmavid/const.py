"""Constants for the Hemmavid integration."""

from __future__ import annotations

DOMAIN = "hemmavid"
VERSION = "0.1.0"

DEFAULT_API_URL = "https://api.hemmavid.app"

CONF_API_URL = "api_url"
CONF_CODE = "code"
CONF_FAMILY_ID = "family_id"
CONF_TOKEN = "bridge_token"
CONF_WS_URL = "ws_url"

OPT_ENTITIES = "entities"
OPT_COMMANDS = "commands"
OPT_SCRIPTS = "scripts"
OPT_ALLOW_DISARM = "allow_disarm"

DEFAULT_OPTIONS: dict = {
    OPT_ENTITIES: [],
    OPT_COMMANDS: [],
    OPT_SCRIPTS: [],
    OPT_ALLOW_DISARM: False,
}

# Heartbeat and reconnect backoff (seconds).
HEARTBEAT_S = 30
BACKOFF_MIN_S = 1
BACKOFF_MAX_S = 300

# Most states per snapshot message (the server's limit); larger snapshots go in chunks.
SNAPSHOT_CHUNK = 100

# Close codes from the Hemmavid bridge.
CLOSE_REPLACED = 4000
CLOSE_REVOKED = 4003

# Domains offered in the options flow, one multi-select each. Nothing is mirrored by default.
MIRROR_DOMAINS = [
    "person",
    "device_tracker",
    "sensor",
    "binary_sensor",
    "climate",
    "lock",
    "alarm_control_panel",
    "vacuum",
    "media_player",
    "assist_satellite",
    "tts",
]

_LOCATION_ATTRS = (
    "friendly_name",
    "latitude",
    "longitude",
    "gps_accuracy",
    "battery_level",
    "source_type",
)

# Attributes that may leave the house, per domain. Domains not listed send only friendly_name.
ATTRIBUTE_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "person": _LOCATION_ATTRS,
    "device_tracker": _LOCATION_ATTRS,
    "climate": ("friendly_name", "current_temperature", "temperature", "hvac_action"),
    "sensor": ("friendly_name", "device_class", "unit_of_measurement"),
    "binary_sensor": ("friendly_name", "device_class"),
    "lock": (),
    "alarm_control_panel": (),
}
DEFAULT_ATTRS: tuple[str, ...] = ("friendly_name",)

# The fixed command menu: service → (target entity domain, data keys accepted).
COMMAND_MENU: dict[str, tuple[str, tuple[str, ...]]] = {
    "lock.lock": ("lock", ()),
    "lock.unlock": ("lock", ()),
    "alarm_control_panel.arm_home": ("alarm_control_panel", ()),
    "alarm_control_panel.arm_away": ("alarm_control_panel", ()),
    "alarm_control_panel.disarm": ("alarm_control_panel", ()),
    "climate.set_temperature": ("climate", ("temperature",)),
    "assist_satellite.announce": ("assist_satellite", ("message",)),
    "tts.speak": ("tts", ("message", "media_player_entity_id")),
    "script.turn_on": ("script", ()),
    "vacuum.start": ("vacuum", ()),
}
DISARM = "alarm_control_panel.disarm"
# Hemmavid's speaker broadcast ("Dinner!", typed text): a voice satellite announces, a media player speaks
# through a selected TTS engine. Both need a non-empty message. (Voice clips via media_player.play_media: P2-9.)
BROADCAST_SERVICES = ("assist_satellite.announce", "tts.speak")

# Labels of the command menu in the options flow (option values are service names, so not translation keys).
COMMAND_LABELS: dict[str, tuple[str, str]] = {
    "lock.lock": ("Lock", "Lås"),
    "lock.unlock": ("Unlock", "Lås upp"),
    "alarm_control_panel.arm_home": ("Arm alarm (home)", "Larma (hemma)"),
    "alarm_control_panel.arm_away": ("Arm alarm (away)", "Larma (borta)"),
    "alarm_control_panel.disarm": ("Disarm alarm", "Slå av larmet"),
    "climate.set_temperature": ("Set temperature", "Ställ in temperatur"),
    "assist_satellite.announce": ("Announce on a voice satellite", "Utrop via röstsatellit"),
    "tts.speak": ("Speak (text-to-speech)", "Tal (text till tal)"),
    "script.turn_on": ("Run a chosen script", "Kör ett valt skript"),
    "vacuum.start": ("Start the vacuum", "Starta dammsugaren"),
}
