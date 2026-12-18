# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline Shadow Plan availability diagnostics for Assessment."""

from vision_common import protocol


def plan_status(message):
    """Report Shadow Plan availability after validating the complete Assessment."""
    assessment = protocol.assessment(message)
    return "PLAN_AVAILABLE" if assessment["plan"]["valid"] else "UNAVAILABLE"
