"""Container entrypoint: exposes Home Assistant app options as environment variables, then starts the bridge.

Outside Home Assistant (Docker Compose) there is no /data/options.json and the .env file is used as before.
"""
import json
import os

try:
    with open("/data/options.json") as f:
        options = json.load(f)
except FileNotFoundError:
    options = {}

# Option keys are the env var names in lowercase (mqtt_broker -> MQTT_BROKER); empty values are left unset.
for key, value in options.items():
    if value not in ("", None):
        os.environ[key.upper()] = str(value)

os.execvp("python", ["python", "main.py"])
