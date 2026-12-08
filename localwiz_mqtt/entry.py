"""Container entrypoint: exposes Home Assistant app options as environment variables, then starts the bridge.

Outside Home Assistant (Docker Compose) there is no /data/options.json and the .env file is used as before.
"""
import json
import os
import urllib.error
import urllib.request

OPTIONS_FILE = "/data/options.json"
# Hostname of the Mosquitto broker app; resolvable from host-network apps.
DEFAULT_BROKER = "core-mosquitto"
# Host-network apps may resolve "supervisor" through the LAN DNS; 172.30.32.2 is the Supervisor on the hassio network.
SERVICE_URLS = ("http://supervisor/services/mqtt", "http://172.30.32.2/services/mqtt")


def read_options(path=OPTIONS_FILE):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def mqtt_service():
    """Return the MQTT broker settings published by the Home Assistant Supervisor, or {}."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return {}
    data = None
    for url in SERVICE_URLS:
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.load(response).get("data") or {}
            break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:200]
            print(f"MQTT service lookup at {url} failed: HTTP {e.code} {body}", flush=True)
        except (OSError, ValueError) as e:
            print(f"MQTT service lookup at {url} failed: {e}", flush=True)
    if not data:
        return {}
    return {
        "mqtt_broker": data.get("host"),
        "mqtt_port": data.get("port"),
        "mqtt_username": data.get("username"),
        "mqtt_password": data.get("password"),
    }


def build_env(options, service):
    """Map options to environment variables. Non-empty options override the MQTT service settings."""
    merged = {"mqtt_broker": DEFAULT_BROKER} if options else {}
    merged.update({k: v for k, v in service.items() if v not in ("", None)})
    merged.update({k: v for k, v in options.items() if v not in ("", None)})
    return {key.upper(): str(value) for key, value in merged.items()}


if __name__ == "__main__":
    options = read_options()
    service = mqtt_service() if options else {}
    env = build_env(options, service)
    os.environ.update(env)
    if options:
        print(f"MQTT broker {env['MQTT_BROKER']}:{env.get('MQTT_PORT', '1883')}", flush=True)
        if not env.get("MQTT_USERNAME"):
            print("No MQTT username. Set mqtt_username and mqtt_password on the Configuration tab.", flush=True)
    os.execvp("python", ["python", "main.py"])
