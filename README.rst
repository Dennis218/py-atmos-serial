py-atmos-serial
===============

Async Python library for a **passive RS485 listen** on an ATMOS boiler bus.
It is the push-side data layer for the Home Assistant integration in
``ha-atmos``. The gateway library ``py-atmos-wg1000`` remains the pull side.

**PyPI name:** ``py-atmos-serial``. Import as ``import pyatmos_serial``.

**Status:** the frame codec is implemented and backed by a captured fixture, so
``CODEC_IMPLEMENTED`` is ``True``. ``decode_frames`` now parses the controller's
info push and returns raw register observations. The library is still
listen-only; it never transmits.

What works today
----------------

* ``SerialSettings`` checks the port name and baud rate. The bus runs at
  **57600 8E1**; ``SerialSettings`` still defaults to 8N1, so set the parity
  explicitly for this bus.
* ``SerialPortSource`` opens a serial port and reads it
  without blocking the event loop.
* ``decode_frames`` validates the frame markers, the CRC8 header, and the
  CRC16/XMODEM payload, reassembles an info block that spans several frames,
  and emits one ``BusFrame`` per known caption line.
* ``AtmosSerialFeed`` publishes a ``RegisterUpdate`` when a register's raw word
  changes, and keeps the listen loop alive otherwise.

What this library does not do
-----------------------------

It keeps values **raw**: ``register_id`` is the controller's caption id and
``value`` is an ``int`` (numeric lines in tenths of the unit, on/off lines as
the text-reference word ``2007``/``2008``). The map from a caption id to a human
name, unit, and scale lives in the Home Assistant integration, not here.

It does not transmit on the bus, and it does not yet decode the binary
circuit-table block (the comfort/setback setpoints the WG1000 search frame
carries). The caption ids were observed on an AC16D (``PRG 2.00`` and
``2.06.01``); treat model-specific ids as provisional until cross-checked.

Development
-----------

Python 3.13. Version comes from git tags (``hatch-vcs``), with fallback
``0.0.0`` until the first tag.

.. code-block:: bash

   uv sync --group dev --group test
   uv run --group dev --group test poe validate
