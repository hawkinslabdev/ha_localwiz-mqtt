<p align="center">
  <img src="https://raw.githubusercontent.com/hawkinslabdev/ha_localwiz-mqtt/refs/heads/main/localwiz_mqtt/icon.png" alt="Logo" width="120" height="120">
</p>

<h1 align="center">LocalWiZ MQTT for Home Assistant</h1>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhawkinslabdev%2Fha_localwiz-mqtt"><img src="https://img.shields.io/badge/Home_Assistant-Add_app_repository-41BDF5?logo=homeassistant&logoColor=white" alt="Add app repository"></a>
  <a href="https://github.com/hawkinslabdev/ha_localwiz-mqtt/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/hawkinslabdev/ha_localwiz-mqtt/tests.yml?branch=main&label=tests" alt="Tests"></a>
  <a href="https://github.com/hawkinslabdev/ha_localwiz-mqtt/releases"><img src="https://img.shields.io/github/v/release/hawkinslabdev/ha_localwiz-mqtt" alt="Release"></a>
  <img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License">
</p>

LocalWiZ MQTT is a Home Assistant app that bridges WiZ lights to MQTT over the local network. The bridge discovers lights by UDP broadcast, publishes their state to MQTT, and publishes Home Assistant MQTT discovery configs. Each light is created in Home Assistant as an MQTT light with on/off and brightness. No WiZ cloud account is used.

## Installation

Installation uses the Home Assistant app store with a custom repository. The button below adds the repository.

[![Open your Home Assistant instance and add an app repository.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhawkinslabdev%2Fha_localwiz-mqtt)

1. Select the button above, or open **Settings** > **Apps** > **App store** > **⋮** > **Repositories** and add `https://github.com/hawkinslabdev/ha_localwiz-mqtt`.
2. Install **LocalWiZ MQTT**.
3. Start the app. The app reads the broker settings from the Mosquitto broker app and discovers lights by limited broadcast. Discovered lights appear under **Settings** > **Devices & services** > **MQTT**.

## Requirements

- Home Assistant OS or Supervised, with the Mosquitto broker app and the MQTT integration.
- Home Assistant and the WiZ lights are on the same local network. The app uses host networking for UDP broadcast.
- Client isolation (guest networks, IoT VLANs) blocks discovery broadcasts.
- The WiZ lights accept local UDP commands. Lights that reject local commands report state, but on/off and brightness commands fail with `Invalid params` in the app log.

## Configuration

| Option | Default | Description |
| --- | --- | --- |
| `mqtt_broker`, `mqtt_port` | empty | MQTT broker. Empty: broker of the Home Assistant MQTT service |
| `mqtt_username`, `mqtt_password` | empty | MQTT credentials. Empty: credentials of the Home Assistant MQTT service |
| `mqtt_topic` | `wiz/lights` | Base topic for all bridge topics |
| `broadcast_addresses` | empty | Comma-separated broadcast addresses, for example `192.168.1.255`. Empty: `255.255.255.255` |
| `discovery_interval` | `30` | Seconds between discovery scans (minimum 10) |
| `offline_after_misses` | `3` | Consecutive missed scans before a light is reported offline |
| `log_level` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |

<details>
<summary>MQTT topics</summary>

<br>

| Topic | Direction | Payload |
| --- | --- | --- |
| `{mqtt_topic}/status` | published | `online`, or `offline` (last will and shutdown) |
| `{mqtt_topic}/{mac}` | published | Light status JSON: `ip`, `mac`, `state`, `brightness`, `color`, `connected`, `last_seen`, `status` |
| `{mqtt_topic}/{mac}/state` | published | `ON` or `OFF` |
| `{mqtt_topic}/{mac}/brightness` | published | Dimming level in percent (`10` to `100`), `0` when off |
| `{mqtt_topic}/{mac}/connected` | published | `online` or `offline` |
| `{mqtt_topic}/{mac}/set/command` | subscribed | `ON`, `OFF`, or brightness `0` to `255` |
| `homeassistant/light/wiz_{mac}/config` | published | Home Assistant MQTT discovery config |

All published topics are retained. The bridge reads the light state after each command and publishes the result. Discovery configs are republished when Home Assistant publishes `online` on `homeassistant/status`.

</details>

<details>
<summary>Light groups (Docker Compose)</summary>

<br>

Groups are defined in `.env` as `GROUP_<NAME>=mac,mac,...`. MAC addresses are accepted with or without colons. The group name is lowercased in topics.

| Topic | Direction | Payload |
| --- | --- | --- |
| `{mqtt_topic}/groups/{name}` | published | Status JSON: `state`, `brightness`, `members_total`, `members_online`, `members_on`, `connected`, `status` |
| `{mqtt_topic}/groups/{name}/state` | published | `ON` if any member is on, otherwise `OFF` |
| `{mqtt_topic}/groups/{name}/brightness` | published | Average brightness of the members that are on |
| `{mqtt_topic}/groups/{name}/connected` | published | `online` if any member is reachable, otherwise `offline` |
| `{mqtt_topic}/groups/{name}/set/command` | subscribed | `ON`, `OFF` or `0` to `255`, sent to every member |

Groups are not configurable in the Home Assistant app options.

</details>

<details>
<summary>Docker Compose</summary>

<br>

1. Create `.env` next to `docker-compose.yml`:

   ```ini
   BROADCAST_ADDRESSES=192.168.1.255
   MQTT_BROKER=192.168.1.10
   MQTT_PORT=1883
   MQTT_USERNAME=user
   MQTT_PASSWORD=password
   MQTT_TOPIC=wiz/lights
   DISCOVERY_INTERVAL=30
   OFFLINE_AFTER_MISSES=3
   LOG_LEVEL=INFO
   ```

2. Run `docker compose up -d`.

The container uses host networking for UDP broadcast.

</details>

<details>
<summary>Availability and logging</summary>

<br>

A light is reported offline after `offline_after_misses` consecutive missed discovery scans. Until then the last known state is retained. Home Assistant marks a light unavailable if the bridge status or the light status is `offline`.

Discovery scans log at `DEBUG`. New lights, commands, failed commands and disconnects log at `INFO` or higher.

</details>

## Development

Run the tests inside the app image:

```bash
podman build -t localwiz-mqtt ./localwiz_mqtt
podman run --rm -v ./localwiz_mqtt/tests:/app/tests:ro,Z --entrypoint python localwiz-mqtt tests/test_main.py
```

The **Tests** workflow runs the tests, the Home Assistant app linter and an image build for `amd64` and `arm64` on every push.

The **Release** workflow is started manually with a version number. The workflow runs the tests, sets `version` in `localwiz_mqtt/config.yaml`, adds the commit subjects to `localwiz_mqtt/CHANGELOG.md`, commits and tags `v<version>` on `main`, and publishes a GitHub release. Home Assistant offers the update when `version` changes.

# License

MIT, as stated by the upstream project [jussikin/localwiz-mqtt](https://github.com/jussikin/localwiz-mqtt). The upstream repository contains no LICENSE file.
