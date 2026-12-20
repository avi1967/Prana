"""Bidirectional MQTT bridge between FastAPI backend and ESP32/Wokwi signal nodes.

NOTE: The default HiveMQ public broker (broker.hivemq.com:1883) is strictly for
non-sensitive hackathon demonstration data. Never transmit personal data or
credentials over a public MQTT broker.
"""
import asyncio
import json
import logging
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, List, Optional

from pydantic import ValidationError

from console_monitor import CYAN, MAGENTA, RED, YELLOW, log_event
from models import AcousticTriggerPayload, Junction

try:
    import paho.mqtt.client as mqtt

    PAHO_AVAILABLE = True
except ImportError:  # pragma: no cover - fallback when paho-mqtt is not installed
    mqtt = None
    PAHO_AVAILABLE = False

logger = logging.getLogger("MQTTBridge")
TOPIC_PREFIX = "greenwave/navimumbai/v1"

AcousticHandler = Callable[[AcousticTriggerPayload], Awaitable[Dict[str, Any]]]
HardwareStatusHandler = Callable[[str, Dict[str, Any]], Awaitable[None]]
StatusChangeHandler = Callable[[Dict[str, Any]], Awaitable[None]]


def build_command_payload(junction: Junction, is_simulation: bool = True) -> Dict[str, Any]:
    """Build MQTT command payload compatible with ESP32 Wokwi firmware."""
    return {
        "junction_id": junction.id,
        "mode": junction.state.value,
        "green_vector": junction.active_green_vector.value
        if junction.active_green_vector
        else "AUTO_CYCLE",
        "flush_duration_sec": junction.flush_duration_sec,
        "perpendicular_bonus_sec": junction.perpendicular_bonus_sec,
        "event_id": junction.last_event_id or f"CMD-{uuid.uuid4().hex[:6].upper()}",
        "version": junction.command_version,
        "timestamp": round(time.time(), 2),
        "is_simulation": is_simulation,
    }


