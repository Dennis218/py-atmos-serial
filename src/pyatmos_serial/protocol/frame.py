"""Frame boundary and register decode for the ATMOS ACD RS485 bus.

The controller (ACD/AC16D) pushes framed telemetry toward a WG1000 gateway.
This module parses that wire format, validates both checksums, and emits one
:class:`BusFrame` per known caption line it finds.

Wire format, reverse-engineered and validated against live traffic
(AC16D ``PRG 2.00`` and ``PRG 2.06.01``)::

    EE BB | (seq << 4) | typ | addr[0] addr[1] addr[2] | len-1 | CRC8 | payload | CRC16

* ``typ`` is the low nibble of byte 2, ``seq`` the high nibble.
* ``CRC8`` covers the five header bytes 2..6 (poly ``0x2F``, init ``0xFF``).
* ``CRC16`` is CRC-16/XMODEM over the payload only (poly ``0x1021``, init 0),
  big-endian.

Inside an info payload the controller lists captioned values. Each value is
addressed by a stable caption id, which this module uses as
:attr:`BusFrame.register_id`. The value is kept raw and unitless, per the
library contract: numeric lines are scaled to tenths (``72.8`` -> ``728``) so a
one-decimal reading fits an ``int``; on/off lines carry the controller's text
reference word (``2007`` off, ``2008`` on). The map from a caption id to a human
name, unit, and scale belongs to the Home Assistant integration, not here.

Scope: the caption ids below were observed on an AC16D (single pellet producer).
Treat them as "AC16x, PRG 2.0x" until cross-checked against another model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# A decoder with a captured fixture exists, so callers may trust decoded frames.
CODEC_IMPLEMENTED: bool = True

_SYNC = b"\xee\xbb"
_HEADER_LEN = 8  # EE BB, control, addr[3], len-1, CRC8
_CRC16_LEN = 2

# Controller text-reference words seen on on/off lines.
_TXT_OFF = 2007
_TXT_ON = 2008

# Numeric caption id -> index of the " / " separated field that holds the value.
# Most lines are a single field (index 0); setpoint lines carry the current
# reading first and the target second, so those take field 1.
_NUMERIC_CAPTIONS: dict[int, int] = {
    1014: 0,  # outside temperature
    1016: 0,  # flue gas temperature
    1035: 0,  # buffer bottom
    1041: 0,  # solar return
    1042: 0,  # solar tank
    1043: 0,  # solar collector
    1052: 0,  # buffer top
    1080: 0,  # domestic hot water tank
    1087: 0,  # flow, circuit 1
    1091: 0,  # boiler water
    1092: 0,  # boiler water return
    1183: 1,  # outside temperature, averaged
    1270: 0,  # burner operating hours
    1283: 1,  # room setpoint, circuit 1
    1313: 0,  # mixer, circuit 1
    1321: 1,  # flow setpoint, circuit 1
}
# On/off caption ids. The value is the raw text-reference word.
_ONOFF_CAPTIONS: frozenset[int] = frozenset({1205, 1260, 1266, 1297, 1346})

_NUMBER = re.compile(r"-?\d+(?:,\d+)?")


@dataclass(frozen=True)
class BusFrame:
    """One decoded register observation.

    Attributes:
        register_id: The controller's caption id for the line.
        value: The raw word. Numeric lines are tenths of the unit; on/off lines
            are the text-reference word (:data:`2007` off, :data:`2008` on).
    """

    register_id: int
    value: int


def _crc8(header: bytes) -> int:
    """Return the CRC8 of the five header bytes (poly ``0x2F``, init ``0xFF``)."""
    crc = 0xFF
    for byte in header:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x2F) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def _crc16(payload: bytes) -> int:
    """Return the CRC-16/XMODEM of the payload (poly ``0x1021``, init 0)."""
    crc = 0
    for byte in payload:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _number(text: str, field: int) -> float | None:
    """Return the first number in the ``field``-th ``/`` part, or ``None``.

    Args:
        text: Decoded line text, e.g. ``"38,9 `C / 39,4 `C"``.
        field: Which ``/`` separated part to read the number from.
    """
    parts = text.split(" / ")
    if field >= len(parts):
        return None
    match = _NUMBER.search(parts[field])
    return float(match.group().replace(",", ".")) if match else None


def _records(payload: bytes) -> list[BusFrame]:
    """Extract known caption lines from one info payload.

    Unknown captions and non-info payloads yield nothing.

    Args:
        payload: The payload of a single validated frame.
    """
    out: list[BusFrame] = []
    i = 0
    limit = len(payload) - 11
    while i < limit:
        typ, group = payload[i], payload[i + 2]
        if typ > 3 or group >= 0x40:
            i += 1
            continue
        text_a = payload[i + 3] | payload[i + 4] << 8
        caption = payload[i + 7] | payload[i + 8] << 8
        size = payload[i + 9] + 1
        if i + 10 + size > len(payload):
            break
        value = payload[i + 10 : i + 10 + size]
        body = value[:-1]
        is_ref = len(body) == 3 and body[0] == 0xFF
        is_text = all(0x20 <= c < 0x7F for c in body)
        in_range = (0x300 < text_a < 0x900 or text_a == 1614) and 0x300 < caption < 0x900
        if not (1 < size < 40 and value[-1] == 0 and in_range and (is_text or is_ref)):
            i += 1
            continue
        frame = _decode_line(caption, body, is_ref)
        if frame is not None:
            out.append(frame)
        i += 10 + size
    return out


def _decode_line(caption: int, body: bytes, is_ref: bool) -> BusFrame | None:
    """Turn one captioned line into a :class:`BusFrame`, or drop it.

    Args:
        caption: The line's caption id.
        body: The line text without its trailing NUL.
        is_ref: Whether the line is a text reference (an on/off word).
    """
    if is_ref:
        if caption not in _ONOFF_CAPTIONS:
            return None
        return BusFrame(register_id=caption, value=body[1] | body[2] << 8)
    field = _NUMERIC_CAPTIONS.get(caption)
    if field is None:
        return None
    number = _number(body.decode("ascii", "ignore"), field)
    if number is None:
        return None
    return BusFrame(register_id=caption, value=round(number * 10))


def decode_frames(buffer: bytes) -> tuple[tuple[BusFrame, ...], bytes]:
    """Split ``buffer`` into register observations and the unconsumed tail.

    The controller fragments one logical info block across several transport
    frames, and a captioned line may straddle a frame boundary. So the payloads
    of all valid frames in ``buffer`` are concatenated before the lines are
    scanned, and the last valid frame is handed back in the tail. On the next
    call it is prepended to the new bytes, so a line split across reads still
    decodes. That frame's earlier lines are observed twice; the feed coalesces
    repeats by register id, so no duplicate update reaches a subscriber.

    Bytes before the first frame marker, and a frame that fails either checksum,
    are discarded.

    Args:
        buffer: Bytes read from the bus since the previous call.

    Returns:
        The observations found, newest last, and the unconsumed tail.
    """
    if not buffer:
        return (), b""
    data = bytearray(buffer)
    payloads: list[bytes] = []
    last_frame = b""
    tail = b""
    while True:
        start = data.find(_SYNC)
        if start < 0:
            # Keep a trailing 0xEE: it may be the first byte of a split marker.
            tail = b"\xee" if data[-1:] == b"\xee" else b""
            break
        if start:
            del data[:start]
        if len(data) < _HEADER_LEN:
            tail = bytes(data)
            break
        end = _HEADER_LEN + (data[6] + 1) + _CRC16_LEN
        if len(data) < end:
            tail = bytes(data)
            break
        if _frame_is_valid(data, end):
            last_frame = bytes(data[:end])
            payloads.append(bytes(data[8 : end - _CRC16_LEN]))
        else:
            end = 2  # bad checksum: resync past this marker
        del data[:end]
    frames = tuple(_records(b"".join(payloads)))
    return frames, last_frame + tail


def _frame_is_valid(data: bytearray, end: int) -> bool:
    """Return whether the frame at offset 0 passes both checksums.

    Args:
        data: Buffer whose first byte is the frame marker.
        end: Offset one past the frame's trailing CRC16.
    """
    payload = bytes(data[8 : end - _CRC16_LEN])
    header_ok = _crc8(bytes(data[2:7])) == data[7]
    crc16 = data[end - 2] << 8 | data[end - 1]
    return header_ok and _crc16(payload) == crc16
