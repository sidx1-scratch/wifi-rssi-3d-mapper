"""Versioned UDP protocol shared by the desktop mapper and Android companion."""

import json
import time
import uuid

PROTOCOL_VERSION = 1
MAX_PACKET_BYTES = 8192


def make_packet(message_type, device_id, sequence, **payload):
    packet = {
        "v": PROTOCOL_VERSION,
        "type": message_type,
        "device_id": device_id,
        "seq": int(sequence),
        "ts_ms": int(time.time() * 1000),
    }
    packet.update(payload)
    return packet


def encode_packet(packet):
    return json.dumps(packet, separators=(",", ":")).encode("utf-8")


def decode_packet(raw):
    if len(raw) > MAX_PACKET_BYTES:
        raise ValueError("packet too large")
    packet = json.loads(raw.decode("utf-8"))
    if not isinstance(packet, dict) or packet.get("v") != PROTOCOL_VERSION:
        raise ValueError("unsupported protocol version")
    required = ("type", "device_id", "seq", "ts_ms")
    if any(key not in packet for key in required):
        raise ValueError("missing packet field")
    if not isinstance(packet["type"], str) or not isinstance(packet["device_id"], str):
        raise ValueError("invalid packet identity")
    if not isinstance(packet["seq"], int) or not isinstance(packet["ts_ms"], int):
        raise ValueError("invalid packet counters")
    return packet


def event_id():
    return uuid.uuid4().hex
