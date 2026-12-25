# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Saved Assessment diagnostic regressions."""

from copy import deepcopy
from importlib import import_module
from importlib.util import find_spec
import unittest
from unittest.mock import patch

import fixtures
from vision_common import protocol


MODULE = "vision_assessment.scene_completeness_diagnostic"
OUTCOMES = (
    (True, True, "BOTH"),
    (True, False, "PATH_ONLY"),
    (False, True, "LEAD_ONLY"),
    (False, False, "NEITHER"),
)


def saved_assessment(path_valid=True, lead_valid=True):
    message = fixtures.assessment()
    message.update(state="AVAILABLE", reason="CURRENT", deltaSimulationNs=100_000_000)
    if path_valid:
        message["path"].update(
            valid=True, points=[[1.0, 0.0]], crossTrackMetres=0.0,
            yawRadians=0.0, curvaturePerMetre=0.0,
        )
    if lead_valid:
        message["lead"].update(valid=True, present=False)
    return message


class ReadProbe:
    def __init__(self, value, reads, prefix=()):
        self.value = value
        self.reads = reads
        self.prefix = prefix

    def __getitem__(self, key):
        location = (*self.prefix, key)
        self.reads.append(location)
        item = self.value[key]
        return ReadProbe(item, self.reads, location) if isinstance(item, dict) else item


class SceneCompletenessDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "Diagnostic is absent")
        self.classify = import_module(MODULE).classify_scene_completeness

    def assert_token(self, message, expected):
        before = deepcopy(message)
        self.assertEqual(self.classify(message), expected)
        self.assertEqual(message, before)

    def assert_invalid(self, message, code):
        before = deepcopy(message)
        with self.assertRaisesRegex(protocol.Invalid, f"^{code}$"):
            self.classify(message)
        self.assertEqual(message, before)

    def test_truth_table_and_repeated_calls(self):
        for path_valid, lead_valid, expected in OUTCOMES:
            with self.subTest(path_valid=path_valid, lead_valid=lead_valid):
                message = saved_assessment(path_valid, lead_valid)
                self.assert_token(message, expected)
                self.assert_token(message, expected)
                if lead_valid:
                    message["lead"].update(
                        present=True, distanceMetres=25.0, relativeSpeedMps=-1.0,
                        distanceStddevMetres=0.5,
                    )
                    self.assert_token(message, expected)

    def test_validation_precedes_classification_reads(self):
        message = saved_assessment()
        reads = []
        probe = ReadProbe(message, reads)
        validate = protocol.assessment

        def validate_probe(value):
            self.assertIs(value, probe)
            validate(message)
            reads.append("validated")
            return value

        with patch.object(protocol, "assessment", side_effect=validate_probe) as validator:
            self.assertEqual(self.classify(probe), "BOTH")
            validator.assert_called_once_with(probe)
            self.assertEqual(
                reads, ["validated", ("path",), ("path", "valid"),
                        ("lead",), ("lead", "valid")],
            )
            reads.clear()
            message["timingsMs"]["total"] = float("inf")
            with self.assertRaisesRegex(protocol.Invalid, "^NUMBER_INVALID$"):
                self.classify(probe)
            self.assertEqual(reads, [])

    def test_valid_metadata_plan_and_state(self):
        message = saved_assessment()
        message["producer"].update(sequence=2, epoch=fixtures.uid(9))
        message["timingsMs"].update(total=0.0, estimate=5.0)
        self.assert_token(message, "BOTH")
        message["plan"].update(valid=True, accelerationMps2=0.0, steeringRadians=[0.0])
        self.assert_token(message, "BOTH")
        for state in ("WARMING", "UNAVAILABLE", "INCOMPATIBLE"):
            with self.subTest(state=state):
                message = fixtures.assessment()
                message.update(state=state, reason="SYNTHETIC")
                self.assert_token(message, "NEITHER")

    def test_malformed_identity_profile_and_late_timing(self):
        cases = (
            ("INTEGER_INVALID", ("producer",), "sequence", 0),
            ("IDENTITY_INVALID", ("binding",), "sourceId", "bad-id"),
            ("DIGEST_INVALID", ("frames", 0), "sha256", "bad-digest"),
            ("INPUT_PROFILE_INCOMPATIBLE", ("input",), "modelProfile", "other"),
            ("INPUT_PROFILE_INCOMPATIBLE", ("input",), "preprocessingProfile", "other"),
            ("NUMBER_INVALID", ("timingsMs",), "total", float("inf")),
        )
        for code, location, field, invalid in cases:
            with self.subTest(location=location, field=field):
                message = saved_assessment()
                target = message
                for key in location:
                    target = target[key]
                target[field] = invalid
                self.assert_invalid(message, code)

    def test_numeric_overflow_propagates(self):
        message = saved_assessment()
        message["timingsMs"]["total"] = 10**400
        before = deepcopy(message)
        with self.assertRaises(OverflowError):
            self.classify(message)
        self.assertEqual(message, before)

    def test_closed_fields_and_strict_validity_booleans(self):
        for missing in ("path", "lead"):
            with self.subTest(missing=missing):
                message = saved_assessment()
                del message[missing]
                self.assert_invalid(message, "FIELDS_INVALID")
        self.assert_invalid(dict(saved_assessment(), extra=True), "FIELDS_INVALID")
        for estimate in ("path", "lead"):
            with self.subTest(estimate=estimate, missing="valid"):
                message = saved_assessment()
                del message[estimate]["valid"]
                self.assert_invalid(message, "FIELDS_INVALID")
            for invalid in (0, 1, None, "true", "false"):
                with self.subTest(estimate=estimate, invalid=invalid):
                    message = saved_assessment()
                    message[estimate]["valid"] = invalid
                    self.assert_invalid(message, "BOOLEAN_INVALID")

    def test_nullable_estimates(self):
        cases = (
            (True, False, "lead", "present", False),
            (True, True, "lead", "distanceMetres", 0.0),
            (False, True, "path", "points", [[1.0, 0.0]]),
        )
        for path_valid, lead_valid, estimate, field, invalid in cases:
            with self.subTest(lead_valid=lead_valid, estimate=estimate, field=field):
                message = saved_assessment(path_valid, lead_valid)
                message[estimate][field] = invalid
                self.assert_invalid(message, "INVALID_VALUE_NOT_NULL")

    def test_state_and_plan_consistency(self):
        for path_valid, lead_valid in ((True, False), (False, True)):
            with self.subTest(path_valid=path_valid, lead_valid=lead_valid):
                message = saved_assessment(path_valid, lead_valid)
                message["state"] = "WARMING"
                self.assert_invalid(message, "UNAVAILABLE_HAS_VALID_ESTIMATE")
                message["state"] = "AVAILABLE"
                message["plan"].update(
                    valid=True, accelerationMps2=0.0, steeringRadians=[0.0],
                )
                self.assert_invalid(message, "PLAN_INPUT_INVALID")

    def test_path_and_plan_count_boundaries(self):
        bounds = (
            ("path", "points", [1.0, 0.0], "PATH_LIMIT"),
            ("plan", "steeringRadians", 0.0, "PLAN_LIMIT"),
        )
        for estimate, field, entry, code in bounds:
            for count in (0, 1, 64, 65):
                with self.subTest(estimate=estimate, count=count):
                    message = saved_assessment()
                    message["plan"].update(
                        valid=True, accelerationMps2=0.0, steeringRadians=[0.0],
                    )
                    message[estimate][field] = [entry] * count
                    if count in (1, 64):
                        self.assert_token(message, "BOTH")
                    else:
                        self.assert_invalid(message, code)

    def test_timing_boundaries(self):
        for interval in (79_999_999, 80_000_000, 120_000_000, 120_000_001):
            with self.subTest(interval=interval):
                message = saved_assessment()
                first, second = message["frames"]
                stamp = first["simulationTimeNs"] + interval
                second.update(simulationTimeNs=stamp, sensorSimulationTimeNs=stamp)
                if interval in (80_000_000, 120_000_000):
                    self.assert_token(message, "BOTH")
                else:
                    self.assert_invalid(message, "PAIR_CADENCE_INVALID")
        for delta in (None, 0, 1, 1_000_000_000, 1_000_000_001):
            with self.subTest(delta=delta):
                message = saved_assessment()
                message["deltaSimulationNs"] = delta
                if delta in (None, 1, 1_000_000_000):
                    self.assert_token(message, "BOTH")
                else:
                    self.assert_invalid(message, "INTEGER_INVALID")

    def test_calls_after_interleaved_rejections(self):
        bad_timing = saved_assessment()
        bad_timing["timingsMs"]["total"] = float("inf")
        missing_field = saved_assessment()
        del missing_field["reason"]
        message = saved_assessment()
        self.assert_token(message, "BOTH")
        self.assert_invalid(bad_timing, "NUMBER_INVALID")
        self.assert_token(message, "BOTH")
        self.assert_invalid(missing_field, "FIELDS_INVALID")
        self.assert_token(message, "BOTH")

        controls = [(saved_assessment(path, lead), token) for path, lead, token in OUTCOMES]
        for message, expected in controls + controls[::-1]:
            with self.subTest(expected=expected):
                self.assert_invalid(bad_timing, "NUMBER_INVALID")
                self.assert_token(message, expected)
