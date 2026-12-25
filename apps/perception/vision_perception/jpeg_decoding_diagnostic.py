# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline check of saved Perception JPEG-decoding shapes."""

_EXPECTED_SHAPE = (720, 1280, 3)


def _is_expected_shape(shape: tuple | None) -> bool:
    if not issubclass(type(shape), tuple) or tuple.__len__(shape) != 3:
        return False

    # Read the stored dimensions directly, including on tuple subclasses.
    dimensions = tuple.__getitem__(shape, slice(None))
    return all(type(dimension) is int for dimension in dimensions) and dimensions == _EXPECTED_SHAPE


def decoded_shapes_are_valid(first_shape: tuple | None, second_shape: tuple | None) -> bool:
    """Return whether both saved shapes are (720, 1280, 3) with exact int dimensions.

    Dimensions are ordered height, width, channel. A missing shape (None)
    makes the pair invalid.
    """
    return _is_expected_shape(first_shape) and _is_expected_shape(second_shape)
