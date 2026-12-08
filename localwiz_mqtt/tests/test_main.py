import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402

APP_DIR = Path(__file__).resolve().parent.parent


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


def test_entry_maps_options_to_environment():
    with tempfile.TemporaryDirectory() as tmp:
        options = Path(tmp) / "options.json"
        options.write_text(json.dumps({"mqtt_broker": "core-mosquitto", "mqtt_port": 1883, "mqtt_username": ""}))
        script = (APP_DIR / "entry.py").read_text()
        script = script.replace("/data/options.json", str(options))
        script = script.replace('os.execvp("python", ["python", "main.py"])',
                                'print(json.dumps({k: os.environ.get(k) for k in ["MQTT_BROKER", "MQTT_PORT", "MQTT_USERNAME"]}))')
        env = {k: v for k, v in os.environ.items() if not k.startswith("MQTT_")}
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=True)
        assert json.loads(result.stdout) == {"MQTT_BROKER": "core-mosquitto", "MQTT_PORT": "1883", "MQTT_USERNAME": None}


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"{name} passed")
