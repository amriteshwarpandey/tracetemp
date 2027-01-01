"""Move readings from MQTT into the same pipeline as HTTP: python -m app.mqtt_bridge

Devices publish to tracetemp/<serial>/readings. The payload is the signature, a dot, and the body.
"""

import logging

import paho.mqtt.client as mqtt

from app.config import settings
from app.core.errors import AppError
from app.core.logs import setup_logging
from app.ingestion import accept

log = logging.getLogger(__name__)
TOPIC = "tracetemp/+/readings"


def handle(topic: str, payload: bytes) -> bool:
    """True when the message is finished with, false when the broker should send it again."""
    parts = topic.split("/")
    signature, dot, body = payload.partition(b".")
    if len(parts) != 3 or not dot:
        log.warning("malformed message", extra={"topic": topic})
        return True
    try:
        accept(parts[1], body, signature.decode("ascii", "replace"))
    except AppError as exc:  # it will never become valid, so do not ask for it again
        log.warning("message refused", extra={"topic": topic, "reason": exc.message})
    except Exception:
        log.exception("message could not be queued", extra={"topic": topic})
        return False
    return True


def main() -> None:
    setup_logging(settings.log_level)
    # A fixed id and a persistent session: the broker keeps messages while the bridge restarts.
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id="tracetemp-bridge", clean_session=False, manual_ack=True
    )
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    if settings.mqtt_tls:
        client.tls_set()

    def on_connect(client, _userdata, _flags, reason, _properties):
        log.info("connected to the broker", extra={"reason": str(reason)})
        client.subscribe(TOPIC, qos=1)

    def on_message(client, _userdata, message):
        if handle(message.topic, message.payload):
            client.ack(message.mid, message.qos)

    client.on_connect, client.on_message = on_connect, on_message
    client.connect(settings.mqtt_host, settings.mqtt_port)
    client.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
