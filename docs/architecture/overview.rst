Architecture
============

The library is the push side of the ATMOS data layer. ``py-atmos-wg1000``
remains the pull side. Home Assistant prefers a decoded serial sample and
falls back to the gateway.

Listen path
-----------

:class:`pyatmos_serial.port.SerialPortSource` opens a serial adapter and
reads it with ``asyncio.to_thread``. :class:`pyatmos_serial.feed.AtmosSerialFeed`
counts those bytes and calls :func:`pyatmos_serial.protocol.decode_frames`.

:func:`pyatmos_serial.protocol.decode_frames` validates the frame markers, the
CRC8 header, and the CRC16/XMODEM payload. The controller fragments one logical
info block across several frames, so the payloads are concatenated before the
captioned lines are scanned, and the last frame is carried in the returned tail
for the next call. :data:`pyatmos_serial.protocol.frame.CODEC_IMPLEMENTED` is
``True``.

What the decoder publishes
--------------------------

:class:`pyatmos_serial.feed.RegisterUpdate` is one raw register word: the
caption id and its raw value (numeric lines in tenths, on/off lines as the
text-reference word). :class:`pyatmos_serial.feed.ValueStore` keeps the last
word, and :class:`pyatmos_serial.feed.EventBus` yields the update to
subscribers only when the word changes.

The bus runs at 57600 8E1. ``SerialSettings`` still defaults to 8N1, so the
parity is set explicitly for this bus, and the baud rate stays a required
setting.
