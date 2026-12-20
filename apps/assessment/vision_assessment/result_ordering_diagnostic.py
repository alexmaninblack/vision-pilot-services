# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline ordering diagnostics for recorded Perception results."""

from vision_common import protocol as p
from vision_common.temporal import Temporal

_JSON_WHITESPACE = b" \t\r\n"
_FIELDS = ("producer.sequence", "frames[-1].frame", "frames[-1].simulationTimeNs")


def _records(stream):
    read_limit = p.MAX_RESULT + 2  # Room for a CRLF terminator.
    position = 0
    while raw := stream.readline(read_limit):
        if not raw.strip(_JSON_WHITESPACE):
            # A nonblank continuation makes the current line oversized.
            while len(raw) == read_limit and not raw.endswith(b"\n"):
                raw = stream.readline(read_limit)
                if raw.strip(_JSON_WHITESPACE):
                    raise p.Invalid(f"INVALID_RECORD {position + 1}")
            continue

        position += 1
        if raw.endswith(b"\r\n"):
            raw = raw[:-2]
        elif raw.endswith(b"\n"):
            raw = raw[:-1]
        if len(raw) > p.MAX_RESULT:
            raise p.Invalid(f"INVALID_RECORD {position}")
        yield position, raw


def _validate(raw, position):
    try:
        raw.decode("utf-8")
        p.require(b"\0" not in raw, "RAW_NUL")
        return p.perception(p.loads(raw, p.MAX_RESULT))
    except (ValueError, OverflowError) as error:
        raise p.Invalid(f"INVALID_RECORD {position}") from error


def diagnose(path):
    """Report the first ordering rejection at valid EOF of a Perception JSONL file.

    Raise protocol.Invalid for invalid input or a changed stream identity.
    """
    gate = Temporal()
    first_key = None
    previous = None
    finding = None

    with open(path, "rb") as stream:
        for position, raw in _records(stream):
            value = _validate(raw, position)
            producer = value["producer"]
            frame = value["frames"][-1]
            binding = tuple(value["binding"][name] for name in p.BINDING)
            key = (*binding, producer["epoch"], value["modelProfile"],
                   value["preprocessingProfile"])
            if first_key is None:
                first_key = key
            elif key != first_key:
                raise p.Invalid(f"SESSION_IDENTITY_CHANGED {position}")

            current = (producer["sequence"], frame["frame"], frame["simulationTimeNs"])
            try:
                gate.admit(value)
            except p.Invalid as error:
                if str(error) != "TEMPORAL_REGRESSION":
                    raise
                if finding is None:
                    fields = [
                        dict(field=name, kind="tie" if new == old else "decrease",
                             previous=old, current=new)
                        for name, old, new in zip(_FIELDS, previous, current)
                        if new <= old
                    ]
                    finding = dict(status="violation", position=position, fields=fields)
            else:
                previous = current

    if first_key is None:
        raise p.Invalid("EMPTY_RECORDING")
    if finding is not None:
        return finding
    return dict(status="no_violation", position=None, fields=[])
