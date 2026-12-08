# LocalWiZ MQTT

## Setup

### Step 1: Install the Mosquitto broker

Skip this step if the **Mosquitto broker** app is already installed and running.

1. Open **Settings** > **Apps** > **App store**.
2. Install **Mosquitto broker** and start it.
3. Home Assistant shows a new **MQTT** integration under **Settings** > **Devices & services**. Select **Add**.

### Step 2: Create a user for this app

The app logs in to Mosquitto with a Home Assistant user.

1. Open **Settings** > **People** > **Users**. If you do not see **Users**, turn on **Advanced mode** in your profile first.
2. Select **Add user**.
3. Enter the name `wiz` and a long password. Leave the other settings as they are.
4. Select **Create**.

### Step 3: Configure and start this app

1. Open the **Configuration** tab of this app.
2. Enter the username and password from step 2 in `mqtt_username` and `mqtt_password`.
3. Select **Save**.
4. Open the **Info** tab and select **Start**.

### Step 4: Check that it works

Open the **Log** tab. You should see:

```
Connected to MQTT broker
Discovered new light: 444f8e4f7688 at 192.168.2.198
Published Home Assistant discovery config for light 444f8e4f7688
```

Your lights are now under **Settings** > **Devices & services** > **MQTT**, named `WiZ` followed by the last 6 characters of the light's MAC address. New lights are found within 30 seconds.

## Configuration

You only need to fill in `mqtt_username` and `mqtt_password`. Leave everything else as it is unless you have a reason to change it.

| Option | Default | Description |
| --- | --- | --- |
| `mqtt_username` | empty | Username of the Home Assistant user from step 2. |
| `mqtt_password` | empty | Password of that user. |
| `mqtt_broker` | `core-mosquitto` | Address of the MQTT broker. Change only if you use a broker other than the Mosquitto broker app. |
| `mqtt_port` | `1883` | Port of the MQTT broker. |
| `mqtt_topic` | `wiz/lights` | Start of all MQTT topics of this app. |
| `broadcast_addresses` | `255.255.255.255` | Where the app searches for lights. Change only if your lights are on a different network than Home Assistant, for example `192.168.20.255` for lights at `192.168.20.x`. Separate multiple addresses with commas. |
| `discovery_interval` | `30` | Seconds between searches for lights. Minimum: 10. |
| `offline_after_misses` | `3` | How many searches in a row a light may not answer before Home Assistant shows it as unavailable. |
| `log_level` | `INFO` | How much the app writes to the log: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. |

If `mqtt_username` is empty, the app asks Home Assistant for the Mosquitto login. This does not work on every system; the log then shows `Service not enabled`. Fill in `mqtt_username` and `mqtt_password` to fix this.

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

| Log message | Cause | Fix |
| --- | --- | --- |
| `Failed to connect to MQTT broker with code: Not authorized` | Wrong or missing username or password. | Check `mqtt_username` and `mqtt_password`. Use a Home Assistant user, see step 2. |
| `No MQTT username` | `mqtt_username` is empty and Home Assistant did not provide a login. | Fill in `mqtt_username` and `mqtt_password`. |
| `No WiZ lights responded to discovery this cycle` | No light answered. | Check that the lights have power and are on the same network as Home Assistant. Guest networks and separate IoT networks block the search; set `broadcast_addresses` for those. |
| `Light at <ip> rejected command '<action>': ... Invalid params` | The light does not accept commands from the local network. | Turn on local communication for the light in the WiZ app. |
| `Unexpected MQTT disconnection` | Mosquitto was restarted or is unreachable. | Nothing. The app reconnects by itself. |

A light that gets a new IP address is found again at the next search. Set `log_level` to `DEBUG` to see every search in the log.
