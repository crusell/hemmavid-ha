# Hemmavid for Home Assistant

A Home Assistant custom integration that connects your house to [Hemmavid](https://hemmavid.app), the family
app. You decide in Home Assistant which entities may leave the house; Hemmavid shows them (who is home, the
car, the temperature) and can send a small, fixed set of commands back.

- **Outbound only.** The integration opens one WebSocket to the Hemmavid API (`wss://api.hemmavid.app`).
  Nothing listens in your house; no ports, no tunnel.
- **Nothing is shared by default.** You pick entities per domain in the integration's options. Only those
  entities, with a short list of attributes each, are sent.
- **Commands are opt-in.** Hemmavid can only call the services you enable, on the entities you selected.

## Install (HACS)

1. HACS › ⋮ › **Custom repositories** › add `https://github.com/crusell/hemmavid-ha`, category **Integration**.
2. Install **Hemmavid** and restart Home Assistant.

Manual install: copy `custom_components/hemmavid` into your `config/custom_components/` (or unzip
`hemmavid.zip` from a [release](https://github.com/crusell/hemmavid-ha/releases) there) and restart.

## Pair

1. In the Hemmavid app (an admin of the family): **Settings › Home Assistant › Connect integration**. The
   app shows an 8-character code, valid for 10 minutes and usable once.
2. In Home Assistant: **Settings › Devices & services › Add integration › Hemmavid**, enter the code.

The code is exchanged for a bridge token that only works for your family's bridge. Home Assistant stores
it in the config entry. In the app you can see whether the integration is connected, and **Disconnect** it
(the token stops working at once). Pairing again (a new code) replaces the token; if the family used the
webhook blueprint before, entity mappings made in the app are kept.

## Choose what leaves the house

**Settings › Devices & services › Hemmavid › Configure**, step 1: one multi-select per domain (people, device
trackers, sensors, binary sensors, climate, locks, alarm panels, vacuums, media players, Assist satellites,
text-to-speech). Nothing is selected by default.

A `person.*` entity can only be selected if the matching family member has allowed location sharing with
Home Assistant in Hemmavid. The integration asks Hemmavid when the options open; people who have not
allowed it are marked, for example "Alex – Alex hasn't allowed location sharing in Hemmavid", and cannot be
saved. People not yet linked to a family member in the app can be selected; Hemmavid stores nothing for
them until an admin links them to a member who allowed it.

Attributes sent per domain (everything else stays in the house):

| Domain | Attributes |
| --- | --- |
| `person`, `device_tracker` | friendly_name, latitude, longitude, gps_accuracy, battery_level, source_type |
| `climate` | friendly_name, current_temperature, temperature, hvac_action |
| `sensor` | friendly_name, device_class, unit_of_measurement |
| `binary_sensor` | friendly_name, device_class |
| `lock`, `alarm_control_panel` | none (state only) |
| others | friendly_name |

Hemmavid applies the same allowlist again on its side.

## Commands

Step 2 of the options: the commands Hemmavid may send. The menu is fixed:

| Command | Target |
| --- | --- |
| `lock.lock`, `lock.unlock` | a selected `lock.*` |
| `alarm_control_panel.arm_home`, `arm_away` | a selected `alarm_control_panel.*` |
| `alarm_control_panel.disarm` | also needs **Allow disarming the alarm** (off by default) |
| `climate.set_temperature` (`temperature`) | a selected `climate.*` |
| `assist_satellite.announce` (`message`) | a selected `assist_satellite.*` |
| `tts.speak` (`message`, `media_player_entity_id`) | a selected `tts.*` and media player |
| `script.turn_on` | one of the scripts you list, e.g. `script.goodnight` |
| `vacuum.start` | a selected `vacuum.*` |

The two speaker commands are what Hemmavid's intercom broadcast uses ("Dinner!" or a typed message): select
the voice satellites and media players that may speak, and for media players also a `tts.*` engine. A
broadcast is refused on anything you didn't select, and `tts.speak` always needs a selected media player.

Anything else is refused in the house, whatever the app sends. Every command, run or refused, is written
to the logbook with the family member's name (e.g. "Alex: lock.lock (done)"), and Hemmavid keeps its own
audit log. In the app only adults and admins send commands, and only admins can disarm, after Face ID /
Touch ID.

## Helpers

The integration adds two local entities you may select like any other:

- `binary_sensor.hemmavid_any_window_open`: on while any window sensor is open.
- `sensor.hemmavid_house_summary`: a compact JSON state, e.g. `{"open":2,"alarm":"armed_home","avg_temp":21.4}`
  (open windows/doors, the alarm state, the average climate temperature).

## Connection

The integration reconnects with exponential backoff (1 s doubling to 5 min, with jitter) and sends a
heartbeat every 30 s. On connect it sends a snapshot of the selected entities (in chunks of 100), then each state change. If
Hemmavid revokes the token, it stops reconnecting until you pair again.

## Development

```sh
python3.13 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

CI runs hassfest, HACS validation and the tests on every pull request. Tagging `vX.Y.Z` (matching
`manifest.json`'s version) publishes a release with `hemmavid.zip`.

## License

MIT
