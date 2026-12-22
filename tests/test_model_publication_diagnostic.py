# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline contract checks for the saved Perception result diagnostic."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from importlib import import_module
from importlib.util import find_spec
from io import StringIO
from threading import Event
import unittest
from unittest.mock import Mock, patch

import fixtures
from vision_common import protocol


MODULE = "vision_perception.model_publication_diagnostic"
MIXED = (2, 0, 2, 3)


def result(class_ids=(), *, speed_available=True):
    value = fixtures.perception()
    rows = []
    for class_id in class_ids:
        probabilities = [0, 0, 0, 0]
        probabilities[class_id] = 0.75
        rows.append(dict(box=[0, 0, 1, 1], score=0.75, classId=class_id,
                         probabilities=probabilities))
    value["models"]["autospeed"] = dict(
        valid=speed_available, detections=rows if speed_available else None
    )
    return value


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "Diagnostic module is missing")
        stack = ExitStack()
        self.addCleanup(stack.close)
        stdout = stack.enter_context(redirect_stdout(StringIO()))
        stderr = stack.enter_context(redirect_stderr(StringIO()))
        self.addCleanup(lambda: self.assertEqual(stderr.getvalue(), ""))
        self.addCleanup(lambda: self.assertEqual(stdout.getvalue(), ""))

        # Resolve the pipeline's direct imports before patching the client.
        from vision_common import client
        from vision_perception import pipeline

        camera_pair, client_type = client.camera_pair, client.Client
        stack.callback(lambda: self.assertIs(pipeline.camera_pair, camera_pair))
        stack.callback(lambda: self.assertIs(pipeline.Client, client_type))

        for target in (
            "vision_common.client.camera_pair",
            "vision_common.client.Client.request",
            "vision_common.client.Client",
            "vision_perception.pipeline.camera_pair",
            "vision_perception.pipeline.Client",
            "vision_perception.pipeline.run_pipeline",
            "vision_perception.runtime.Runtime.run",
            "vision_perception.runtime.Runtime",
            "socket.socket",
            "socket.create_connection",
        ):
            guard = stack.enter_context(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)

        self.diagnose = import_module(MODULE).diagnose

    def assert_rejected(self, value, code):
        before = deepcopy(value)
        with self.assertRaises(protocol.Invalid) as raised:
            self.diagnose(value)
        self.assertEqual(str(raised.exception), code)
        self.assertEqual(value, before)

    def test_counts_and_availability(self):
        for class_ids, available, expected in (
            (MIXED, True, [1, 0, 2, 1]),
            ((), True, [0, 0, 0, 0]),
            ((), False, None),
            ((3,) * 128, True, [0, 0, 0, 128]),
        ):
            with self.subTest(rows=len(class_ids), available=available):
                value = result(class_ids, speed_available=available)
                before = deepcopy(value)
                actual = self.diagnose(value)
                if expected is None:
                    self.assertIsNone(actual)
                else:
                    self.assertIs(type(actual), list)
                    self.assertEqual(actual, expected)
                    self.assertTrue(all(type(count) is int for count in actual))
                self.assertEqual(value, before)

    def test_counts_declared_class_at_probability_tolerance(self):
        value = result((0,))
        value["models"]["autospeed"]["detections"][0].update(
            score=0, probabilities=[0, 1e-6, 0, 0]
        )
        self.assertEqual(self.diagnose(value), [1, 0, 0, 0])

    def test_detection_limit(self):
        value = result((3,) * 128)
        rows = value["models"]["autospeed"]["detections"]
        rows.append(deepcopy(rows[-1]))
        self.assert_rejected(value, "DETECTION_LIMIT")

    def test_rejects_malformed_fourth_row(self):
        for field, malformed, code in (
            ("classId", -1, "INTEGER_INVALID"),
            ("classId", 4, "INTEGER_INVALID"),
            ("classId", True, "INTEGER_INVALID"),
            ("box", [0, 0, 0, 1], "BOX_INVALID"),
            ("score", float("nan"), "NUMBER_INVALID"),
            ("score", 0.5, "CLASS_SCORE_MISMATCH"),
            ("probabilities", [0.75, 0, 0, 0], "CLASS_SCORE_MISMATCH"),
        ):
            with self.subTest(field=field, malformed=malformed):
                value = result(MIXED)
                value["models"]["autospeed"]["detections"][3][field] = malformed
                self.assert_rejected(value, code)

    def test_closed_root_and_autospeed_fields(self):
        for path, missing in (((), "kind"), (("models", "autospeed"), "detections")):
            for operation in ("remove", "extend"):
                with self.subTest(path=path, operation=operation):
                    value = result(MIXED)
                    target = value
                    for key in path:
                        target = target[key]
                    if operation == "remove":
                        del target[missing]
                    else:
                        target["extra"] = 0
                    self.assert_rejected(value, "FIELDS_INVALID")

    def test_rejects_schema_profiles_binding_cadence_and_producer(self):
        for path, malformed, code in (
            (("schemaVersion",), True, "SCHEMA_INVALID"),
            (("modelProfile",), "other", "MODEL_PROFILE_INCOMPATIBLE"),
            (("preprocessingProfile",), "other", "MODEL_PROFILE_INCOMPATIBLE"),
            (("binding", "cameraId"), "rear", "CAMERA_INVALID"),
            (("frames", 1, "frame"), fixtures.frame(1)["frame"], "PAIR_CADENCE_INVALID"),
            (("producer", "sequence"), 0, "INTEGER_INVALID"),
        ):
            self.check_field_rejection(result(MIXED), path, malformed, code)

    def test_rejects_other_models_and_timings_under_either_speed_flag(self):
        for available in (True, False):
            for path, malformed, code in (
                (("models", "autodrive", "distanceNormalized"), 1.1, "NUMBER_INVALID"),
                (("models", "autosteer", "xp"), [], "VECTOR_INVALID"),
                (("timingsMs", "total"), -1, "NUMBER_INVALID"),
            ):
                with self.subTest(available=available):
                    value = result(MIXED if available else (), speed_available=available)
                    self.check_field_rejection(value, path, malformed, code)

    def check_field_rejection(self, value, path, malformed, code):
        with self.subTest(path=path):
            target = value
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = malformed
            self.assert_rejected(value, code)

    def test_unavailable_autospeed_requires_null_detections(self):
        value = result(speed_available=False)
        value["models"]["autospeed"]["detections"] = []
        self.assert_rejected(value, "INVALID_VALUE_NOT_NULL")

    def test_repeat_after_rejection_returns_independent_list(self):
        value = result(MIXED)
        before = deepcopy(value)
        first = self.diagnose(value)
        malformed = result(MIXED)
        malformed["models"]["autospeed"]["detections"][-1]["classId"] = 4
        self.assert_rejected(malformed, "INTEGER_INVALID")
        second = self.diagnose(value)
        self.assertEqual(first, [1, 0, 2, 1])
        self.assertEqual(second, first)
        self.assertIsNot(second, first)
        self.assertEqual(value, before)

    def test_validates_entire_original_object_once(self):
        value = result(MIXED)
        with patch.object(protocol, "perception", wraps=protocol.perception) as validate:
            self.assertEqual(self.diagnose(value), [1, 0, 2, 1])
        validate.assert_called_once_with(value)
        self.assertIs(validate.call_args.args[0], value)

    def test_propagates_validator_exception_before_reading_input(self):
        value = object()
        error = protocol.Invalid("VALIDATOR_REJECTION")
        with patch.object(protocol, "perception", side_effect=error) as validate:
            with self.assertRaises(protocol.Invalid) as raised:
                self.diagnose(value)
        validate.assert_called_once_with(value)
        self.assertIs(raised.exception, error)


