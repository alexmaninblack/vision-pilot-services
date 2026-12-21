# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline camera timestamp diagnostics for saved Perception results."""

from vision_common.protocol import perception


def diagnose(value):
    """Return the original frame and largest absolute offsetNs for a decoded result.

    Validate the full result first and propagate validation errors. The first
    frame wins ties. Each answer is a fresh dictionary and the input is unchanged.
    """
    perception(value)
    first, second = value["frames"]
    first_offset = abs(first["sensorSimulationTimeNs"] - first["simulationTimeNs"])
    second_offset = abs(second["sensorSimulationTimeNs"] - second["simulationTimeNs"])
    if second_offset > first_offset:
        return {"frame": second["frame"], "offsetNs": second_offset}
    return {"frame": first["frame"], "offsetNs": first_offset}
