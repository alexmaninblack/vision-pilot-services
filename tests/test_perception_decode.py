# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline regression for VP-TC-01 and VP-TC-02."""

from contextlib import ExitStack
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from vision_perception import __main__ as service
from vision_perception import runtime


class DecodeError(Exception):
    """Stand-in for cv2.error."""


def jpeg(frame):
    # SOI, 1280x720 three-component SOF, a frame-specific comment, SOS, EOI.
    header = bytes.fromhex("ffd8 ffc0 0011 08 02d0 0500 03 011100 021100 031100")
    return header + bytes.fromhex("fffe 0003") + bytes([frame]) + bytes.fromhex("ffda ffd9")


def model_value(shape, data):
    value = Mock(shape=shape)
    value.ravel.return_value = data
    return value


class PerceptionDecodeTest(unittest.TestCase):
    def setUp(self):
        patches = ExitStack()
        self.addCleanup(patches.close)
        self.mapping = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        self.mappings = [self.mapping, self.mapping]
        patches.enter_context(patch.object(runtime.p, "matrix"))
        self.image = SimpleNamespace(shape=(720, 1280, 3))
        self.decoder = Mock(return_value=self.image)
        self.numpy = SimpleNamespace(
            uint8=object(),
            frombuffer=Mock(side_effect=lambda raw, _dtype: raw),
            isfinite=Mock(return_value=SimpleNamespace(all=lambda: True)),
        )
        self.plain = object()
        self.temporal = [object(), object()]
        self.tensors = patches.enter_context(
            patch.object(runtime, "tensors", return_value=(self.plain, self.temporal))
        )
        self.models = {
            "autodrive": {"drive": 1},
            "autosteer": {"steer": 2},
            "autospeed": {"speed": 3},
        }
        for name, result in self.models.items():
            patches.enter_context(patch.object(runtime.outputs, name, return_value=result))

        self.runtime = runtime.Runtime.__new__(runtime.Runtime)
        self.runtime.np = self.numpy
        self.runtime.cv2 = SimpleNamespace(
            error=DecodeError, imdecode=self.decoder, IMREAD_COLOR=1
        )
        self.runtime.ort = SimpleNamespace(RunOptions=Mock)
        self.runtime.pool = Mock()
        self.runtime.pool.submit.side_effect = (
            lambda function, *args: SimpleNamespace(result=lambda: function(*args))
        )
        steer_data = Mock()
        steer_data.tolist.return_value = [0.0] * 64
        speed_data = Mock()
        speed_data.tolist.return_value = []
        self.runtime.names = {
            "autodrive": ["older", "newer"],
            "autosteer": ["image"],
            "autospeed": ["image"],
        }
        self.runtime.sessions = {
            "autodrive": SimpleNamespace(run=Mock(return_value=[
                model_value((1, 1), [float(index)]) for index in range(3)
            ])),
            "autosteer": SimpleNamespace(run=Mock(return_value=[
                model_value((1, 1, 64, 1), steer_data) for _ in range(2)
            ])),
            "autospeed": SimpleNamespace(run=Mock(return_value=[
                self._speed_value(speed_data)
            ])),
        }

    @staticmethod
    def _speed_value(data):
        class SpeedValue:
            shape = (1, 8, 10752)

            def __getitem__(self, index):
                if index != 0:
                    raise IndexError(index)
                return data

        return SpeedValue()

    def assert_no_inference(self):
        self.tensors.assert_not_called()
        self.runtime.pool.submit.assert_not_called()
        for session in self.runtime.sessions.values():
            session.run.assert_not_called()

    def test_existing_pixel_rejections(self):
        for bad_image in (None, SimpleNamespace(shape=(720, 1280, 1))):
            with self.subTest(bad_image=bad_image):
                self.decoder.side_effect = [self.image, bad_image]
                with self.assertRaisesRegex(runtime.Invalid, "^PIXEL_DECODE_INVALID$"):
                    self.runtime.run([jpeg(1), jpeg(2)], self.mappings)
                self.assert_no_inference()

    def test_unrelated_exceptions_propagate(self):
        unexpected = ValueError("unrelated decode failure")
        self.decoder.side_effect = unexpected
        with self.assertRaises(ValueError) as raised:
            self.runtime.run([jpeg(1), jpeg(2)], self.mappings)
        self.assertIs(raised.exception, unexpected)
        self.assert_no_inference()

        outside_decode = DecodeError("buffer conversion failure")
        self.decoder.reset_mock(side_effect=True)
        self.numpy.frombuffer.side_effect = outside_decode
        with self.assertRaises(DecodeError) as raised:
            self.runtime.run([jpeg(1), jpeg(2)], self.mappings)
        self.assertIs(raised.exception, outside_decode)
        self.decoder.assert_not_called()
        self.assert_no_inference()

    def test_loop_rejects_both_slots_then_publishes_next_fresh_pair(self):
        binding = dict(componentEpoch="camera", sourceEpoch="source", calibrationId="profile")
        frames = [[{"frame": n}, {"frame": n + 1}] for n in (1, 3, 5)]
        pairs = [(binding, identities, [jpeg(f["frame"]) for f in identities])
                 for identities in frames]
        older_error = DecodeError("older frame")
        newer_error = DecodeError("newer frame")
        errors = {jpeg(1): older_error, jpeg(4): newer_error}
        fresh_images = [SimpleNamespace(shape=(720, 1280, 3), frame=n) for n in (5, 6)]
        decoded_images = dict(zip(pairs[2][2], fresh_images))

        def decode(raw, flag):
            self.assertEqual(flag, self.runtime.cv2.IMREAD_COLOR)
            if raw in errors:
                raise errors[raw]
            return decoded_images.get(raw, self.image)

        self.decoder.side_effect = decode
        baseline, _ = self.runtime.run(pairs[2][2], self.mappings)
        self.assertEqual(baseline, self.models)
        self.decoder.reset_mock()
        self.tensors.reset_mock()
        self.runtime.pool.submit.reset_mock()
        for session in self.runtime.sessions.values():
            session.run.reset_mock()

        stop = Mock()
        stop.is_set.return_value = False
        publish = Mock()
        outcomes = []

        def inference_counts():
            return [session.run.call_count for session in self.runtime.sessions.values()]

        def request(operation, **kwargs):
            if operation == "publish":
                publish(kwargs["value"])
            elif kwargs:
                return dict(binding=kwargs["binding"], frames=kwargs["frames"],
                            calibration=dict(available=True, profile={}, rawToModel=self.mappings))

        def next_pair():
            index = next(pair_indices)
            if index < 3:
                self.assertEqual(len(outcomes), index)
                self.assertEqual(inference_counts(), [0, 0, 0])
                publish.assert_not_called()
                return pairs[index]
            stop.is_set.return_value = True
            return None

        def run_pair(jpegs, mappings):
            try:
                models, timings = self.runtime.run(jpegs, mappings)
            except runtime.Invalid as error:
                outcomes.append(error)
                raise
            outcomes.append(models)
            return models, timings

        pair_indices = iter(range(4))
        offline_runtime = SimpleNamespace(run=run_pair, close=Mock())
        publisher = SimpleNamespace(request=request)
        with ExitStack() as patches:
            patches.enter_context(patch.object(service, "sys", SimpleNamespace(platform="linux")))
            patches.enter_context(patch.object(service, "os", SimpleNamespace(
                uname=lambda: SimpleNamespace(machine="aarch64"), getuid=lambda: 1000
            )))
            path = patches.enter_context(patch.object(service, "Path"))
            (path.return_value / "service-manifest.json").read_bytes.return_value = (
                b'{"version":"1.0.0"}'
            )
            patches.enter_context(patch.object(service.p, "version", return_value="1.0.0"))
            patches.enter_context(patch.object(service, "Runtime", return_value=offline_runtime))
            patches.enter_context(patch.object(service, "Client", return_value=publisher))
            patches.enter_context(patch.object(service, "camera_pair", side_effect=next_pair))
            patches.enter_context(patch.object(service.threading, "Event", return_value=stop))
            patches.enter_context(patch.object(service.signal, "signal"))
            patches.enter_context(patch.object(service, "calibration"))
            patches.enter_context(patch.object(service.p, "calibration"))
            validate = patches.enter_context(patch.object(service.p, "perception"))
            diagnostics = patches.enter_context(patch("builtins.print"))
            self.assertEqual(service.main(), 0)

        self.assertEqual(len(outcomes), 3)
        for outcome, cause in zip(outcomes[:2], (older_error, newer_error)):
            self.assertIsInstance(outcome, runtime.Invalid)
            self.assertEqual(str(outcome), "PIXEL_DECODE_INVALID")
            self.assertIs(outcome.__cause__, cause)
        self.assertEqual(outcomes[2], self.models)
        diagnostics.assert_called_once_with(
            '{"state": "UNAVAILABLE", "reason": "PIXEL_DECODE_INVALID"}', flush=True
        )
        self.assertEqual(self.decoder.call_args_list, [call(jpeg(n), 1) for n in (1, 3, 4, 5, 6)])
        self.assertEqual(inference_counts(), [1, 1, 1])
        self.tensors.assert_called_once_with(
            fresh_images, self.mappings, self.numpy, self.runtime.cv2
        )
        expected_inputs = {
            "autodrive": dict(zip(self.runtime.names["autodrive"], self.temporal)),
            "autosteer": {"image": self.plain},
            "autospeed": {"image": self.plain},
        }
        for name, session in self.runtime.sessions.items():
            self.assertEqual(session.run.call_args.args[:2], (None, expected_inputs[name]))

        publish.assert_called_once()
        value = publish.call_args.args[0]
        validate.assert_called_once_with(value)
        self.assertEqual(value["binding"], binding)
        self.assertEqual(value["frames"], frames[2])
        self.assertEqual(value["producer"]["sequence"], 1)
        self.assertEqual(value["modelProfile"], service.p.MODEL_PROFILE)
        self.assertEqual(value["preprocessingProfile"], service.p.PREPROCESSING_PROFILE)
        self.assertEqual(value["models"], baseline)
        offline_runtime.close.assert_called_once_with()
