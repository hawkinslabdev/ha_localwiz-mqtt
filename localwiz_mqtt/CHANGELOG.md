# Changelog

## 0.2.3

- chore(deps): bump python from 3.13-slim to 3.15-slim in /localwiz_mqtt

## 0.2.2

- fix: keep lights reachable across ip changes and broker restarts, default broker to core-mosquitto
- chore(deps): bump docker/setup-qemu-action from 3 to 4
- chore(deps): bump docker/build-push-action from 6 to 7
- chore(deps): bump astral-sh/setup-uv from 6 to 7
- chore(deps): bump paho-mqtt from 2.1.0 to 2.2.0 in /localwiz_mqtt
- chore(deps): bump actions/checkout from 4 to 7
- chore(deps): bump docker/setup-buildx-action from 3 to 4
- chore(deps): bump python from 3.11-slim to 3.13-slim in /localwiz_mqtt
- chore: add weekly dependabot updates
- chore: relicense under EUPL-1.2
- docs: simplify readme and move development notes to contributing

## 0.2.1

- fix: retry mqtt service lookup on supervisor ip and log the error body

## 0.2.0

- feat: read mqtt broker from home assistant and default to limited broadcast
- chore: update readme

## 0.1.0

- feat: package bridge as home assistant app with mqtt discovery
