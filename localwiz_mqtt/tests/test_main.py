import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import entry  # noqa: E402
import main  # noqa: E402


def make_client():
    client = main.MQTTClient.__new__(main.MQTTClient)
    client.base_topic = "wiz/lights"
    client.status_topic = "wiz/lights/status"
    client.ha_prefix = "homeassistant"
    return client


def test_discovery_config_contains_topics_and_device():
    light = main.LightInfo(ip="192.168.2.198", mac="444f8e4f7688", state=True, brightness=100, color=None,
                           model="ESP01_SHDW1_31", firmware_version="1.33.1")
    topic, config = make_client()._discovery_config(light)
    assert topic == "homeassistant/light/wiz_444f8e4f7688/config"
    assert config["unique_id"] == "wiz_444f8e4f7688"
    assert config["command_topic"] == "wiz/lights/444f8e4f7688/set/command"
    assert config["brightness_command_topic"] == config["command_topic"]
    assert config["state_topic"] == "wiz/lights/444f8e4f7688/state"
    assert config["brightness_state_topic"] == "wiz/lights/444f8e4f7688/brightness"
    assert config["brightness_scale"] == 255
    assert [a["topic"] for a in config["availability"]] == ["wiz/lights/status", "wiz/lights/444f8e4f7688/connected"]
    assert config["device"]["connections"] == [["mac", "44:4f:8e:4f:76:88"]]
    assert config["device"]["sw_version"] == "1.33.1"


def test_discovery_config_omits_unknown_firmware():
    light = main.LightInfo(ip="192.168.2.198", mac="444f8e4f7688", state=False, brightness=0, color=None)
    _, config = make_client()._discovery_config(light)
    assert "sw_version" not in config["device"]
    assert config["device"]["model"] == "WiZ light"


def test_build_env_prefers_options_over_service():
    env = entry.build_env(
        {"mqtt_broker": "", "mqtt_username": "app", "discovery_interval": 30},
        {"mqtt_broker": "127.0.0.1", "mqtt_port": 1883, "mqtt_username": "addons", "mqtt_password": "secret"},
    )
    assert env == {"MQTT_BROKER": "127.0.0.1", "MQTT_PORT": "1883", "MQTT_USERNAME": "app",
                   "MQTT_PASSWORD": "secret", "DISCOVERY_INTERVAL": "30"}


def test_read_options_returns_empty_without_file():
    assert entry.read_options("/nonexistent/options.json") == {}


def test_mqtt_service_requires_supervisor_token():
    os.environ.pop("SUPERVISOR_TOKEN", None)
    assert entry.mqtt_service() == {}


def test_mqtt_service_falls_back_to_second_url_and_localhost():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["auth"] = self.headers.get("Authorization")
            body = json.dumps({"result": "ok", "data": {"host": "core-mosquitto.invalid", "port": 1883,
                                                        "username": "addons", "password": "secret"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    os.environ["SUPERVISOR_TOKEN"] = "token"
    entry.SERVICE_URLS = ("http://127.0.0.1:1/services/mqtt", f"http://127.0.0.1:{server.server_port}/services/mqtt")
    try:
        assert entry.mqtt_service() == {"mqtt_broker": "127.0.0.1", "mqtt_port": 1883,
                                        "mqtt_username": "addons", "mqtt_password": "secret"}
        assert seen["auth"] == "Bearer token"
    finally:
        os.environ.pop("SUPERVISOR_TOKEN", None)
        server.server_close()


def test_broadcast_addresses_default_to_limited_broadcast():
    os.environ.pop("BROADCAST_ADDRESSES", None)
    assert main.get_broadcast_addresses() == ["255.255.255.255"]
    os.environ["BROADCAST_ADDRESSES"] = "192.168.2.255, ,10.0.0.255"
    try:
        assert main.get_broadcast_addresses() == ["192.168.2.255", "10.0.0.255"]
    finally:
        os.environ.pop("BROADCAST_ADDRESSES")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"{name} passed")
