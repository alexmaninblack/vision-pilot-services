# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Standalone Assessment path availability diagnostic."""

from vision_common import protocol


def path_status(message):
    """Report whether a validated Assessment message has a path estimate.

    Validate the whole message and propagate any protocol.Invalid unchanged.
    Return PATH_AVAILABLE for a true path.valid flag and UNAVAILABLE for a
    false flag. The result describes estimate availability only.
    """
    protocol.assessment(message)
    return "PATH_AVAILABLE" if message["path"]["valid"] else "UNAVAILABLE"
