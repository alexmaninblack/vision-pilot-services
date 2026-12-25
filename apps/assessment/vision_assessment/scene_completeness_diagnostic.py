# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline classification of one saved Assessment."""

from vision_common import protocol


def classify_scene_completeness(message: dict) -> str:
    """Validate a decoded Assessment and return its path/lead completeness token.

    Validation errors propagate unchanged before classification.
    """
    protocol.assessment(message)
    path_valid = message["path"]["valid"]
    lead_valid = message["lead"]["valid"]
    if path_valid:
        return "BOTH" if lead_valid else "PATH_ONLY"
    return "LEAD_ONLY" if lead_valid else "NEITHER"