class SignalMQTTBridge:
    def __init__(
        self,
        broker: str = "broker.hivemq.com",
        port: int = 1883,
        topic_prefix: str = TOPIC_PREFIX,
        enabled: bool = True,
        keepalive_sec: int = 60,
        is_simulation: bool = True,
    ):
        self.broker = broker
        self.port = port
        self.topic_prefix = topic_prefix.rstrip("/")
        self.enabled = enabled
        self.keepalive_sec = keepalive_sec
        self.is_simulation = is_simulation

        self.connected = False
        self.client: Optional[Any] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.on_acoustic_event: Optional[AcousticHandler] = None
        self.on_hardware_status: Optional[HardwareStatusHandler] = None
        self.on_status_change: Optional[StatusChangeHandler] = None

        self.tx_count = 0
        self.rx_count = 0
        self.rx_errors = 0
        self.last_error: Optional[str] = None
        self.last_message_at: Optional[float] = None
        self.last_tx_payload: Optional[Dict[str, Any]] = None
        self.last_rx_payload: Optional[Dict[str, Any]] = None
        self._started = False

    @property
    def acoustic_sub_topic(self) -> str:
        return f"{self.topic_prefix}/junction/+/acoustic_event"

    @property
    def status_sub_topic(self) -> str:
        return f"{self.topic_prefix}/junction/+/status"

    @property
    def subscribed_topics(self) -> List[str]:
        return [self.acoustic_sub_topic, self.status_sub_topic]

    def command_topic_for(self, junction_id: str) -> str:
        return f"{self.topic_prefix}/junction/{junction_id}/command"

    def _schedule_coro(self, coro: Awaitable[Any]):
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self.loop)

    def _notify_status_change(self):
        if self.on_status_change:
            self._schedule_coro(self.on_status_change(self.get_status()))

    def start(
        self,
        loop: Optional[asyncio.AbstractEventLoop] = None,
        on_acoustic_event: Optional[AcousticHandler] = None,
        on_hardware_status: Optional[HardwareStatusHandler] = None,
        on_status_change: Optional[StatusChangeHandler] = None,
    ):
        self.loop = loop
        self.on_acoustic_event = on_acoustic_event
        self.on_hardware_status = on_hardware_status
        self.on_status_change = on_status_change

        if not self.enabled:
            self.last_error = "MQTT disabled by configuration (SIMULATED mode)"
            log_event(
                "MQTT BRIDGE",
                "Disabled by Config (Simulated Mode)",
                {"Namespace": self.topic_prefix},
                YELLOW,
            )
            return

        if not PAHO_AVAILABLE:
            self.last_error = "paho-mqtt package not installed (install requirements.txt)"
            logger.warning(self.last_error)
            log_event(
                "MQTT BRIDGE",
                "paho-mqtt Missing (Simulated Mode)",
                {"Action": "pip install paho-mqtt==2.1.0"},
                YELLOW,
            )
            return

        if self._started and self.client is not None:
            return

        client_id = f"greenwave-backend-{uuid.uuid4().hex[:8]}"
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
        self.client.on_connect = self._handle_connect
        self.client.on_disconnect = self._handle_disconnect
        self.client.on_message = self._handle_message
        self.client.reconnect_delay_set(min_delay=2, max_delay=30)

        try:
            self.client.connect_async(self.broker, self.port, keepalive=self.keepalive_sec)
            self.client.loop_start()
            self._started = True
            self.last_error = None
            log_event(
                "MQTT BRIDGE",
                "Async Connection Initiated",
                {
                    "Broker": f"{self.broker}:{self.port}",
                    "Namespace": self.topic_prefix,
                    "SubTopic": self.acoustic_sub_topic,
                },
                MAGENTA,
            )
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            logger.warning(f"MQTT broker offline ({exc}). Running in simulated hardware mode.")
            log_event(
                "MQTT BRIDGE",
                "Offline - Simulated Hardware Mode",
                {"Broker": f"{self.broker}:{self.port}", "Error": str(exc)},
                YELLOW,
            )

    def reconnect(self) -> Dict[str, Any]:
        if not self.enabled or not PAHO_AVAILABLE:
            return self.get_status()
        if not self._started or self.client is None:
            self.start(
                loop=self.loop,
                on_acoustic_event=self.on_acoustic_event,
                on_hardware_status=self.on_hardware_status,
                on_status_change=self.on_status_change,
            )
            return self.get_status()
        try:
            self.client.reconnect()
            self.last_error = None
        except Exception as exc:
            self.last_error = str(exc)
        return self.get_status()

    def stop(self):
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
        self.connected = False
        self._started = False

    def _handle_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            self.connected = True
            self.last_error = None
            for topic in self.subscribed_topics:
                client.subscribe(topic, qos=1)
            log_event(
                "MQTT BRIDGE",
                "Connected & Subscribed",
                {
                    "Broker": f"{self.broker}:{self.port}",
                    "AcousticSub": self.acoustic_sub_topic,
                    "StatusSub": self.status_sub_topic,
                },
                MAGENTA,
            )
        else:
            self.connected = False
            self.last_error = f"Broker rejected connection (rc={reason_code})"
            log_event(
                "MQTT BRIDGE",
                "Connection Rejected",
                {"ReasonCode": str(reason_code)},
                RED,
            )
        self._notify_status_change()

    def _handle_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected = False
        if reason_code != 0:
            self.last_error = f"Unexpected disconnect (rc={reason_code})"
        log_event(
            "MQTT BRIDGE",
            "Disconnected (Auto-Reconnect Active)",
            {"ReasonCode": str(reason_code)},
            YELLOW,
        )
        self._notify_status_change()

    def _handle_message(self, client, userdata, msg):
        self.last_message_at = time.time()
        topic = msg.topic
        raw_text = ""
        try:
            raw_text = msg.payload.decode("utf-8")
            data = json.loads(raw_text)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.rx_errors += 1
            self.last_error = f"Invalid JSON on {topic}: {exc}"
            logger.warning(self.last_error)
            return

        # Parse junction_id from topic: <prefix>/junction/<id>/<leaf>
        parts = topic.split("/")
        topic_junction_id = parts[-2] if len(parts) >= 2 else None
        leaf = parts[-1] if parts else ""

        if leaf == "acoustic_event":
            if "junction_id" not in data and topic_junction_id:
                data["junction_id"] = topic_junction_id
            data.setdefault("source", "EDGE_ACOUSTIC_MQTT")
            try:
                payload = AcousticTriggerPayload.model_validate(data)
            except ValidationError as exc:
                self.rx_errors += 1
                self.last_error = f"Invalid acoustic payload on {topic}: {exc.errors()[0]['msg']}"
                log_event(
                    "MQTT RX ERROR",
                    "Rejected Malformed Acoustic Event",
                    {"Topic": topic, "Error": self.last_error},
                    RED,
                )
                return

            self.rx_count += 1
            self.last_rx_payload = payload.model_dump()
            log_event(
                "MQTT RX <- ESP32",
                f"Acoustic Trigger ({payload.junction_id})",
                {
                    "Node": payload.node_id,
                    "Vector": payload.approach_vector.value,
                    "Confidence": f"{payload.confidence:.2f}",
                    "Approaching": payload.doppler_approaching,
                    "QueueEst": payload.queue_density_vehicles,
                },
                CYAN,
            )
            if self.on_acoustic_event:
                self._schedule_coro(self.on_acoustic_event(payload))

        elif leaf == "status" and topic_junction_id:
            self.rx_count += 1
            self.last_rx_payload = data
            if self.on_hardware_status:
                self._schedule_coro(self.on_hardware_status(topic_junction_id, data))

    def publish_signal_command(self, junction: Junction) -> Dict[str, Any]:
        topic = self.command_topic_for(junction.id)
        payload = build_command_payload(junction, is_simulation=self.is_simulation)
        serialized = json.dumps(payload)
        self.tx_count += 1
        self.last_tx_payload = payload

        published = False
        if self.connected and self.client is not None:
            try:
                info = self.client.publish(topic, serialized, qos=1)
                published = info.rc == mqtt.MQTT_ERR_SUCCESS
            except Exception as exc:
                self.last_error = f"Publish error: {exc}"
                logger.warning(self.last_error)

        status_label = "MQTT TX -> ESP32" if published else "MQTT SIMULATED TX"
        log_event(
            status_label,
            f"Command Dispatched to {junction.id}",
            {
                "Topic": topic,
                "Mode": payload["mode"],
                "GreenVector": payload["green_vector"],
                "FlushSec": payload["flush_duration_sec"],
                "BonusSec": payload["perpendicular_bonus_sec"],
                "LiveSent": published,
            },
            MAGENTA,
        )
        return {"topic": topic, "payload": payload, "published_live": published}

    def get_status(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "paho_available": PAHO_AVAILABLE,
            "connected": self.connected,
            "broker": self.broker,
            "port": self.port,
            "topic_prefix": self.topic_prefix,
            "subscribed_topics": self.subscribed_topics,
            "tx_count": self.tx_count,
            "rx_count": self.rx_count,
            "rx_errors": self.rx_errors,
            "last_error": self.last_error,
            "last_message_at": self.last_message_at,
            "last_tx_payload": self.last_tx_payload,
            "last_rx_payload": self.last_rx_payload,
            "public_demo_broker_warning": (
                "Public HiveMQ broker used for non-sensitive hackathon demo payloads only."
            ),
        }
