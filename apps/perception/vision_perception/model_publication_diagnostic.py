# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Summarize AutoSpeed class counts in one saved Perception result."""

from vision_common import protocol


def diagnose(value):
    """Validate a decoded Perception result and count AutoSpeed class IDs 0–3.

    Return None for a valid result with unavailable AutoSpeed. Let validation
    exceptions propagate unchanged.
    """
    protocol.perception(value)
    speed = value["models"]["autospeed"]
    if not speed["valid"]:
        return None

    counts = [0, 0, 0, 0]
    for detection in speed["detections"]:
        counts[detection["classId"]] += 1
    return counts
