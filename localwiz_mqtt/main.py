import asyncio
import json
import logging
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional, Tuple, Callable, Awaitable

# Configure logging
def setup_logging(level=logging.INFO):
    """Set up basic logging configuration.
    
    Args:
        level: Logging level (e.g., logging.INFO, logging.DEBUG)
    """
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    logging.basicConfig(
        level=level,
        format=log_format,
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    # Set log level for external libraries
    logging.getLogger('asyncio').setLevel(logging.WARNING)
    logging.getLogger('paho').setLevel(logging.WARNING)
    return logging.getLogger(__name__)

# Get log level from environment variable
log_level = getattr(logging, os.getenv('LOG_LEVEL', 'INFO').upper(), logging.INFO)
logger = setup_logging(log_level)

# Global flag to control the main loop
running = True

import paho.mqtt.client as mqtt
from dotenv import load_dotenv
from pywizlight import discovery, wizlight, PilotBuilder

# Load environment variables from .env file
load_dotenv()

def get_broadcast_addresses():
    """Get broadcast addresses from environment variable or use defaults."""
    default_addresses = [
        "10.102.255.255",  # Your specific network
    ]
    
    env_addresses = os.getenv('BROADCAST_ADDRESSES')
    if env_addresses:
        return [addr.strip() for addr in env_addresses.split(',')]
    return default_addresses

def _normalize_mac(mac: str) -> str:
    """Normalize a MAC address to lowercase without separators (matches light registry keys)."""
    return mac.replace(':', '').strip().lower()

def get_light_groups():
    """Get light group definitions from environment variables.

    Any env var named GROUP_<NAME>=mac,mac,... defines a group. The group name is
    the part after GROUP_, lowercased; members are normalized MACs (colons optional).
    Returns a dict mapping group name -> list of member MACs.
    """
    groups = {}
    for key, value in os.environ.items():
        if not key.startswith('GROUP_'):
            continue
        name = key[len('GROUP_'):].strip().lower()
        if not name or not value:
            continue
        members = [_normalize_mac(m) for m in value.split(',') if m.strip()]
        if members:
            groups[name] = members
    return groups

@dataclass
class LightInfo:
    ip: str
    mac: str
    state: bool
    brightness: Optional[int]
    color: Optional[tuple]
    model: Optional[str] = None
    firmware_version: Optional[str] = None
    connected: bool = True  # Track if light is currently connected
    missed_count: int = 0  # Consecutive discovery cycles this light was not seen
    last_seen: Optional[float] = None  # Unix time this light last actually responded
    
    @classmethod
    def from_bulb_state(cls, bulb, state, previous_light=None):
        """Create a LightInfo instance from a bulb and its state."""
        mac = bulb.mac.lower()
        
        # Safely get model and firmware version with fallbacks
        try:
            model = state.get('module_name') or (previous_light.model if previous_light else None)
        except (AttributeError, KeyError):
            model = previous_light.model if previous_light else None
            
        try:
            fw_version = state.get('fw_version') or (previous_light.firmware_version if previous_light else None)
        except (AttributeError, KeyError):
            fw_version = previous_light.firmware_version if previous_light else None
        
        # Get the current state and brightness
        light_state = state.get('state', False)
        brightness = state.get('dimming', 100) if light_state else 0
        
        # Check for circadian mode or other special modes
        scene_id = state.get('sceneId')
        is_circadian = scene_id and 'circadian' in str(scene_id).lower()
        
        # If in circadian mode, ensure light is reported as on with the current brightness
        if is_circadian and brightness > 0:
            light_state = True
        # Only force state to off if not in a special mode and brightness is 0
        elif brightness == 0 and light_state and not is_circadian:
            light_state = False
            
        return cls(
            ip=bulb.ip,
            mac=mac,
            state=light_state,
            brightness=brightness if light_state else 0,
            color=state.get('rgb', (255, 255, 255)) if light_state else None,
            model=model,
            firmware_version=fw_version,
            connected=True,
            missed_count=0,
            last_seen=time.time()
        )

class MQTTClient:
    def __init__(self):
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.broker = os.getenv('MQTT_BROKER', 'localhost')
        self.port = int(os.getenv('MQTT_PORT', 1883))
        self.username = os.getenv('MQTT_USERNAME')
        self.password = os.getenv('MQTT_PASSWORD')
        self.base_topic = os.getenv('MQTT_TOPIC', 'wiz/lights').rstrip('/')
        self.discovery_topic = f"{self.base_topic}/discovery"
        self.status_topic = f"{self.base_topic}/status"
        self.ha_prefix = os.getenv('HA_DISCOVERY_PREFIX', 'homeassistant').rstrip('/')
        self.announced = set()  # MACs with a published Home Assistant discovery config
        self.connected = False
        self.lights = {}  # Store light information by MAC
        self.groups = get_light_groups()  # group name -> list of member MACs
        if self.groups:
            for name, members in self.groups.items():
                logger.info(f"Loaded light group '{name}' with {len(members)} member(s): {', '.join(members)}")
        else:
            logger.info("No light groups configured (define GROUP_<NAME>=mac,mac in .env)")
        self.loop = asyncio.new_event_loop()
        self._task = None
        self._stop_event = asyncio.Event()
        self.logger = logging.getLogger(__name__)
        try:
            self._connect()
            self.connected = True
        except Exception as e:
            logger.warning(f"Could not connect to MQTT broker: {e}")
            logger.warning("Will continue without MQTT functionality")
    
    def _connect(self):
        # Set up callbacks
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.on_publish = self._on_publish
        
        if self.username and self.password:
            self.client.username_pw_set(self.username, self.password)
        self.client.will_set(self.status_topic, "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=60)
        logger.info(f"Connecting to MQTT broker at {self.broker}:{self.port}")
        # connect_async retries in the network loop until the broker is reachable.
        self.client.connect_async(self.broker, self.port, 60)
        self.client.loop_start()
        
        # Start the event loop in a separate thread if not already running
        if not hasattr(self, '_loop_thread') or not self._loop_thread.is_alive():
            self._stop_event.clear()
            self._loop_thread = threading.Thread(target=self._run_event_loop, daemon=True)
            self._loop_thread.start()
    
    def _run_event_loop(self):
        """Run the asyncio event loop in a separate thread."""
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()
    
    def stop(self):
        """Stop the MQTT client and event loop."""
        if hasattr(self, 'client'):
            self.client.loop_stop()
            self.client.disconnect()
        if hasattr(self, 'loop') and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if hasattr(self, '_loop_thread') and self._loop_thread.is_alive():
            self._loop_thread.join()
        
    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            logger.info("Connected to MQTT broker")
            client.publish(self.status_topic, "online", qos=1, retain=True)
            client.subscribe(f"{self.ha_prefix}/status", qos=1)
            # Re-announce after a reconnect: the broker may have lost retained configs.
            self.announced.clear()
            self._announce_all()
            # Subscribe to command topics
            command_topic = f"{self.base_topic}/+/set/#"  # Subscribe to all set commands
            group_command_topic = f"{self.base_topic}/groups/+/set/#"  # Group set commands
            logger.debug(f"Subscribing to command topics: {command_topic}, {group_command_topic}")
            try:
                result = client.subscribe(command_topic, qos=1)
                logger.debug(f"Subscription result: {result}")
                group_result = client.subscribe(group_command_topic, qos=1)
                logger.debug(f"Group subscription result: {group_result}")
            except Exception as e:
                logger.error(f"Failed to subscribe to command topic: {e}")
        else:
            logger.error(f"Failed to connect to MQTT broker with code: {rc}")
            
    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        if rc != 0:
            logger.warning(f"Unexpected MQTT disconnection (code: {rc}). Reconnecting.")

    def _on_publish(self, client, userdata, mid, rc=None, properties=None):
        logger.debug(f"Message published (mid: {mid})")

    def _discovery_config(self, light: LightInfo) -> Tuple[str, Dict[str, Any]]:
        """Return the Home Assistant MQTT discovery topic and config for a light."""
        mac = light.mac.replace(':', '').lower()
        base = f"{self.base_topic}/{mac}"
        config = {
            "name": None,
            "unique_id": f"wiz_{mac}",
            "command_topic": f"{base}/set/command",
            "state_topic": f"{base}/state",
            "brightness_command_topic": f"{base}/set/command",
            "brightness_state_topic": f"{base}/brightness",
            "brightness_scale": 255,
            # The bulb reports dimming in percent; commands use 0-255.
            "brightness_value_template": "{{ (value | int * 255 / 100) | round(0) | int }}",
            "availability": [
                {"topic": self.status_topic},
                {"topic": f"{base}/connected"},
            ],
            "availability_mode": "all",
            "qos": 1,
            "device": {
                "identifiers": [f"wiz_{mac}"],
                "connections": [["mac", ":".join(mac[i:i + 2] for i in range(0, 12, 2))]],
                "manufacturer": "WiZ",
                "model": light.model or "WiZ light",
                "name": f"WiZ {mac[-6:]}",
                **({"sw_version": light.firmware_version} if light.firmware_version else {}),
            },
        }
        return f"{self.ha_prefix}/light/wiz_{mac}/config", config

    def _announce(self, light: LightInfo) -> None:
        """Publish the Home Assistant discovery config for a light once per connection."""
        mac = light.mac.replace(':', '').lower()
        if mac in self.announced or not self.client.is_connected():
            return
        topic, config = self._discovery_config(light)
        self.client.publish(topic, json.dumps(config), qos=1, retain=True)
        self.announced.add(mac)
        logger.info(f"Published Home Assistant discovery config for light {mac}")

    def _announce_all(self) -> None:
        for light in list(self.lights.values()):
            self._announce(light)
        
    def _on_message(self, client, userdata, msg):
        """Handle incoming MQTT messages."""
        if msg.topic == f"{self.ha_prefix}/status":
            if msg.payload == b"online":
                logger.info("Home Assistant came online; republishing discovery configs")
                self.announced.clear()
                self._announce_all()
            return
        try:
            logger.debug(f"\nINCOMING MESSAGE:")
            logger.debug(f"  Topic: {msg.topic}")
            logger.debug(f"  QoS: {msg.qos}")
            logger.debug(f"  Retain: {msg.retain}")
            
            # Try to parse JSON payload
            try:
                payload = msg.payload.decode('utf-8')
                logger.debug(f"  Payload: {payload}")
                try:
                    json_payload = json.loads(payload)
                    logger.debug("  JSON Parsed:")
                    if isinstance(json_payload, dict):
                        for k, v in json_payload.items():
                            logger.debug(f"    {k}: {v}")
                    else:
                        logger.debug(f"    {json_payload}")
                except json.JSONDecodeError:
                    logger.debug("  Payload is not valid JSON")
            except UnicodeDecodeError:
                logger.debug(f"  Payload (binary): {msg.payload}")
                
            # Process the message based on topic
            self._process_message(msg.topic, msg.payload)
            
        except Exception as e:
            logger.error(f"Error processing incoming message: {e}", exc_info=True)
    
    def _process_message(self, topic, payload):
        """Process incoming MQTT messages and react accordingly."""
        try:
            logger.debug(f"Processing message for topic: {topic}")
            
            # Extract MAC address and command from topic
            parts = topic.split('/')
            if len(parts) >= 4 and parts[-2] == 'set' and parts[-1] == 'command':
                # Get payload as string
                try:
                    payload_str = payload.decode('utf-8').strip().upper()
                    logger.debug(f"Command: {payload_str}")
                except UnicodeDecodeError:
                    logger.debug(f"Binary payload: {payload}")
                    return
                except Exception as e:
                    logger.error(f"Error processing payload: {e}", exc_info=True)
                    return

                # Determine the target lights: a single light or a group of lights.
                # Group commands look like {base}/groups/{name}/set/command.
                if len(parts) >= 5 and parts[-4] == 'groups':
                    group_name = parts[-3]
                    logger.debug(f"Command for group {group_name}")
                    if group_name not in self.groups:
                        logger.error(f"Unknown group: {group_name}")
                        return
                    targets = []
                    for member_mac in self.groups[group_name]:
                        if member_mac in self.lights:
                            targets.append((member_mac, self.lights[member_mac].ip))
                        else:
                            logger.warning(f"Group '{group_name}' member {member_mac} not discovered yet; skipping")
                    if not targets:
                        logger.error(f"No discovered members to control in group '{group_name}'")
                        return
                    label = f"group '{group_name}'"
                else:
                    mac = parts[-3]  # Extract MAC from topic
                    logger.debug(f"Command for light {mac}")
                    # Check if we know about this light
                    if mac not in self.lights:
                        logger.error(f"Unknown light with MAC: {mac}")
                        return
                    targets = [(mac, self.lights[mac].ip)]
                    label = f"light {mac}"

                # Run the coroutine in the event loop, applying the command to every target
                async def _run_control():
                    try:
                        if payload_str in ['ON', 'OFF']:
                            ok = [await self._control_light(ip, 'on' if payload_str == 'ON' else 'off') for _, ip in targets]
                            result = f"Turned {label} {payload_str}"
                        elif payload_str.isdigit():
                            brightness = int(payload_str)
                            if not 0 <= brightness <= 255:
                                logger.error(f"Brightness {brightness} out of range (0-255)")
                                return
                            ok = [await self._control_light(ip, 'brightness', brightness=brightness) for _, ip in targets]
                            result = f"Set brightness for {label} to {brightness}"
                        else:
                            logger.error(f"Unsupported command: {payload_str}")
                            return
                        if all(ok):
                            logger.info(result)
                        else:
                            logger.error(f"Command failed for {ok.count(False)} of {len(ok)} light(s): {result}")
                        for target_mac, target_ip in targets:
                            await self._refresh_light(target_mac, target_ip)
                        self._publish_groups()
                    except Exception as e:
                        logger.error(f"Error in control task: {e}", exc_info=True)

                # Schedule the coroutine to run in the event loop
                asyncio.run_coroutine_threadsafe(_run_control(), self.loop)
            else:
                logger.debug(f"Unsupported topic format: {topic}")
            
            logger.debug("Message processing complete")
            
        except Exception as e:
            logger.error(f"Error in message processing: {e}")
            import traceback
            traceback.print_exc()
    
    async def _refresh_light(self, mac: str, ip: str) -> None:
        """Read the bulb state after a command and publish it without waiting for the next discovery cycle."""
        light_info = self.lights.get(mac)
        if light_info is None:
            return
        bulb = wizlight(ip)
        try:
            state = await bulb.updateState()
            pilot = getattr(state, 'pilotResult', None) or {}
            on = bool(pilot.get('state', False))
            light_info.state = on
            light_info.brightness = pilot.get('dimming', light_info.brightness) if on else 0
            light_info.connected = True
            light_info.missed_count = 0
            light_info.last_seen = time.time()
            self._publish_individual_states(light_info)
        except Exception as e:
            logger.warning(f"Could not read state of light {mac} after command: {e}")
        finally:
            await bulb.async_close()

    async def _control_light(self, ip, action, **kwargs) -> bool:
        """Send a command to a light. Returns True if the light accepted it."""
        light = wizlight(ip)
        try:
            if action == 'on':
                await light.turn_on()
            elif action == 'off':
                await light.turn_off()
            elif action == 'brightness' and 'brightness' in kwargs:
                await light.turn_on(PilotBuilder(brightness=kwargs['brightness']))
            elif action == 'color' and 'rgb' in kwargs:
                await light.turn_on(PilotBuilder(rgb=kwargs['rgb']))
            else:
                return False
            return True
        except Exception as e:
            logger.error(f"Light at {ip} rejected command '{action}': {e}")
            return False
        finally:
            await light.async_close()

    def publish_lights(self, lights: List[LightInfo]) -> None:
        """Publish discovered lights to MQTT topics."""
        if not self.connected or not hasattr(self, 'client') or not self.client.is_connected():
            logger.warning("Not connected to MQTT broker. Cannot publish lights.")
            return
            
        # Update our internal registry of lights
        for light in lights:
            self.lights[light.mac.replace(':', '').lower()] = light
            
        try:
            logger.debug(f"Publishing {len(lights)} lights to MQTT")
            
            # Get connected and total light counts
            connected_lights = sum(1 for light in lights if light.connected)
            
            # Publish discovery message
            discovery_payload = {
                "total_lights": len(self.lights),
                "connected_lights": connected_lights,
                "timestamp": int(time.time())
            }
            
            self.client.publish(
                self.discovery_topic,
                json.dumps(discovery_payload),
                qos=1,
                retain=True
            )
            
            # Publish each light's state
            for light in lights:
                self._announce(light)
                try:
                    light_mac = light.mac.replace(':', '').lower()
                    light_topic = f"{self.base_topic}/{light_mac}"
                    
                    # Create a dictionary with light info
                    light_dict = {
                        "ip": light.ip,
                        "mac": light.mac,
                        "state": "ON" if light.connected and light.state else "OFF",
                        "brightness": light.brightness if light.connected else 0,
                        "color": light.color if light.connected else None,
                        "model": light.model,
                        "firmware": light.firmware_version,
                        "connected": light.connected,
                        "last_seen": int(light.last_seen) if light.last_seen else None,
                        "status": "online" if light.connected else "offline"
                    }
                    
                    # Publish to the light's topic with retain=True to ensure status persists
                    try:
                        self.client.publish(
                            light_topic,
                            json.dumps({k: v for k, v in light_dict.items() if v is not None}, default=str),
                            qos=1,
                            retain=True
                        )
                        
                        # Explicitly publish the connection status with retain=True
                        self.client.publish(
                            f"{light_topic}/connected",
                            "online" if light.connected else "offline",
                            qos=1,
                            retain=True
                        )
                    except Exception as e:
                        logger.error(f"Error publishing to MQTT for light {light.mac}: {e}")
                    
                    # Publish individual states
                    self._publish_individual_states(light)
                    
                except Exception as e:
                    logger.error(f"Error publishing light {light.mac}: {e}")

            # Publish aggregated status for each configured group
            self._publish_groups()

            logger.debug(f"Published light data ({connected_lights}/{len(self.lights)} connected)")
            
        except Exception as e:
            logger.error(f"Error in publish_lights: {e}")
            
    def _publish_individual_states(self, light: LightInfo) -> None:
        """Publish individual state topics for each light attribute."""
        if not self.client.is_connected():
            return
            
        try:
            light_mac = light.mac.replace(':', '').lower()
            base_topic = f"{self.base_topic}/{light_mac}"
            
            # Publish individual state updates
            states = {
                'state': ('ON' if light.connected and light.state else 'OFF', 'State'),
                'brightness': (light.brightness if light.connected and light.brightness is not None else 0, 'Brightness'),
                'color': (light.color if light.connected else None, 'Color'),
                'model': (light.model, 'Model'),
                'firmware': (light.firmware_version, 'Firmware'),
                'connected': ('online' if light.connected else 'offline', 'Connection Status')
            }
            
            for key, (value, name) in states.items():
                try:
                    topic = f"{base_topic}/{key}"
                    # Skip None values
                    if value is None:
                        continue
                        
                    # Convert value to JSON string if it's a complex type
                    if isinstance(value, (list, tuple, dict)):
                        payload = json.dumps(value, default=str)
                    else:
                        payload = value
                    
                    # Ensure payload is a string for MQTT
                    if not isinstance(payload, (str, int, float, bool)):
                        payload = json.dumps(payload, default=str)
                        
                    self.client.publish(
                        topic,
                        payload=payload,
                        qos=1,
                        retain=True
                    )
                    
                except Exception as e:
                    logger.error(f"Error publishing {name} to {topic}: {e}")
                    
        except Exception as e:
            logger.error(f"Error in _publish_individual_states: {e}")

    def _publish_groups(self) -> None:
        """Publish aggregated status for each configured light group.

        A group is ON if any member is on; its brightness is the average brightness
        of the members that are currently on. Uses the accumulated light registry so
        members are included even if they were not in the latest discovery batch.
        """
        if not self.groups or not self.client.is_connected():
            return

        for name, members in self.groups.items():
            try:
                member_lights = [self.lights[m] for m in members if m in self.lights]
                members_online = sum(1 for l in member_lights if l.connected)
                on_lights = [l for l in member_lights if l.connected and l.state]
                members_on = len(on_lights)
                group_on = members_on > 0

                if on_lights:
                    brightness = round(
                        sum((l.brightness or 0) for l in on_lights) / len(on_lights)
                    )
                else:
                    brightness = 0

                group_topic = f"{self.base_topic}/groups/{name}"
                group_dict = {
                    "state": "ON" if group_on else "OFF",
                    "brightness": brightness,
                    "members_total": len(members),
                    "members_online": members_online,
                    "members_on": members_on,
                    "connected": members_online > 0,
                    "status": "online" if members_online > 0 else "offline",
                }

                self.client.publish(
                    group_topic,
                    json.dumps(group_dict, default=str),
                    qos=1,
                    retain=True,
                )
                # Individual sub-topics, mirroring per-light publishing
                self.client.publish(f"{group_topic}/state", group_dict["state"], qos=1, retain=True)
                self.client.publish(f"{group_topic}/brightness", brightness, qos=1, retain=True)
                self.client.publish(
                    f"{group_topic}/connected",
                    "online" if members_online > 0 else "offline",
                    qos=1,
                    retain=True,
                )
            except Exception as e:
                logger.error(f"Error publishing group {name}: {e}")

async def discover_lights(previous_lights: Dict[str, LightInfo] = None) -> List[LightInfo]:
    logger.debug("Scanning for WiZ lights")
    # Get broadcast addresses from .env file or use defaults
    broadcast_addresses = get_broadcast_addresses()
    # A light is only marked offline after this many consecutive missed discovery
    # cycles, so transient packet drops don't flap it offline.
    offline_after = max(1, int(os.getenv('OFFLINE_AFTER_MISSES', '3')))
    discovered_lights = []
    current_macs = set()
    
    bulbs = []
    for addr in broadcast_addresses:
        try:
            logger.debug(f"Trying broadcast address: {addr}")
            found = await discovery.discover_lights(broadcast_space=addr)
            if found:
                bulbs.extend(found)
                logger.debug(f"Found {len(found)} lights on {addr}")
        except Exception as e:
            logger.error(f"  Error discovering on {addr}: {e}")
    
    if not bulbs:
        # No response at all this cycle. Don't return early — fall through so the
        # stickiness logic below treats every known light as "missed once" rather
        # than immediately flapping them all offline.
        logger.warning("No WiZ lights responded to discovery this cycle")
    else:
        logger.debug(f"Found {len(bulbs)} WiZ lights")
    
    # Track which MACs we've found in this discovery
    found_macs = set()
    
    # Process each discovered bulb
    for bulb in bulbs:
        try:
            # Get the state of the bulb
            state = await bulb.updateState()
            mac = bulb.mac.lower()
            found_macs.add(mac)
            
            # Debug: Print complete state object info
            logger.debug(f"BULB STATE INSPECTION - IP: {bulb.ip}, MAC: {mac}")
            
            # 1. Print state object type and attributes
            logger.debug(f"State object type: {type(state).__name__}")
            if hasattr(state, '__dict__'):
                logger.debug("State object attributes:")
                for attr, value in state.__dict__.items():
                    logger.debug(f"  {attr}: {value} ({type(value).__name__})")
            
            # 2. Try to get state dict in different ways
            state_dict = {}
            
            # First check for pilotResult which contains the actual state
            if hasattr(state, 'pilotResult'):
                pilot_result = getattr(state, 'pilotResult', {})
                if isinstance(pilot_result, dict):
                    logger.debug("State from pilotResult:")
                    for key, value in pilot_result.items():
                        logger.debug(f"  {key}: {value} ({type(value).__name__})")
                    state_dict.update(pilot_result)
            
            # Then check _state
            if hasattr(state, '_state'):
                _state = getattr(state, '_state', {})
                logger.debug("State from _state attribute:")
                for key, value in _state.items():
                    if key not in state_dict:  # Don't override pilotResult values
                        logger.debug(f"  {key}: {value} ({type(value).__name__})")
                        state_dict[key] = value
            
            # 3. Try to get state using get_state() if it exists
            if hasattr(state, 'get_state'):
                try:
                    state_method_dict = state.get_state()
                    logger.debug("State from get_state() method:")
                    if isinstance(state_method_dict, dict):
                        for key, value in state_method_dict.items():
                            logger.debug(f"  {key}: {value} ({type(value).__name__})")
                        state_dict.update(state_method_dict)
                except Exception as e:
                    logger.error(f"Error calling get_state(): {e}")
            
            # 4. Try direct attribute access for known important fields
            logger.debug("Direct attribute access:")
            for attr in ['state', 'get_state', 'brightness', 'dimming', 'sceneId', 'scene', 'scene_name', 'get_scene']:
                if hasattr(state, attr):
                    try:
                        value = getattr(state, attr)
                        if callable(value):
                            try:
                                value = value()
                                logger.debug(f"  {attr} (method result): {value} ({type(value).__name__})")
                                if isinstance(value, dict):
                                    state_dict.update(value)
                            except Exception as e:
                                logger.debug(f"  {attr} (method call failed): {e}")
                        else:
                            logger.debug(f"  {attr}: {value} ({type(value).__name__})")
                            state_dict[attr] = value
                    except Exception as e:
                        logger.error(f"  Error accessing {attr}: {e}")
            
            logger.debug(f"Final state_dict: {state_dict}")
            
            # Check if we already know about this light
            previous_light = previous_lights.get(mac) if previous_lights else None
            
            # Create or update light info using the new factory method
            light_info = LightInfo.from_bulb_state(bulb, state_dict, previous_light)
            
            if previous_light:
                if not previous_light.connected:
                    logger.info(f"Light {mac} has reconnected")
                # Preserve previous values if not available in current state
                light_info.model = light_info.model or previous_light.model
                light_info.firmware_version = light_info.firmware_version or previous_light.firmware_version
            else:
                logger.info(f"Discovered new light: {mac} at {bulb.ip}")
            
            discovered_lights.append(light_info)
            
            # Print light info
            status = "CONNECTED" if light_info.connected else "DISCONNECTED"
            logger.debug(f"Light: {light_info.model or 'Unknown model'} ({status})")
            logger.debug(f"  IP: {light_info.ip}")
            logger.debug(f"  MAC: {light_info.mac}")
            if light_info.firmware_version:
                logger.debug(f"  Firmware: {light_info.firmware_version}")
            logger.debug(f"  State: {'On' if light_info.state else 'Off'}")
            logger.debug(f"  Brightness: {light_info.brightness}%" if light_info.brightness is not None else "  Brightness: N/A")
            logger.debug(f"  Color: {light_info.color}" if light_info.color else "  Color: White")
            
            # Close the connection to prevent resource warnings
            await bulb.async_close()
            
        except Exception as e:
            logger.error(f"  Error getting state for bulb {bulb.ip}: {e}")
    
    # Handle lights that were known previously but did not respond this cycle.
    # A light stays "online" through up to `offline_after` consecutive misses so a
    # dropped discovery packet doesn't flap it offline; it is only marked offline
    # once the miss count reaches the threshold. Missing-but-still-online lights are
    # re-emitted every cycle so their miss counter persists in the tracking dict.
    if previous_lights:
        for mac, light in previous_lights.items():
            if mac in found_macs:
                continue
            light.missed_count = (light.missed_count or 0) + 1
            if light.connected and light.missed_count >= offline_after:
                # Grace period exhausted — now really offline.
                light.connected = False
                logger.warning(f"Light {mac} is now disconnected (missed {light.missed_count} discovery cycles)")
                if light not in discovered_lights:
                    discovered_lights.append(light)
            elif light.connected:
                # Within grace period — keep reporting it online.
                logger.debug(f"Light {mac} not seen this cycle ({light.missed_count}/{offline_after}); keeping online")
                if light not in discovered_lights:
                    discovered_lights.append(light)
            # Already offline and still missing: leave as-is, don't re-publish.

    return discovered_lights

async def control_light(ip, action, **kwargs):
    """Control a specific light by IP address."""
    light = wizlight(ip)
    try:
        if action == 'on':
            await light.turn_on()
            logger.info(f"Turned on light at {ip}")
        elif action == 'off':
            await light.turn_off()
            logger.info(f"Turned off light at {ip}")
        elif action == 'brightness' and 'brightness' in kwargs:
            await light.turn_on(PilotBuilder(brightness=kwargs['brightness']))
            logger.info(f"Set brightness to {kwargs['brightness']}% for light at {ip}")
        elif action == 'color' and 'rgb' in kwargs:
            await light.turn_on(PilotBuilder(rgb=kwargs['rgb']))
            logger.info(f"Set color to {kwargs['rgb']} for light at {ip}")
    except Exception as e:
        logger.error(f"Error controlling light at {ip}: {e}")
    finally:
        await light.async_close()

def main():
    # Initialize MQTT client
    mqtt_client = None
    try:
        mqtt_client = MQTTClient()
        # Give it a moment to connect
        time.sleep(1)
    except Exception as e:
        logger.warning(f"Warning: Could not initialize MQTT client: {e}")
        logger.info("Continuing without MQTT...")
    
    try:
        if len(sys.argv) > 1:
            # If command line arguments are provided, try to control a light or discover
            import argparse
            parser = argparse.ArgumentParser(description='Control WiZ lights')
            parser.add_argument('action', choices=['on', 'off', 'brightness', 'color', 'discover'], 
                            help='Action to perform')
            parser.add_argument('--ip', help='IP address of the light (not required for discover)')
            parser.add_argument('--brightness', type=int, help='Brightness level (0-255)')
            parser.add_argument('--rgb', nargs=3, type=int, help='RGB values as R G B (0-255 each)')
            
            args = parser.parse_args()
            
            if args.action == 'discover':
                lights = asyncio.run(discover_lights())
                if mqtt_client:
                    mqtt_client.publish_lights(lights)
            else:
                if not args.ip:
                    parser.error(f"IP address is required for action: {args.action}")
                if args.action == 'brightness' and not args.brightness:
                    parser.error("Brightness action requires --brightness argument")
                if args.action == 'color' and not args.rgb:
                    parser.error("Color action requires --rgb argument")
                    
                asyncio.run(control_light(args.ip, args.action, 
                                        brightness=args.brightness, 
                                        rgb=tuple(args.rgb) if args.rgb else None))
        else:
            # If no arguments, just discover and list lights and publish to MQTT
            lights = asyncio.run(discover_lights())
            if mqtt_client:
                mqtt_client.publish_lights(lights)
                
        # Give MQTT time to send all messages
        if mqtt_client:
            logger.info("Waiting for all MQTT messages to be delivered...")
            time.sleep(2)  # Give it time to send all messages
            
    except KeyboardInterrupt:
        logger.info("Script interrupted by user")
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if mqtt_client:
            logger.info("Disconnecting from MQTT...")
            mqtt_client.client.disconnect()
            mqtt_client.client.loop_stop()
        logger.info("Script finished.")

async def main_loop():
    """Main service loop."""
    global running
    
    # Reset running flag
    running = True
    
    # Initialize MQTT client
    mqtt_client = None
    try:
        mqtt_client = MQTTClient()
        # Give it a moment to connect
        await asyncio.sleep(1)
    except Exception as e:
        logger.warning(f"Could not initialize MQTT client: {e}")
        logger.warning("Running in local mode only (no MQTT)")
    
    logger.info("WiZ Light MQTT Service started. Press Ctrl+C to stop.")
    
    try:
        last_discovery = 0
        # Get discovery interval from environment variable, default to 300 seconds (5 minutes)
        discovery_interval = int(os.getenv('DISCOVERY_INTERVAL', '300'))
        logger.info(f"Discovery interval set to {discovery_interval} seconds")
        previous_lights = {}
        
        while running:
            current_time = time.time()
            
            # Run discovery if it's time
            if current_time - last_discovery >= discovery_interval:
                logger.debug("Running discovery")
                last_discovery = current_time
                try:
                    # Pass the previous lights to track connection status
                    lights = await discover_lights(previous_lights)
                    
                    # Update our previous_lights dictionary with the current state
                    previous_lights = {light.mac.lower(): light for light in lights}
                    
                    if mqtt_client and mqtt_client.connected:
                        mqtt_client.publish_lights(lights)
                except Exception as e:
                    logger.error(f"Error during discovery: {e}")
            
            # Sleep for a short time to prevent high CPU usage
            await asyncio.sleep(1)
            
    except asyncio.CancelledError:
        logger.info("Received shutdown signal...")
    except Exception as e:
        logger.error(f"Fatal error in main loop: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Clean up
        if mqtt_client:
            logger.info("Disconnecting from MQTT...")
            if mqtt_client.client.is_connected():
                mqtt_client.client.publish(mqtt_client.status_topic, "offline", retain=True, qos=1).wait_for_publish(2)
            mqtt_client.client.disconnect()
            mqtt_client.client.loop_stop()
        logger.info("Service stopped.")

def run_service():
    """Run the service until SIGINT or SIGTERM."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    task = loop.create_task(main_loop())
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)
    try:
        loop.run_until_complete(task)
    except asyncio.CancelledError:
        pass
    finally:
        loop.close()
        logger.info("Exiting")

if __name__ == "__main__":
    run_service()
