# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Summarize elapsed simulation time from saved Assessment results."""
from vision_common import protocol


def _identity(result):
    binding = result["binding"]
    source = result["input"]
    return tuple(binding[name] for name in protocol.BINDING) + (
        result["producer"]["epoch"],
        source["epoch"],
        source["modelProfile"],
        source["preprocessingProfile"],
    )


def diagnose(path):
    """Report the first largest recorded interval in one local Assessment stream.

    Read UTF-8 JSONL from a string or path-like path. One-based positions
    count null records. Without intervals, return no_intervals and two None
    values. Raise protocol.Invalid for corruption and propagate I/O errors.
    """
    identity = None
    count = 0
    maximum = None
    position = None

    with open(path, "rb") as recording:
        for line in iter(lambda: recording.readline(protocol.MAX_RESULT + 2), b""):
            if line.endswith(b"\r\n"):
                payload = line[:-2]
            elif line.endswith(b"\n"):
                payload = line[:-1]
            else:
                payload = line

            try:
                protocol.require(len(payload) <= protocol.MAX_RESULT, "MESSAGE_LIMIT")
                if not payload.strip(b" \t\r"):
                    continue
                protocol.require(
                    not payload.startswith(b"\xef\xbb\xbf") and b"\x00" not in payload,
                    "ENCODING_INVALID",
                )
                # The bytes parser also accepts UTF-16 and UTF-32. Check UTF-8 first.
                payload.decode("utf-8")
                result = protocol.assessment(protocol.loads(payload))
                current_identity = _identity(result)
                if identity is None:
                    identity = current_identity
                protocol.require(current_identity == identity, "IDENTITY_CHANGED")
            except (ValueError, OverflowError):
                raise protocol.Invalid(f"INVALID_RECORD {count + 1}") from None

            count += 1
            delta = result["deltaSimulationNs"]
            if delta is not None and (maximum is None or delta > maximum):
                maximum = delta
                position = count

    return {
        "status": "no_intervals" if maximum is None else "ok",
        "max_delta_ns": maximum,
        "position": position,
    }
