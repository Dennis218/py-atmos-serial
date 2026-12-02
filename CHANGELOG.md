# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow CalVer from git tags. This file starts at the sketch.

## [Unreleased]

### Added

- Implemented the frame codec: `decode_frames` validates the `EE BB` markers,
  the CRC8 header (poly `0x2F`, init `0xFF`), and the CRC16/XMODEM payload,
  reassembles an info block that spans several transport frames, and emits one
  `BusFrame` per known caption line. `CODEC_IMPLEMENTED` is now `True`.
- Raw register encoding: `register_id` is the controller's caption id, `value`
  is the numeric reading in tenths or the on/off text-reference word
  (`2007`/`2008`). Names, units, and scale remain the integration's concern.
- Captured AC16D `PRG 2.06.01` info frames as a decode fixture, with tests for
  the checksums, resync, cross-frame reassembly, and value encoding.

### Changed

- Decoding the bus no longer raises `ProtocolUnknownError`; unrecognised or
  corrupt bytes are skipped and the clean frames still decode.

## [2026.9.0a1] - 2026-09-25

### Added

- Passive RS485 listen sketch: port, byte buffer, and `RegisterUpdate` bus.
- Unimplemented codec (`ProtocolUnknownError`, `CODEC_IMPLEMENTED = False`).
- CI, docs, issue templates, and repository hardening script.

This pre-release reserves the PyPI name. It does not decode the bus.
