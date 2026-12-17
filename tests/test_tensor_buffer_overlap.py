# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""VP-TC-02 coverage for Perception output storage isolation."""

from itertools import combinations
from math import prod
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from vision_perception.preprocessing import chw, tensors


SHAPE = (1, 3, 512, 1024)
SIZE = prod(SHAPE)
IMAGE_SHAPE = (512, 1024, 3)
BUFFER_PAIRS = tuple(combinations(range(3), 2))


def filled_output(pixel):
    return np.broadcast_to(np.array(pixel, dtype=np.uint8), IMAGE_SHAPE).copy()


def backing_store(size, byte):
    storage = np.empty(size, dtype=np.float32)
    storage.view(np.uint8).fill(byte)
    return storage


class TensorBufferOverlapTests(unittest.TestCase):
    def setUp(self):
        older = np.zeros((82, 2, 3), dtype=np.uint8)
        newer = np.zeros_like(older)
        older[0, 0] = (12, 31, 74)
        newer[0, 1] = (85, 126, 201)
        older[80, 0] = (16, 37, 58)
        newer[80, 0] = (61, 142, 223)
        self.frames = (older, newer)
        self.mappings = (np.eye(3), np.eye(3))
        self.mappings[1][0, 2] = 1

    def fake_cv2(self):
        def resize(image, size, *, interpolation):
            return filled_output(image[0, 0])

        def warp(image, matrix, size, *, flags, borderMode):
            return filled_output(image[0, int(matrix[0, 2])])

        return SimpleNamespace(
            resize=Mock(side_effect=resize),
            warpPerspective=Mock(side_effect=warp),
            INTER_LINEAR=1,
            BORDER_REFLECT_101=4,
        )

    def assert_rejected(self, buffers, backing):
        cv2 = self.fake_cv2()
        sentinels = [storage.tobytes() for storage in backing]
        with self.assertRaisesRegex(ValueError, "overlap"):
            tensors(self.frames, self.mappings, np, cv2, buffers=buffers)
        cv2.resize.assert_not_called()
        cv2.warpPerspective.assert_not_called()
        for storage, sentinel in zip(backing, sentinels):
            self.assertEqual(storage.tobytes(), sentinel)

    def test_rejects_repeated_buffer_for_every_pair(self):
        for left, right in BUFFER_PAIRS:
            with self.subTest(left=left, right=right):
                backing = [backing_store(SIZE, byte) for byte in (0x31, 0x45)]
                repeated, separate = (storage.reshape(SHAPE) for storage in backing)
                buffers = [separate] * 3
                buffers[left] = buffers[right] = repeated
                self.assert_rejected(buffers, backing)

    def test_rejects_partial_overlap_for_every_pair(self):
        for left, right in BUFFER_PAIRS:
            with self.subTest(left=left, right=right):
                shared = backing_store(SIZE + SIZE // 2, 0x32)
                separate = backing_store(SIZE, 0x46)
                buffers = [separate.reshape(SHAPE)] * 3
                buffers[left] = shared[:SIZE].reshape(SHAPE)
                buffers[right] = shared[SIZE // 2:].reshape(SHAPE)
                self.assert_rejected(buffers, (shared, separate))

    def test_recovers_with_disjoint_views_and_preserves_values_and_order(self):
        storage = backing_store(3 * SIZE, 0x37)
        adjacent = tuple(
            storage[start:start + SIZE].reshape(SHAPE)
            for start in range(0, 3 * SIZE, SIZE)
        )
        overlapping = storage[SIZE // 2:SIZE // 2 + SIZE].reshape(SHAPE)
        self.assert_rejected((adjacent[0], overlapping, adjacent[2]), (storage,))

        plain, temporal = tensors(self.frames, self.mappings, np, self.fake_cv2())
        expected = (
            chw(filled_output((61, 142, 223)), np),
            chw(filled_output((12, 31, 74)), np, normalized=True),
            chw(filled_output((85, 126, 201)), np, normalized=True),
        )
        self.assertEqual(len(temporal), 2)
        default_outputs = (plain, *temporal)
        for actual, reference in zip(default_outputs, expected):
            self.assertEqual(actual.shape, SHAPE)
            self.assertEqual(actual.dtype, np.float32)
            self.assertTrue(actual.flags.c_contiguous)
            self.assertEqual(actual.tobytes(), reference.tobytes())

        separate = tuple(np.empty(SHAPE, dtype=np.float32) for _ in range(3))
        for kind, buffers in (("adjacent", adjacent), ("separate", separate)):
            with self.subTest(kind=kind):
                cv2 = self.fake_cv2()
                plain, temporal = tensors(
                    self.frames, self.mappings, np, cv2,
                    buffers=(buffer for buffer in buffers),
                )
                self.assertEqual(len(temporal), 2)
                for actual, supplied, reference in zip(
                    (plain, *temporal), buffers, default_outputs
                ):
                    self.assertIs(actual, supplied)
                    self.assertEqual(actual.tobytes(), reference.tobytes())
                cv2.resize.assert_called_once()
                self.assertEqual(cv2.warpPerspective.call_count, 2)
                for call, frame, mapping in zip(
                    cv2.warpPerspective.call_args_list, self.frames, self.mappings
                ):
                    self.assertIs(call.args[0], frame)
                    np.testing.assert_array_equal(call.args[1], mapping)


if __name__ == "__main__":
    unittest.main()
