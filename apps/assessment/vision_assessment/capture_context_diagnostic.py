# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Classify the cause reported in one saved Assessment result."""

from vision_common import protocol


def diagnose(payload: bytes) -> bool:
    """Validate one saved Assessment JSON document and report missing context.

    The caller supplies raw bytes. Return True only when Assessment reports
    UNAVAILABLE with reason CONTEXT_UNAVAILABLE. Raise protocol.Invalid for
    rejected input, with no record-position prefix.
    """
    try:
        result = protocol.assessment(protocol.loads(payload, protocol.MAX_RESULT))
    except protocol.Invalid:
        raise
    except (ValueError, OverflowError) as error:
        raise protocol.Invalid("RECORD_NUMBER_INVALID") from error

    return result["state"] == "UNAVAILABLE" and result["reason"] == "CONTEXT_UNAVAILABLE"
