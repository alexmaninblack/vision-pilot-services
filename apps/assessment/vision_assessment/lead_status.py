# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline diagnostics for reported Assessment lead presence."""

from vision_common import protocol


def lead_status(message):
    """Validate an Assessment message and return its reported lead status.

    The protocol validator's exceptions propagate unchanged. The status
    describes reported lead presence only.
    """
    protocol.assessment(message)
    lead = message["lead"]
    if not lead["valid"]:
        return "UNAVAILABLE"
    if lead["present"]:
        return "LEAD_PRESENT"
    return "CLEAR_ROAD"
