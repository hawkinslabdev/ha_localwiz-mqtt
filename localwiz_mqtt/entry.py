"""Container entrypoint: exposes Home Assistant app options as environment variables, then starts the bridge.

Outside Home Assistant (Docker Compose) there is no /data/options.json and the .env file is used as before.
"""
import json
import os
import socket
import urllib.request

OPTIONS_FILE = "/data/options.json"
SERVICE_URL = "http://supervisor/services/mqtt"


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
    request = urllib.request.Request(SERVICE_URL, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.load(response).get("data") or {}
    except (OSError, ValueError) as e:
        print(f"MQTT service lookup failed: {e}", flush=True)
        return {}
    host = data.get("host")
    if host:
        try:
            socket.gethostbyname(host)
        except OSError:
            # Host-network apps cannot resolve internal app hostnames; the Mosquitto app listens on the host.
            host = "127.0.0.1"
    return {
        "mqtt_broker": host,
        "mqtt_port": data.get("port"),
        "mqtt_username": data.get("username"),
        "mqtt_password": data.get("password"),
    }


def build_env(options, service):
    """Map options to environment variables. Non-empty options override the MQTT service settings."""
    merged = {k: v for k, v in service.items() if v not in ("", None)}
    merged.update({k: v for k, v in options.items() if v not in ("", None)})
    return {key.upper(): str(value) for key, value in merged.items()}


if __name__ == "__main__":
    options = read_options()
    service = mqtt_service() if options else {}
    env = build_env(options, service)
    os.environ.update(env)
    if options:
        source = "app options" if options.get("mqtt_broker") else "Home Assistant MQTT service"
        print(f"MQTT broker {env.get('MQTT_BROKER', 'localhost')}:{env.get('MQTT_PORT', '1883')} from {source}", flush=True)
    os.execvp("python", ["python", "main.py"])
