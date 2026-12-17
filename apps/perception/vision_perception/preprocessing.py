# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Pure array transformation; NumPy is injected in isolated unit tests."""
from itertools import repeat


def chw(image, np, normalized=False, *, out=None):
    """Convert a BGR image into RGB NCHW, optionally using a caller-owned buffer."""
    if out is None:
        scaled = image[:, :, ::-1].astype(np.float32) / np.float32(255)
        out = np.ascontiguousarray(scaled.transpose(2, 0, 1)[None])
    else:
        rgb = image[:, :, ::-1].transpose(2, 0, 1)
        np.divide(rgb, np.float32(255), dtype=np.float32, out=out[0])
    if normalized:
        mean = np.asarray([.485, .456, .406], np.float32).reshape(1, 3, 1, 1)
        std = np.asarray([.229, .224, .225], np.float32).reshape(1, 3, 1, 1)
        np.subtract(out, mean, out=out)
        np.divide(out, std, out=out)
    return out


def tensors(decoded, mappings, np, cv2, *, buffers=None):
    """Build the shared tensor and the two temporal tensors for a frame pair.

    When supplied, buffers must contain distinct contiguous FP32 arrays of
    shape (1, 3, 512, 1024), in shared, previous, current order. The caller
    must finish reading the returned tensors before reusing their buffers.
    """
    if buffers is None:
        destinations = repeat(None)
    else:
        shared, previous, current = buffers
        if (
            np.shares_memory(shared, previous)
            or np.shares_memory(shared, current)
            or np.shares_memory(previous, current)
        ):
            raise ValueError("Output tensor buffers must not overlap in memory")
        destinations = iter((shared, previous, current))
    cropped = cv2.resize(decoded[1][80:], (1024, 512), interpolation=cv2.INTER_LINEAR)
    plain = chw(cropped, np, out=next(destinations))
    temporal = []
    for image, warp, out in zip(decoded, mappings, destinations):
        warped = cv2.warpPerspective(image, np.asarray(warp, np.float64), (1024, 512),
                                     flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
        temporal.append(chw(warped, np, True, out=out))
    return plain, temporal
