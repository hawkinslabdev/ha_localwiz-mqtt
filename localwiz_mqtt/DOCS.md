# LocalWiZ MQTT

## Installation

1. Install the Mosquitto broker app and the MQTT integration, if not installed.
2. Start the app. No configuration is required.

The app reads the broker address and credentials from the Home Assistant MQTT service (the Mosquitto broker app) and discovers lights by limited broadcast (`255.255.255.255`) on the default network interface.

Discovered lights appear under **Settings** > **Devices & services** > **MQTT** with the name `WiZ <last 6 MAC characters>`.

## Configuration

| Option | Default | Description |
| --- | --- | --- |
| `mqtt_broker` | empty | MQTT broker host. Empty: broker of the Home Assistant MQTT service. |
| `mqtt_port` | empty | MQTT broker port. Empty: port of the Home Assistant MQTT service. |
| `mqtt_username` | empty | MQTT username. Empty: credentials of the Home Assistant MQTT service. |
| `mqtt_password` | empty | MQTT password. |
| `mqtt_topic` | `wiz/lights` | Base topic for all bridge topics. |
| `broadcast_addresses` | empty | Comma-separated broadcast addresses, for example `192.168.1.255,192.168.20.255`. Empty: `255.255.255.255`. |
| `discovery_interval` | `30` | Seconds between discovery scans. Minimum: 10. |
| `offline_after_misses` | `3` | Consecutive missed scans before a light is reported offline. |
| `log_level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. |

Set `broadcast_addresses` if WiZ lights are on a network other than the default network interface of Home Assistant. The broadcast address of a `/24` network is the network address with `255` as the last number. Example: lights at `192.168.20.x` use `192.168.20.255`. Options set on the **Configuration** tab override the MQTT service settings.

## Home Assistant entities

Each light is one MQTT light entity:

| Feature | Source |
| --- | --- |
| On/off | `{mqtt_topic}/{mac}/state` |
| Brightness | `{mqtt_topic}/{mac}/brightness`, dimming level 10 to 100 %, scaled to 0 to 255 |
| Availability | `{mqtt_topic}/status` and `{mqtt_topic}/{mac}/connected`; both must be `online` |

Color and color temperature are not supported.

## MQTT topics

| Topic | Direction | Payload |
| --- | --- | --- |
| `{mqtt_topic}/status` | published | `online`, or `offline` (last will and shutdown) |
| `{mqtt_topic}/{mac}` | published | Light status JSON |
| `{mqtt_topic}/{mac}/state` | published | `ON` or `OFF` |
| `{mqtt_topic}/{mac}/brightness` | published | Dimming level in percent, `0` when off |
| `{mqtt_topic}/{mac}/connected` | published | `online` or `offline` |
| `{mqtt_topic}/{mac}/set/command` | subscribed | `ON`, `OFF`, or brightness `0` to `255` |
| `homeassistant/light/wiz_{mac}/config` | published | Home Assistant MQTT discovery config |

All published topics are retained.

## Troubleshooting

| Log message | Cause | Action |
| --- | --- | --- |
| `No WiZ lights responded to discovery this cycle` | No light answered the broadcast. | Check `broadcast_addresses`. Check that the lights and Home Assistant are on the same network without client isolation. |
| `Light at <ip> rejected command '<action>': ... Invalid params` | The light rejects local control commands. State is still read. | Check the local communication setting of the light in the WiZ app. |
| `Unexpected MQTT disconnection` | The broker closed the connection. | The app reconnects. Check the broker log and the MQTT credentials. |

Set `log_level` to `DEBUG` to log every discovery scan and the raw light state.
