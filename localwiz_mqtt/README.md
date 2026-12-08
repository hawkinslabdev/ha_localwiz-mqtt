# LocalWiZ MQTT

Manage WiZ smart lights locally without the cloud using MQTT messaging.

The app discovers WiZ lights on the local network by UDP broadcast and publishes them to Home Assistant through MQTT discovery. Each light is created as an MQTT light with on/off and brightness.

## Features

- Automatic discovery of WiZ lights and of the Mosquitto broker. No configuration is required.
- Home Assistant MQTT discovery: lights appear under **Settings** > **Devices & services** > **MQTT**.
- State is read back from the light after every command.
- Lights are reported unavailable after a configurable number of missed discovery scans.
- No WiZ cloud account.

## Requirements

- The Mosquitto broker app. The app reads the broker address and credentials from it.
- WiZ lights on the same network as Home Assistant that accept local UDP commands.

The **Documentation** tab describes the configuration options, MQTT topics and troubleshooting.
