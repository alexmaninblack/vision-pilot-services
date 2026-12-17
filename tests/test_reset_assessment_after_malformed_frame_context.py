# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline regression for Assessment context loss and recovery."""

import unittest
from unittest.mock import Mock, patch

import fixtures as f
from vision_assessment.core import Assessment
from vision_common import protocol as p


class AssessmentContextRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.algorithm = Mock()
        self.algorithm.update.return_value = {
            'lead': dict(
                valid=True, present=False, distanceMetres=None,
                relativeSpeedMps=None, distanceStddevMetres=None,
            ),
            'path': dict(
                valid=True, points=[[1.0, 0.0], [2.0, 0.0]],
                crossTrackMetres=0.0, yawRadians=0.0, curvaturePerMetre=0.0,
            ),
            'plan': dict(valid=True, accelerationMps2=0.0, steeringRadians=[0.0]),
        }
        self.core = Assessment(self.algorithm, epoch=f.uid(5), clock=lambda: 1.0)
        first = self.core.process(f.perception(1, 2), f.context(2))
        self.assertEqual((first['state'], first['reason']), ('WARMING', 'FIRST_INPUT'))
        self.algorithm.update.assert_not_called()
        self.assert_available(3)

    def assert_capture(self, result, raw):
        self.assertEqual(result['binding'], raw['binding'])
        self.assertEqual(result['frames'], raw['frames'])
        self.assertEqual(result['input'], dict(
            raw['producer'], modelProfile=raw['modelProfile'],
            preprocessingProfile=raw['preprocessingProfile'],
        ))
        self.assertEqual(result['deltaSimulationNs'], 100_000_000)

    def assert_invalid_estimates(self, result):
        for name in ('path', 'lead', 'plan'):
            self.assertIs(result[name]['valid'], False, name)

    def assert_available(self, frame_number):
        raw = f.perception(frame_number - 1, frame_number)
        context = f.context(frame_number)
        self.algorithm.reset_mock()
        result = self.core.process(raw, context)
        self.assertEqual((result['state'], result['reason']), ('AVAILABLE', 'CURRENT'))
        self.assert_capture(result, raw)
        for name in ('path', 'lead', 'plan'):
            self.assertIs(result[name]['valid'], True, name)
        self.algorithm.update.assert_called_once_with(raw, context, 0.1)

    def assert_recovery(self, frame_number):
        raw = f.perception(frame_number - 1, frame_number)
        self.algorithm.reset_mock()
        result = self.core.process(raw, f.context(frame_number))
        self.assertEqual((result['state'], result['reason']), ('WARMING', 'INPUT_RECOVERED'))
        self.assert_capture(result, raw)
        self.assert_invalid_estimates(result)
        self.algorithm.update.assert_not_called()
        self.assert_available(frame_number + 1)

    def test_malformed_frame_context_rejects_and_recovers_twice(self):
        validate_context = p.context
        for frame_number, code in ((4, 'DIGEST_INVALID'), (7, 'FIELDS_INVALID')):
            with self.subTest(frame=frame_number, code=code):
                raw = f.perception(frame_number - 1, frame_number)
                context = f.context(frame_number)
                if code == 'DIGEST_INVALID':
                    context['frame']['sha256'] = 'invalid'
                else:
                    del context['frame']['sha256']

                rejected = []

                def capture_validation_error(value):
                    try:
                        return validate_context(value)
                    except p.Invalid as error:
                        rejected.append(error)
                        raise

                self.algorithm.reset_mock()
                with patch.object(p, 'context', side_effect=capture_validation_error), (
                    patch.object(p, 'assessment', wraps=p.assessment)
                ) as validate_assessment:
                    with self.assertRaises(p.Invalid) as raised:
                        self.core.process(raw, context)
                    validate_assessment.assert_not_called()

                self.assertEqual(len(rejected), 1)
                self.assertIs(raised.exception, rejected[0])
                self.assertIs(type(raised.exception), p.Invalid)
                self.assertEqual(raised.exception.args, (code,))
                self.algorithm.reset.assert_called_once_with()
                self.algorithm.update.assert_not_called()
                self.assert_recovery(frame_number + 1)

    def test_missing_context_stays_unavailable_then_recovers(self):
        self.algorithm.reset_mock()
        raw = f.perception(3, 4)
        result = self.core.process(raw, None)
        self.assertEqual(
            (result['state'], result['reason']), ('UNAVAILABLE', 'CONTEXT_UNAVAILABLE')
        )
        self.assert_capture(result, raw)
        self.assert_invalid_estimates(result)
        self.algorithm.reset.assert_called_once_with()
        self.algorithm.update.assert_not_called()
        self.assert_recovery(5)

    def test_well_formed_mismatch_rejects_then_recovers(self):
        raw = f.perception(3, 4)
        context = f.context(4)
        context['binding']['sourceEpoch'] = f.uid(88)
        p.context(context)

        self.algorithm.reset_mock()
        with patch.object(p, 'assessment', wraps=p.assessment) as validate_assessment:
            with self.assertRaises(p.Invalid) as raised:
                self.core.process(raw, context)
            validate_assessment.assert_not_called()

        self.assertEqual(raised.exception.args, ('CONTEXT_CAPTURE_MISMATCH',))
        self.algorithm.reset.assert_called_once_with()
        self.algorithm.update.assert_not_called()
        self.assert_recovery(5)


if __name__ == '__main__':
    unittest.main()
