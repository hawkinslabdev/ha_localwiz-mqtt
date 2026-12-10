<p align="center">
  <img src="https://raw.githubusercontent.com/hawkinslabdev/ha_localwiz-mqtt/refs/heads/main/localwiz_mqtt/icon.png" alt="Logo" width="120" height="120">
</p>

<h1 align="center">LocalWiZ MQTT for Home Assistant</h1>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhawkinslabdev%2Fha_localwiz-mqtt"><img src="https://img.shields.io/badge/Home_Assistant-Add_app_repository-41BDF5?logo=homeassistant&logoColor=white" alt="Add app repository"></a>
  <a href="https://github.com/hawkinslabdev/ha_localwiz-mqtt/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/hawkinslabdev/ha_localwiz-mqtt/tests.yml?branch=main&label=tests" alt="Tests"></a>
  <a href="https://github.com/hawkinslabdev/ha_localwiz-mqtt/releases"><img src="https://img.shields.io/github/v/release/hawkinslabdev/ha_localwiz-mqtt" alt="Release"></a>
  <img src="https://img.shields.io/badge/license-EUPL--1.2-blue.svg" alt="License">
</p>

LocalWiZ MQTT is a Home Assistant app that controls WiZ lights over your own network, without a WiZ account or the WiZ cloud. The app finds your WiZ lights by itself and adds them to Home Assistant with on/off and brightness.

## Installation

[![Open your Home Assistant instance and add an app repository.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhawkinslabdev%2Fha_localwiz-mqtt)

1. Install and start the **Mosquitto broker** app.
2. Select the button above and install **LocalWiZ MQTT**.
3. Enter the login of a Home Assistant user in `mqtt_username` and `mqtt_password` on the **Configuration** tab, then start the app.

Your lights appear under **Settings** > **Devices & services** > **MQTT** within 30 seconds. Home Assistant and the lights must be on the same network.

The [documentation](localwiz_mqtt/DOCS.md), also on the **Documentation** tab of the app, explains each step, every option and the MQTT topics.

<details>
<summary>Run with Docker Compose instead</summary>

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

To control several lights at once, define groups in `.env` as `GROUP_<NAME>=mac,mac,...`. MAC addresses are accepted with or without colons. The group name is lowercased in topics.

| Topic | Direction | Payload |
| --- | --- | --- |
| `{mqtt_topic}/groups/{name}` | published | Status JSON: `state`, `brightness`, `members_total`, `members_online`, `members_on`, `connected`, `status` |
| `{mqtt_topic}/groups/{name}/state` | published | `ON` if any member is on, otherwise `OFF` |
| `{mqtt_topic}/groups/{name}/brightness` | published | Average brightness of the members that are on |
| `{mqtt_topic}/groups/{name}/connected` | published | `online` if any member is reachable, otherwise `offline` |
| `{mqtt_topic}/groups/{name}/set/command` | subscribed | `ON`, `OFF` or `0` to `255`, sent to every member |


</details>

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[EUPL-1.2](LICENSE). This project started from [jussikin/localwiz-mqtt](https://github.com/jussikin/localwiz-mqtt), which is MIT-licensed, and is now developed independently.
