"""MQTT panel packets. The existing MQTT action protocol is unchanged."""
import json
from enum import Enum


def _default(value):
    if isinstance(value, Enum):
        return value.value
    raise TypeError("Unsupported value")


def pack(payload):
    raw = json.dumps(payload, default=_default, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > 512000:
        raise ValueError("Panel message exceeds 500 KiB")
    return raw.decode()


def unpack(packet):
    packet = packet.encode() if isinstance(packet, str) else packet
    if len(packet) > 512000:
        raise ValueError("Panel message exceeds 500 KiB")
    return json.loads(packet)
