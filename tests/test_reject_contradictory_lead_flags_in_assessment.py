# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline VP-TC-04 regressions for native Assessment output validation."""
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

import fixtures as f
from vision_assessment import __main__ as service
from vision_assessment import native
from vision_common import protocol as p


def output(lead_valid=1, lead_present=1, distance=42.5):
    value = native.Output()
    value.abi = 1
    value.lead_valid = lead_valid
    value.lead_present = lead_present
    value.distance_m = distance
    value.relative_speed_mps = -2.25
    value.distance_stddev_m = 0.75
    return value


def estimate(distance):
    return {
        'lead': dict(valid=True, present=True, distanceMetres=distance,
                     relativeSpeedMps=-2.25, distanceStddevMetres=0.75),
        'path': dict(valid=True, points=[[1.0, 0.0], [2.0, 0.25]],
                     crossTrackMetres=0.25, yawRadians=0.125, curvaturePerMetre=0.0),
        'plan': dict(valid=True, accelerationMps2=-0.5, steeringRadians=[0.125, 0.25]),
    }


class NativeOutputTests(unittest.TestCase):
    def assert_invalid_output(self, value):
        with patch.object(native, 'absent', wraps=native.absent) as construct:
            with self.assertRaises(p.Invalid) as error:
                native.decode(value)
            self.assertEqual(str(error.exception), 'NATIVE_OUTPUT_ABI_INVALID')
            construct.assert_not_called()

    def test_contradictory_lead_flags_rejected_twice_before_construction(self):
        contradictory = output(0, 1)
        for second in (contradictory, output(0, 1)):
            with self.subTest(same_object=second is contradictory):
                self.assert_invalid_output(contradictory)
                self.assert_invalid_output(second)
                self.assertEqual(native.decode(output())['lead'], estimate(42.5)['lead'])

    def test_unavailable_lead_has_null_presence_and_metrics(self):
        self.assertEqual(
            native.decode(output(0, 0))['lead'],
            dict(valid=False, present=None, distanceMetres=None,
                 relativeSpeedMps=None, distanceStddevMetres=None),
        )

    def test_clear_road_sentinel_has_null_metrics(self):
        self.assertEqual(
            native.decode(output(1, 0, distance=150.0))['lead'],
            dict(valid=True, present=False, distanceMetres=None,
                 relativeSpeedMps=None, distanceStddevMetres=None),
        )

    def test_present_lead_has_all_metrics(self):
        self.assertEqual(native.decode(output())['lead'], estimate(42.5)['lead'])

    def test_existing_abi_flag_and_count_checks(self):
        for field, rejected in (
            ('abi', 0), ('abi', 2),
            ('lead_valid', 2), ('lead_present', 2),
            ('path_valid', 2), ('plan_valid', 2),
            ('path_count', 65), ('steering_count', 65),
        ):
            with self.subTest(field=field, value=rejected):
                value = output()
                setattr(value, field, rejected)
                self.assert_invalid_output(value)

    def test_path_and_plan_decode_at_valid_abi_counts(self):
        path = [[index + 0.5, -index - 0.25] for index in range(64)]
        steering = [index / 64 for index in range(64)]
        for count in (0, 1, 64):
            with self.subTest(count=count):
                value = output()
                value.path_valid = value.plan_valid = 1
                value.path_count = value.steering_count = count
                value.path[:] = [coordinate for point in path for coordinate in point]
                value.steering[:] = steering
                value.cte_m, value.yaw_rad, value.curvature = 0.5, 0.25, 0.125
                value.acceleration = -0.75

                result = native.decode(value)

                self.assertEqual(
                    result['path'],
                    dict(valid=True, points=path[:count], crossTrackMetres=0.5,
                         yawRadians=0.25, curvaturePerMetre=0.125),
                )
                self.assertEqual(
                    result['plan'],
                    dict(valid=True, accelerationMps2=-0.75,
                         steeringRadians=steering[:count]),
                )


