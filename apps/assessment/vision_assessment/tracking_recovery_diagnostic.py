# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline recovery counting over saved Assessment messages."""

from vision_common import protocol as p


def _assessment(payload):
    if payload.startswith(b"\xef\xbb\xbf") or b"\x00" in payload:
        raise p.Invalid("RECORD_ENCODING_INVALID")
    try:
        # Check UTF-8 before JSON encoding autodetection.
        payload.decode("utf-8")
    except UnicodeDecodeError as error:
        raise p.Invalid("RECORD_ENCODING_INVALID") from error

    try:
        return p.assessment(p.loads(payload))
    except p.Invalid:
        raise
    except (ValueError, OverflowError) as error:
        raise p.Invalid("RECORD_NUMBER_INVALID") from error


def diagnose(path):
    """Report the first post-gap AVAILABLE position in one local JSONL session.

    Return status and recovery_position at EOF, counting the gap at 1.
    Raise protocol.Invalid for invalid input and propagate I/O errors.
    """
    session = None
    position = 0
    recovery_position = None

    with open(path, "rb") as recording:
        while line := recording.readline(p.MAX_RESULT + 2):
            if line.endswith(b"\r\n"):
                payload = line[:-2]
            elif line.endswith(b"\n"):
                payload = line[:-1]
            else:
                payload = line

            if len(payload) > p.MAX_RESULT:
                raise p.Invalid("MESSAGE_LIMIT")
            if not payload.strip(b" \t\r\n"):
                continue

            record = _assessment(payload)
            identity = (
                record["producer"]["epoch"],
                tuple(record["binding"][name] for name in p.BINDING),
            )
            if session is None:
                session = identity
            elif identity != session:
                raise p.Invalid("SESSION_IDENTITY_CHANGED")

            if recovery_position is not None:
                continue
            if position:
                position += 1
                if record["state"] == "AVAILABLE":
                    recovery_position = position
            elif record["reason"] == "CAPTURE_GAP":
                position = 1

    if recovery_position is not None:
        status = "recovered"
    elif position:
        status = "recovery_unconfirmed"
    else:
        status = "no_gap"
    return {"status": status, "recovery_position": recovery_position}
