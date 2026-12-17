# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
import math
import unittest
from unittest.mock import patch

import numpy as np

from vision_common.protocol import Invalid
from vision_perception import outputs


def make_channels(*anchors):
    rows = np.zeros((8, 10752), dtype=np.float32)
    rows[4:] = -20
    rows[:, :len(anchors)] = np.asarray(anchors, dtype=np.float32).T
    return rows


def decode_list(rows):
    return outputs.autospeed(rows.tolist())


def decode_tensor(rows):
    return outputs.autospeed_tensor(rows, np)


class AutoSpeedBoxGeometryTests(unittest.TestCase):
    def assert_detection(self, detection, box, class_id, logits):
        self.assertEqual(detection['box'], box)
        self.assertEqual(detection['classId'], class_id)
        self.assertEqual(len(detection['probabilities']), len(logits))
        expected = [1 / (1 + math.exp(-logit)) for logit in logits]
        for actual, probability in zip(detection['probabilities'], expected):
            self.assertAlmostEqual(actual, probability, places=14)
        self.assertAlmostEqual(detection['score'], expected[class_id], places=14)

    def test_selected_collapsed_box_rejects_entire_result_before_nms(self):
        tiny = 2 ** -50
        valid = (64, 128, 16, 8, 0, 3, 0, 0)
        collapsed_width = (512, 512, tiny, 8, 2, 0, 0, 0)
        collapsed_height = (512, 512, 8, tiny, 2, 0, 0, 0)

        for decode in (decode_list, decode_tensor):
            for anchors, case in (
                ((collapsed_width,), 'width only'),
                ((collapsed_height,), 'height only'),
                ((valid, collapsed_width), 'valid followed by collapsed width'),
                ((valid, collapsed_height), 'valid followed by collapsed height'),
            ):
                with self.subTest(decoder=decode.__name__, case=case):
                    with patch.object(outputs, 'nms', wraps=outputs.nms) as nms:
                        with self.assertRaisesRegex(Invalid, '^AUTOSPEED_BOX_INVALID$'):
                            decode(make_channels(*anchors))
                        nms.assert_not_called()

                        result = decode(make_channels(valid))
                        nms.assert_called_once()
                        self.assertTrue(result['valid'])
                        self.assertEqual(len(result['detections']), 1)
                        self.assert_detection(
                            result['detections'][0], [56, 124, 72, 132], 1, valid[4:]
                        )

    def test_threshold_filtering_suppression_and_order_match_baseline(self):
        boundary = np.float32(math.log(1.5))
        below = np.nextafter(boundary, np.float32(-np.inf))
        above = np.nextafter(boundary, np.float32(np.inf))
        rows = make_channels(
            (512, 512, 2 ** -50, 8, below, 0, 0, 0),
            (32, 32, 8, 8, boundary, 0, 0, 0),
            (64, 64, 8, 8, above, 0, 0, 0),
            (160, 160, 8, 8, 0, 2, 0, 0),
            (161, 161, 8, 8, 1, 0, 0, 0),
            (96, 96, 8, 8, 0, 0, 2, 0),
            (240, 240, 8, 8, 3, 0, 0, 0),
        )
        expected = (
            ([236, 236, 244, 244], 0, (3, 0, 0, 0)),
            ([156, 156, 164, 164], 1, (0, 2, 0, 0)),
            ([92, 92, 100, 100], 2, (0, 0, 2, 0)),
            ([60, 60, 68, 68], 0, (float(above), 0, 0, 0)),
        )

        for decode in (decode_list, decode_tensor):
            with self.subTest(decoder=decode.__name__):
                result = decode(rows)
                self.assertTrue(result['valid'])
                self.assertEqual(len(result['detections']), len(expected))
                for detection, (box, class_id, logits) in zip(result['detections'], expected):
                    self.assert_detection(detection, box, class_id, logits)


