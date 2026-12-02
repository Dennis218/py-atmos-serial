"""The ACD info codec: framing, checksums, and raw register observations."""

from __future__ import annotations

import pathlib

from pyatmos_serial.protocol.frame import (
    CODEC_IMPLEMENTED,
    BusFrame,
    _crc8,
    _crc16,
    decode_frames,
)

_FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "acd16d_prg206_info.hex"


def _frame(payload: bytes, *, addr: int = 0x000010, typ: int = 1, seq: int = 0) -> bytes:
    """Build a byte-accurate ACD frame with correct checksums, for tests.

    Args:
        payload: The frame payload.
        addr: Three-byte source address.
        typ: Type nibble.
        seq: Sequence nibble.
    """
    header = bytes([(seq << 4) | typ, addr >> 16 & 0xFF, addr >> 8 & 0xFF, addr & 0xFF, len(payload) - 1])
    return b"\xee\xbb" + header + bytes([_crc8(header)]) + payload + bytes([_crc16(payload) >> 8, _crc16(payload) & 0xFF])


def _line(caption: int, body: bytes, *, text_a: int = 1576, typ: int = 1, group: int = 1) -> bytes:
    """Build one captioned info line as it sits inside a payload.

    Args:
        caption: Caption id.
        body: Line text or text reference, without the trailing NUL.
        text_a: The line's text-A id.
        typ: Record type byte.
        group: Record group byte.
    """
    value = body + b"\x00"
    return bytes([typ, 0, group, text_a & 0xFF, text_a >> 8, 0, 0, caption & 0xFF, caption >> 8, len(value) - 1]) + value


def _read_fixture() -> bytes:
    """Return the fixture frames as one byte stream."""
    out = b""
    for raw in _FIXTURE.read_text().splitlines():
        raw = raw.strip()
        if raw and not raw.startswith("#"):
            out += bytes.fromhex(raw)
    return out


def test_codec_flag_is_on() -> None:
    """A captured fixture backs the decoder, so callers may trust it."""
    assert CODEC_IMPLEMENTED is True


def test_empty_buffer_decodes_to_nothing() -> None:
    """An idle read is not a protocol event."""
    assert decode_frames(b"") == ((), b"")


def test_fixture_decodes_to_expected_registers() -> None:
    """A captured AC16D 2.06 push cycle yields the known caption values."""
    frames, _tail = decode_frames(_read_fixture())
    values = {frame.register_id: frame.value for frame in frames}
    assert values == {
        1014: 36,  # outside 3.6 C
        1016: 635,  # flue 63.5 C
        1035: 355,  # buffer bottom 35.5 C
        1041: 222,  # solar return 22.2 C
        1042: 748,  # solar tank 74.8 C
        1043: 320,  # solar collector 32.0 C
        1052: 748,  # buffer top 74.8 C
        1080: 739,  # DHW 73.9 C
        1087: 380,  # flow 38.0 C
        1091: 746,  # boiler water 74.6 C
        1092: 458,  # boiler return 45.8 C
        1183: 32,  # outside average 3.2 C (second field)
        1205: 2007,  # boiler pump off
        1260: 2007,  # burner off
        1266: 2007,  # flue fan off
        1270: 1090,  # burner hours 109.0 h
        1283: 190,  # room setpoint 19.0 C (second field)
        1297: 2008,  # circuit-1 pump on
        1313: 500,  # mixer 50.0 %
        1321: 393,  # flow setpoint 39.3 C (second field)
        1346: 2007,  # solar pump off
    }


def test_logical_block_spans_several_frames() -> None:
    """Most captions decode only when consecutive frames are read together."""
    stream = _read_fixture()
    lines = [raw.strip() for raw in _FIXTURE.read_text().splitlines() if raw.strip() and not raw.startswith("#")]
    per_frame: set[int] = set()
    for line in lines:
        got, _ = decode_frames(bytes.fromhex(line))
        per_frame |= {frame.register_id for frame in got}
    together = {frame.register_id for frame in decode_frames(stream)[0]}
    assert together - per_frame  # the extra caption ids only the joined scan finds


def test_numeric_and_onoff_values_are_raw() -> None:
    """Numeric lines come out in tenths; on/off lines carry the text word."""
    payload = b"\x08\x05\x06" + _line(1091, b"74,6 \x60C") + _line(1260, b"\xff\xd8\x07")
    frames, _ = decode_frames(_frame(payload))
    assert set(frames) == {BusFrame(register_id=1091, value=746), BusFrame(register_id=1260, value=2008)}


def test_second_field_is_read_for_setpoints() -> None:
    """A '<current> / <target>' line reports the target for setpoint captions."""
    payload = b"\x08\x05\x06" + _line(1321, b"38,9 \x60C / 39,4 \x60C")
    frames, _ = decode_frames(_frame(payload))
    assert frames == (BusFrame(register_id=1321, value=394),)


def test_unknown_caption_and_valueless_line_are_skipped() -> None:
    """Captions with no map entry, and lines with no number, produce nothing."""
    payload = (
        b"\x08\x05\x06"
        + _line(1500, b"12,3 \x60C")  # in range, but not a known caption
        + _line(1500, b"\xff\xd8\x07")  # reference for an unknown caption
        + _line(1313, b"STOP")  # known numeric caption, but no number
        + _line(1283, b"---")  # known caption, requested second field missing
    )
    frames, _ = decode_frames(_frame(payload))
    assert frames == ()


def test_non_frame_bytes_yield_nothing() -> None:
    """No start marker means no observation, and no tail to keep."""
    assert decode_frames(b"\x00\x01\x02") == ((), b"")


def test_trailing_sync_half_is_kept() -> None:
    """A lone trailing 0xEE may begin a split marker, so it is held back."""
    assert decode_frames(b"\x01\xee") == ((), b"\xee")


def test_incomplete_frame_is_returned_as_tail() -> None:
    """A frame cut short by the read boundary waits for the next chunk."""
    whole = _frame(b"\x08\x05\x06" + _line(1091, b"70,0 \x60C"))
    frames, tail = decode_frames(whole[:-3])
    assert frames == ()
    assert tail == whole[:-3]


def test_short_header_is_returned_as_tail() -> None:
    """A marker with too few header bytes is also held back."""
    assert decode_frames(b"\xee\xbb\x10\x00") == ((), b"\xee\xbb\x10\x00")


def test_bad_checksum_frame_is_dropped_and_scan_resyncs() -> None:
    """A corrupt frame is skipped; a good frame after it still decodes."""
    good = _frame(b"\x08\x05\x06" + _line(1091, b"70,0 \x60C"))
    bad = bytearray(_frame(b"\x08\x05\x06" + _line(1016, b"60,0 \x60C")))
    bad[-1] ^= 0xFF  # break the CRC16
    frames, _ = decode_frames(bytes(bad) + good)
    assert frames == (BusFrame(register_id=1091, value=700),)


def test_header_checksum_is_checked() -> None:
    """A frame whose header CRC is wrong is rejected before its payload."""
    frame = bytearray(_frame(b"\x08\x05\x06" + _line(1091, b"70,0 \x60C")))
    frame[7] ^= 0xFF  # break the CRC8
    frames, _ = decode_frames(bytes(frame))
    assert frames == ()


def test_record_running_past_the_payload_end_stops_the_scan() -> None:
    """A length that overruns the payload ends the scan without raising."""
    truncated = _line(1091, b"70,0 \x60C")[:-2]  # drop the value's tail
    frames, _ = decode_frames(_frame(b"\x08\x05\x06" + truncated))
    assert frames == ()
