import asyncio
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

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


def test_build_env_defaults_broker_to_mosquitto_app():
    assert entry.build_env({"mqtt_topic": "wiz/lights"}, {}) == {"MQTT_BROKER": "core-mosquitto", "MQTT_TOPIC": "wiz/lights"}
    assert entry.build_env({}, {}) == {}


def test_read_options_returns_empty_without_file():
    assert entry.read_options("/nonexistent/options.json") == {}


def test_mqtt_service_requires_supervisor_token():
    os.environ.pop("SUPERVISOR_TOKEN", None)
    assert entry.mqtt_service() == {}


def test_mqtt_service_falls_back_to_second_url():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["auth"] = self.headers.get("Authorization")
            body = json.dumps({"result": "ok", "data": {"host": "core-mosquitto", "port": 1883,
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
        assert entry.mqtt_service() == {"mqtt_broker": "core-mosquitto", "mqtt_port": 1883,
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


MAC = "444f8e4f7688"


class FakeBulb:
    """Stands in for pywizlight.wizlight; records whether the connection was closed."""
    instances = []

    def __init__(self, ip, mac=MAC, fail=False):
        self.ip, self.mac, self.fail, self.closed = ip, mac, fail, False
        FakeBulb.instances.append(self)

    async def updateState(self):
        if self.fail:
            raise OSError("timeout")
        return SimpleNamespace(pilotResult={"state": True, "dimming": 80})

    async def async_close(self):
        self.closed = True


class FakeMQTT:
    """Stands in for paho.mqtt.client.Client; records retained publishes."""

    def __init__(self):
        self.online = True
        self.published = {}

    def is_connected(self):
        return self.online

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published[topic] = payload
        return SimpleNamespace(wait_for_publish=lambda timeout=None: None)

    def subscribe(self, topic, qos=0):
        return (0, 1)


def make_bridge():
    bridge = make_client()
    bridge.client = FakeMQTT()
    bridge.discovery_topic = "wiz/lights/discovery"
    bridge.announced = set()
    bridge.lights = {}
    bridge.groups = {}
    bridge.connected = True
    return bridge


def scan(responses, previous=None):
    """Run one discovery cycle where the broadcast returns the given bulbs."""
    async def fake_discover(broadcast_space):
        return responses

    main.discovery.discover_lights = fake_discover
    lights = asyncio.run(main.discover_lights(previous))
    return lights, {light.mac: light for light in lights}


def test_light_with_new_ip_is_updated_while_broker_is_down():
    bridge = make_bridge()
    lights, previous = scan([FakeBulb("192.168.2.198")])
    bridge.publish_lights(lights)
    bridge.client.online = False
    lights, previous = scan([FakeBulb("192.168.2.199")], previous)
    bridge.publish_lights(lights)
    assert bridge.lights[MAC].ip == "192.168.2.199"
    assert bridge.lights[MAC].connected


def test_broker_restart_republishes_discovery_and_state():
    bridge = make_bridge()
    lights, _ = scan([FakeBulb("192.168.2.198")])
    bridge.publish_lights(lights)
    # Broker restarts without persistence: retained messages are gone.
    bridge._on_disconnect(bridge.client, None, None, 7)
    bridge.client.published.clear()
    bridge._on_connect(bridge.client, None, None, 0)
    published = bridge.client.published
    assert published["wiz/lights/status"] == "online"
    assert f"homeassistant/light/wiz_{MAC}/config" in published
    assert published[f"wiz/lights/{MAC}/state"] == "ON"
    assert published[f"wiz/lights/{MAC}/connected"] == "online"


def test_light_goes_offline_after_misses_and_recovers():
    os.environ.pop("OFFLINE_AFTER_MISSES", None)
    lights, previous = scan([FakeBulb("192.168.2.198")])
    for expected in (True, True, False):
        lights, previous = scan([], previous)
        assert lights[0].connected is expected
    # Offline and still missing: dropped from the cycle result, so it is not republished.
    lights, previous = scan([], previous)
    assert lights == []
    lights, previous = scan([FakeBulb("192.168.2.198")], previous)
    assert previous[MAC].connected and previous[MAC].missed_count == 0


def test_long_run_closes_every_bulb_and_keeps_one_entry_per_light():
    FakeBulb.instances.clear()
    bridge = make_bridge()
    previous = {}
    for cycle in range(2000):
        responses = [FakeBulb(f"192.168.2.{100 + cycle % 50}", fail=cycle % 7 == 0)] if cycle % 5 else []
        lights, previous = scan(responses, previous)
        bridge.publish_lights(lights)
    assert all(bulb.closed for bulb in FakeBulb.instances)
    assert list(bridge.lights) == [MAC]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"{name} passed")