class PerceptionCaptureRecoveryTests(unittest.TestCase):
    def test_collapsed_capture_is_withheld_and_fresh_pair_publishes(self):
        tiny = 2 ** -50
        valid = (64, 128, 16, 8, 0, 3, 0, 0)
        width_only = (512, 512, tiny, 8, 2, 0, 0, 0)
        height_only = (512, 512, 8, tiny, 2, 0, 0, 0)
        for invalid_anchors in (
            (width_only,), (height_only,), (valid, width_only), (valid, height_only)
        ):
            with self.subTest(invalid_anchors=invalid_anchors):
                self.check_capture_recovery(
                    make_channels(*invalid_anchors), make_channels(valid)
                )

    def check_capture_recovery(self, invalid_rows, valid_rows):
        import json
        from concurrent.futures import Future
        from types import SimpleNamespace
        from unittest.mock import MagicMock, Mock, call
        from uuid import UUID

        import fixtures
        from vision_perception import __main__ as service
        from vision_perception import runtime as runtime_module

        binding = fixtures.binding()

        def capture(first):
            frames = [
                dict(fixtures.frame(number), sha256=f'{number:064x}')
                for number in (first, first + 1)
            ]
            return binding, frames, [bytes([first]), bytes([first + 1])]

        invalid_pair = capture(10)
        fresh_pair = capture(12)
        calibration = fixtures.context()['calibration']
        calibration_view = dict(
            calibration,
            rawToModel=[calibration['rawToModel']] * 2,
            resizedToVehicle=[calibration['resizedToVehicle']] * 2,
        )
        publisher = Mock()
        publisher.request.side_effect = [
            {},
            dict(schemaVersion=1, kind='calibration', binding=binding,
                 frames=invalid_pair[1], calibration=calibration_view),
            {},
            dict(schemaVersion=1, kind='calibration', binding=binding,
                 frames=fresh_pair[1], calibration=calibration_view),
            {},
        ]

        # Execute the real inference callback inline so failures propagate through
        # Future.result() without creating workers or a scheduling dependency.
        def submit(fn, *args):
            job = Future()
            try:
                job.set_result(fn(*args))
            except Exception as error:
                job.set_exception(error)
            return job

        speed = Mock()
        speed.run.side_effect = [[invalid_rows[None, ...]], [valid_rows[None, ...]]]
        drive = Mock()
        drive.run.return_value = [np.array([[v]], dtype=np.float32) for v in (.25, -.5, 0)]
        steer = Mock()
        steer.run.return_value = [
            np.full((1, 1, 64, 1), v, dtype=np.float32) for v in (.5, .75)
        ]
        runtime = runtime_module.Runtime.__new__(runtime_module.Runtime)
        runtime.np = np
        runtime.cv2 = SimpleNamespace(
            IMREAD_COLOR=1, imdecode=Mock(return_value=SimpleNamespace(shape=(720, 1280, 3)))
        )
        runtime.ort = SimpleNamespace(RunOptions=Mock())
        runtime.sessions = dict(autodrive=drive, autosteer=steer, autospeed=speed)
        runtime.names = dict(autodrive=['previous', 'current'], autosteer=['image'],
                             autospeed=['image'])
        runtime.pool = Mock()
        runtime.pool.submit.side_effect = submit

        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        root = MagicMock()
        (root / 'service-manifest.json').read_bytes.return_value = b'{"version":"0.1.0"}'

        with (
            patch.object(service, 'sys', SimpleNamespace(platform='linux')),
            patch.object(service, 'os', SimpleNamespace(
                uname=lambda: SimpleNamespace(machine='aarch64'), getuid=lambda: 1000
            )),
            patch.object(service, 'Path', return_value=root),
            patch.object(service, 'Runtime', return_value=runtime),
            patch.object(service, 'Client', return_value=publisher) as client,
            patch.object(service, 'camera_pair') as camera_pair,
            patch.object(service, 'threading', SimpleNamespace(Event=lambda: stop)),
            patch.object(service, 'signal', SimpleNamespace(signal=Mock(), SIGTERM=15, SIGINT=2)),
            patch.object(service, 'uuid4', return_value=UUID(fixtures.uid(4))),
            patch.object(service, 'print', create=True) as diagnostic,
            patch.object(runtime_module, 'dimensions') as dimensions,
            patch.object(runtime_module, 'tensors', return_value=('current', ['previous', 'current'])),
            patch.object(runtime_module, 'time', SimpleNamespace(perf_counter=lambda: 1.0)),
            patch.object(outputs, 'nms', wraps=outputs.nms) as nms,
        ):
            def next_pair():
                self.assertEqual(publisher.request.call_args_list, [
                    call('status'), call('status', binding=binding, frames=invalid_pair[1]),
                    call('status'),
                ])
                nms.assert_not_called()
                diagnostic.assert_called_once()
                self.assertEqual(json.loads(diagnostic.call_args.args[0]), {
                    'state': 'UNAVAILABLE', 'reason': 'AUTOSPEED_BOX_INVALID'
                })
                return fresh_pair

            pairs = iter((lambda: invalid_pair, next_pair))
            camera_pair.side_effect = lambda: next(pairs)()
            self.assertEqual(service.main(), 0)

        probabilities = [0.5, 1 / (1 + math.exp(-3)), 0.5, 0.5]
        expected = fixtures.perception(current=13)
        expected['frames'] = fresh_pair[1]
        expected['models'] = dict(
            autodrive=dict(valid=True, distanceNormalized=.25, curvatureRaw=-.5,
                           presenceProbability=.5),
            autosteer=dict(valid=True, xp=[.5] * 64, confidence=[.75] * 64),
            autospeed=dict(valid=True, detections=[
                dict(box=[56, 124, 72, 132], classId=1, score=probabilities[1],
                     probabilities=probabilities)
            ]),
        )
        expected['timingsMs'] = dict(decode=0., preprocess=0., total=0., autodrive=0.,
                                     autosteer=0., autospeed=0.)
        client.assert_called_once_with('perception-publish')
        self.assertEqual(publisher.request.call_args_list, [
            call('status'), call('status', binding=binding, frames=invalid_pair[1]),
            call('status'), call('status', binding=binding, frames=fresh_pair[1]),
            call('publish', value=expected),
        ])
        self.assertEqual(dimensions.call_args_list, [
            call(raw) for raw in invalid_pair[2] + fresh_pair[2]
        ])
        self.assertEqual(camera_pair.call_count, 2)
        diagnostic.assert_called_once()
        stop.wait.assert_called_once_with(.1)
        nms.assert_called_once()
        runtime.pool.shutdown.assert_called_once_with(wait=True, cancel_futures=True)


if __name__ == '__main__':
    unittest.main()
