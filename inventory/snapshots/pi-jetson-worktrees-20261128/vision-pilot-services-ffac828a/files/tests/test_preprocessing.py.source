# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import numpy as np
from vision_perception.preprocessing import chw,tensors


class PreprocessingTests(unittest.TestCase):
    def test_color_layout_scaling_and_distinct_normalization(self):
        image=np.asarray([[[0,0,255],[255,0,0]]],dtype=np.uint8)
        plain=chw(image,np);self.assertEqual(plain.shape,(1,3,1,2));self.assertEqual(plain.dtype,np.float32)
        np.testing.assert_array_equal(plain[0,:,0,0],[1.,0.,0.]);np.testing.assert_array_equal(plain[0,:,0,1],[0.,0.,1.])
        normalized=chw(image,np,True)
        np.testing.assert_allclose(normalized[0,:,0,0],[(1-.485)/.229,-.456/.224,-.406/.225],rtol=1e-6)
        self.assertTrue(plain.flags.c_contiguous);self.assertTrue(normalized.flags.c_contiguous)

    def test_chw_writes_exact_fp32_values_into_provided_buffer(self):
        values = np.arange(256, dtype=np.uint8).reshape(16, 16)
        image = np.stack((values, values.T, values[::-1]), axis=-1)[:, ::-1]
        expected = np.ascontiguousarray(
            (image[:, :, ::-1].astype(np.float32) / np.float32(255)).transpose(2, 0, 1)[None])
        out = np.empty_like(expected)
        self.assertIs(chw(image, np, out=out), out)
        self.assertEqual(out.tobytes(), expected.tobytes())
        mean = np.array([.485, .456, .406], dtype=np.float32)[None, :, None, None]
        std = np.array([.229, .224, .225], dtype=np.float32)[None, :, None, None]
        self.assertIs(chw(image, np, True, out=out), out)
        self.assertEqual(out.tobytes(), ((expected - mean) / std).tobytes())

    def test_frame_pairs_reuse_three_distinct_buffers(self):
        frames = [np.zeros((720, 1280, 3), np.uint8)] * 2
        cropped = np.full((512, 1024, 3), 42, np.uint8)
        warped = [np.full_like(cropped, v) for v in (19, 183)]
        cv2 = SimpleNamespace(resize=Mock(return_value=cropped),
                              warpPerspective=Mock(side_effect=warped + warped[::-1]),
                              INTER_LINEAR=1, BORDER_REFLECT_101=4)
        mappings = [np.eye(3), np.eye(3)]
        buffers = tuple(np.empty((1, 3, 512, 1024), np.float32) for _ in range(3))
        for expected_warps in (warped, warped[::-1]):
            plain, temporal = tensors(frames, mappings, np, cv2, buffers=buffers)
            for output, buffer, image in zip((plain, *temporal), buffers, (cropped, *expected_warps)):
                self.assertIs(output, buffer)
                self.assertEqual(output.tobytes(), chw(image, np, output is not plain).tobytes())

    def test_plain_top_crop_and_temporal_homography_are_not_interchanged(self):
        image=np.zeros((720,1280,3),np.uint8);resized=np.zeros((512,1024,3),np.uint8)
        cv2=SimpleNamespace(resize=Mock(return_value=resized),warpPerspective=Mock(return_value=resized),INTER_LINEAR=1,BORDER_REFLECT_101=4)
        matrix=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]
        other=[[1.,0.,2.],[0.,1.,0.],[0.,0.,1.]]
        plain,pair=tensors([image,image],[matrix,other],np,cv2)
        self.assertEqual(cv2.resize.call_args.args[0].shape,(640,1280,3));self.assertEqual(cv2.resize.call_args.args[1],(1024,512))
        self.assertEqual(cv2.warpPerspective.call_count,2)
        for call,mapping in zip(cv2.warpPerspective.call_args_list,[matrix,other]):
            np.testing.assert_array_equal(call.args[1],mapping);self.assertEqual(call.kwargs['borderMode'],4)
        self.assertEqual(plain.shape,(1,3,512,1024));self.assertEqual(len(pair),2)


if __name__=='__main__':unittest.main()
