# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Classify the byte count of one saved Perception input tensor offline."""

_EXPECTED_BYTES = 1 * 3 * 512 * 1024 * 4


def classify_input_size(byte_count: int) -> str:
    """Return TOO_SMALL, EXACT_SIZE or TOO_LARGE for a headerless FP32 tensor.

    The caller supplies a byte count. Negative values and values whose type is
    other than the built-in int raise ValueError.
    """
    if type(byte_count) is not int or byte_count < 0:
        raise ValueError("byte_count must be a nonnegative built-in int")
    if byte_count < _EXPECTED_BYTES:
        return "TOO_SMALL"
    if byte_count == _EXPECTED_BYTES:
        return "EXACT_SIZE"
    return "TOO_LARGE"