class AssessmentPublishRecoveryTests(unittest.TestCase):
    def test_loop_publishes_matched_captures_through_two_algorithm_failures(self):
        inputs = [f.perception(sequence, sequence + 1) for sequence in range(1, 8)]
        contexts = [f.context(raw['frames'][-1]['frame']) for raw in inputs]
        initial_estimate = estimate(42.5)
        recovered_estimate = estimate(45.0)
        algorithm = Mock(spec=('update', 'reset', 'close'))
        algorithm.update.side_effect = [
            initial_estimate,
            p.Invalid('NATIVE_OUTPUT_ABI_INVALID'),
            p.Invalid('NATIVE_OUTPUT_ABI_INVALID'),
            recovered_estimate,
        ]
        reader = Mock()
        context_reader = Mock()
        publisher = Mock()
        raw_results = iter(inputs)
        context_results = iter(contexts)
        reader.request.side_effect = (
            lambda operation, **kwargs: next(raw_results) if operation == 'latest' else {}
        )
        context_reader.request.side_effect = (
            lambda operation, **kwargs: next(context_results) if operation == 'context' else {}
        )
        published_counts = []

        def observe_request(operation, **kwargs):
            if operation == 'publish':
                published_counts.append((algorithm.update.call_count, algorithm.reset.call_count))
            return {}

        publisher.request.side_effect = observe_request
        clients = {
            'perception-read': reader,
            'context-read': context_reader,
            'assessment-publish': publisher,
        }
        client = Mock(side_effect=clients.__getitem__)
        stop = Mock()
        stop.is_set.side_effect = [False] * len(inputs) + [True]
        manifest = Mock()
        manifest.read_bytes.return_value = b'{"version":"0.1.0"}'
        root = MagicMock()
        root.__truediv__.return_value = manifest

        with patch.multiple(
            service,
            sys=SimpleNamespace(platform='linux'),
            os=SimpleNamespace(uname=lambda: SimpleNamespace(machine='aarch64'),
                               getuid=lambda: 1000),
            Path=Mock(return_value=root),
            signal=SimpleNamespace(SIGTERM=service.signal.SIGTERM,
                                   SIGINT=service.signal.SIGINT, signal=Mock()),
            threading=SimpleNamespace(Event=Mock(return_value=stop)),
            Native=Mock(return_value=algorithm),
            Client=client,
        ):
            self.assertEqual(service.main(), 0)

        root.__truediv__.assert_called_once_with('service-manifest.json')
        manifest.read_bytes.assert_called_once_with()
        algorithm.close.assert_called_once_with()
        stop.wait.assert_not_called()

        expected_reads = []
        expected_contexts = []
        previous = None
        for raw in inputs:
            expected_reads.extend((call('status'), call('latest', after=previous)))
            expected_contexts.extend((
                call('status'),
                call('context', binding=raw['binding'], frame=raw['frames'][-1]),
            ))
            previous = raw['producer']
        self.assertEqual(reader.request.call_args_list, expected_reads)
        self.assertEqual(context_reader.request.call_args_list, expected_contexts)
        self.assertEqual(
            algorithm.update.call_args_list,
            [call(inputs[index], contexts[index], 0.1) for index in (1, 2, 4, 6)],
        )

        requests = publisher.request.call_args_list
        self.assertEqual(len(requests), 2 * len(inputs))
        self.assertEqual(requests[::2], [call('status')] * len(inputs))
        self.assertEqual(published_counts[:2], [(0, 1), (1, 1)])
        baseline_updates, baseline_resets = published_counts[1]
        self.assertEqual(
            [(updates - baseline_updates, resets - baseline_resets)
             for updates, resets in published_counts[2:]],
            [(1, 1), (1, 2), (2, 3), (2, 4), (3, 4)],
        )

        absent_fixture = f.assessment()
        absent = {field: absent_fixture[field] for field in ('lead', 'path', 'plan')}
        expected = (
            ('WARMING', 'FIRST_INPUT', absent),
            ('AVAILABLE', 'CURRENT', initial_estimate),
            ('UNAVAILABLE', 'ALGORITHM_INVALID', absent),
            ('WARMING', 'INPUT_RECOVERED', absent),
            ('UNAVAILABLE', 'ALGORITHM_INVALID', absent),
            ('WARMING', 'INPUT_RECOVERED', absent),
            ('AVAILABLE', 'CURRENT', recovered_estimate),
        )
        for sequence, (request, raw, expected_result) in enumerate(
            zip(requests[1::2], inputs, expected), start=1,
        ):
            with self.subTest(sequence=sequence):
                self.assertEqual(request.args, ('publish',))
                self.assertEqual(set(request.kwargs), {'value'})
                value = p.assessment(request.kwargs['value'])
                state, reason, estimates = expected_result
                self.assertEqual(value['producer']['sequence'], sequence)
                self.assertEqual(value['binding'], raw['binding'])
                self.assertEqual(value['frames'], raw['frames'])
                self.assertEqual(
                    value['input'],
                    dict(raw['producer'], modelProfile=raw['modelProfile'],
                         preprocessingProfile=raw['preprocessingProfile']),
                )
                self.assertEqual(value['deltaSimulationNs'], None if sequence == 1 else 100_000_000)
                self.assertEqual((value['state'], value['reason']), (state, reason))
                self.assertEqual({field: value[field] for field in estimates}, estimates)


if __name__ == '__main__':
    unittest.main()
