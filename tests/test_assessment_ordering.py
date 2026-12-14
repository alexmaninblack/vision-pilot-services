# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Verify Assessment ordering and recovery offline (VP-RQ-06, VP-TC-06).

Each case starts with a current estimate, rejects the same input twice,
then checks that two fresh captures warm up and restore fusion in order.
"""

from copy import deepcopy
import unittest
from unittest.mock import Mock

import fixtures as f
from test_assessment import estimate
from vision_assessment.core import Assessment
from vision_common import protocol as p


class AssessmentOrderingTests(unittest.TestCase):
    def make_input_pair(self, ordering):
        sequence, number, stamp = ordering
        raw = f.perception(sequence=sequence, current=number)
        # Vary time independently of frame numbers while keeping a 100 ms pair.
        older, newer = raw["frames"]
        older["simulationTimeNs"] = stamp - 100_000_000
        older["sensorSimulationTimeNs"] = stamp - 100_000_000
        newer["simulationTimeNs"] = stamp
        newer["sensorSimulationTimeNs"] = stamp

        context = f.context(current=number)
        context["frame"] = deepcopy(newer)
        context["binding"] = deepcopy(raw["binding"])
        context["dynamics"]["simulationTimeNs"] = stamp
        return raw, context

    def assert_valid_input_pair(self, raw, context):
        p.perception(raw)
        p.context(context)
        self.assertEqual(raw["binding"], context["binding"])
        self.assertEqual(raw["frames"][-1], context["frame"])

    def assert_output_matches_input(self, result, raw):
        self.assertEqual(result["binding"], raw["binding"])
        self.assertEqual(result["frames"], raw["frames"])
        self.assertEqual(
            result["input"],
            dict(
                raw["producer"],
                modelProfile=raw["modelProfile"],
                preprocessingProfile=raw["preprocessingProfile"],
            ),
        )

    def assert_fusion_update(self, algorithm, raw, context, elapsed):
        actual_raw, actual_context, actual_elapsed = algorithm.update.call_args.args
        self.assertEqual(actual_raw, raw)
        self.assertEqual(actual_context, context)
        self.assertAlmostEqual(actual_elapsed, elapsed)

    def temporal_references(self, assessment):
        temporal = assessment.temporal
        return temporal.last_sequence, temporal.last_frame, temporal.last_time

    def exercise_rejection_and_recovery(self, offending_ordering):
        """Check two rejections, one recovery output and resumed fusion."""
        algorithm = Mock()
        algorithm.update.side_effect = lambda *_args, **_kwargs: estimate()
        assessment = Assessment(algorithm, epoch=f.uid(5), clock=lambda: 1.)

        first_raw, first_context = self.make_input_pair((10, 90, 9_800_000_000))
        self.assert_valid_input_pair(first_raw, first_context)
        first = assessment.process(first_raw, first_context)
        p.assessment(first)
        self.assertEqual((first["state"], first["reason"]), ("WARMING", "FIRST_INPUT"))
        algorithm.update.assert_not_called()

        accepted_ordering = (20, 100, 10_000_000_000)
        accepted_raw, accepted_context = self.make_input_pair(accepted_ordering)
        self.assert_valid_input_pair(accepted_raw, accepted_context)
        accepted = assessment.process(accepted_raw, accepted_context)
        p.assessment(accepted)
        self.assertEqual((accepted["state"], accepted["reason"]), ("AVAILABLE", "CURRENT"))
        self.assertEqual(accepted["deltaSimulationNs"], 200_000_000)
        q = accepted["producer"]["sequence"]
        self.assertEqual(q, 2)
        self.assertEqual(assessment.sequence, q)
        self.assertEqual(algorithm.update.call_count, 1)
        self.assert_fusion_update(algorithm, accepted_raw, accepted_context, 0.2)
        accepted_references = deepcopy(self.temporal_references(assessment))
        accepted_key = deepcopy(assessment.temporal.key)
        self.assertEqual(accepted_references, accepted_ordering)

        offending_raw, offending_context = self.make_input_pair(offending_ordering)
        saved_offending_pair = deepcopy((offending_raw, offending_context))
        for _ in range(2):
            self.assert_valid_input_pair(offending_raw, offending_context)
            with self.assertRaises(p.Invalid) as rejection:
                assessment.process(offending_raw, offending_context)
            self.assertEqual(str(rejection.exception), "TEMPORAL_REGRESSION")
            self.assertEqual((offending_raw, offending_context), saved_offending_pair)
            self.assertEqual(self.temporal_references(assessment), accepted_references)
            self.assertEqual(assessment.temporal.key, accepted_key)
            self.assertEqual(assessment.sequence, q)
            self.assertEqual(algorithm.update.call_count, 1)

        # Advance beyond the accepted values but below any larger rejected ones.
        recovery_ordering = (30, 110, 10_300_000_000)
        recovery_raw, recovery_context = self.make_input_pair(recovery_ordering)
        self.assert_valid_input_pair(recovery_raw, recovery_context)
        recovery = assessment.process(recovery_raw, recovery_context)
        p.assessment(recovery)
        self.assertEqual(
            (recovery["state"], recovery["reason"]),
            ("WARMING", "RECOVERY_AFTER_REGRESSION"),
        )
        self.assertIsNone(recovery["deltaSimulationNs"])
        self.assertEqual(recovery["producer"]["sequence"], q + 1)
        self.assertEqual(algorithm.update.call_count, 1)
        self.assertEqual(
            recovery["lead"],
            dict(
                valid=False,
                present=None,
                distanceMetres=None,
                relativeSpeedMps=None,
                distanceStddevMetres=None,
            ),
        )
        self.assertEqual(
            recovery["path"],
            dict(
                valid=False,
                points=None,
                crossTrackMetres=None,
                yawRadians=None,
                curvaturePerMetre=None,
            ),
        )
        self.assertEqual(
            recovery["plan"],
            dict(valid=False, accelerationMps2=None, steeringRadians=None),
        )
        self.assert_output_matches_input(recovery, recovery_raw)
        self.assertEqual(self.temporal_references(assessment), recovery_ordering)

        resumed_raw, resumed_context = self.make_input_pair((31, 111, 10_400_000_000))
        self.assert_valid_input_pair(resumed_raw, resumed_context)
        resumed = assessment.process(resumed_raw, resumed_context)
        p.assessment(resumed)
        self.assertEqual((resumed["state"], resumed["reason"]), ("AVAILABLE", "CURRENT"))
        self.assertEqual(resumed["producer"]["sequence"], q + 2)
        self.assertEqual(resumed["deltaSimulationNs"], 100_000_000)
        for estimate_name in ("lead", "path", "plan"):
            self.assertIs(resumed[estimate_name]["valid"], True)
        self.assert_output_matches_input(resumed, resumed_raw)
        self.assertEqual(algorithm.update.call_count, 2)
        self.assert_fusion_update(algorithm, resumed_raw, resumed_context, 0.1)

    def test_rejects_exact_duplicate(self):
        self.exercise_rejection_and_recovery((20, 100, 10_000_000_000))

    def test_rejects_repeated_producer_sequence(self):
        self.exercise_rejection_and_recovery((20, 120, 10_600_000_000))

    def test_rejects_regressed_producer_sequence(self):
        self.exercise_rejection_and_recovery((19, 120, 10_600_000_000))

    def test_rejects_repeated_newer_frame_number(self):
        self.exercise_rejection_and_recovery((40, 100, 10_600_000_000))

    def test_rejects_regressed_newer_frame_number(self):
        self.exercise_rejection_and_recovery((40, 99, 10_600_000_000))

    def test_rejects_repeated_newer_frame_simulation_timestamp(self):
        self.exercise_rejection_and_recovery((40, 120, 10_000_000_000))

    def test_rejects_regressed_newer_frame_simulation_timestamp(self):
        self.exercise_rejection_and_recovery((40, 120, 9_900_000_000))