class PublicationParityTests(unittest.TestCase):
    def test_pipeline_publishes_the_original_full_perception_message(self):
        from vision_perception import pipeline

        expected = result(MIXED)
        stop = Event()
        calibration_view = fixtures.context()["calibration"]
        for field in ("rawToModel", "resizedToVehicle"):
            matrix = calibration_view[field]
            calibration_view[field] = [matrix, deepcopy(matrix)]
        view = dict(schemaVersion=1, kind="calibration", binding=expected["binding"],
                    frames=expected["frames"], calibration=calibration_view)
        jpegs = [b"first", b"second"]
        prepared = object()
        runtime = Mock()
        runtime.prepare_pair.return_value = prepared
        runtime.infer_prepared.return_value = expected["models"], expected["timingsMs"]
        capture = Mock(epoch=fixtures.uid(5))
        capture.request.side_effect = [{}, view, {}]
        publisher = Mock()
        pairs = iter(((expected["binding"], expected["frames"], jpegs), None))

        def next_pair():
            pair = next(pairs)
            if pair is None:
                stop.set()
            return pair

        wire = protocol.dumps(expected)
        with patch.object(pipeline, "Client", side_effect=[capture, publisher]), patch.object(
            pipeline, "camera_pair", side_effect=next_pair
        ), patch.object(pipeline, "uuid4", return_value=expected["producer"]["epoch"]):
            pipeline.run_pipeline(runtime, stop, expected["producer"]["serviceVersion"])

        runtime.prepare_pair.assert_called_once_with(jpegs, calibration_view["rawToModel"], 0)
        runtime.infer_prepared.assert_called_once_with(prepared)
        publisher.request.assert_called_once_with("publish", value=expected)
        actual = publisher.request.call_args.kwargs["value"]
        self.assertEqual(publisher.epoch, capture.epoch)
        self.assertEqual(protocol.dumps(actual), wire)
        self.assertEqual(protocol.perception(protocol.loads(wire)), expected)
