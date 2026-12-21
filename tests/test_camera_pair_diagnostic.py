# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline regression checks for the saved Perception camera pair diagnostic."""

import builtins
from contextlib import ExitStack
from copy import deepcopy
from importlib import import_module
from importlib.util import find_spec, resolve_name
import io
import os
import socket
import unittest
from unittest.mock import patch

import fixtures
from vision_common import protocol as p


MODULE = "vision_perception.camera_pair_diagnostic"
FORBIDDEN_IMPORTS = {
    "vision_perception.__main__", "vision_perception.runtime",
    "vision_perception.preprocessing", "vision_perception.outputs",
    "vision_common.client", "vision_common.temporal",
    "cv2", "numpy", "onnxruntime", "carla",
}
MS = 1_000_000
MAX_INT = 2**63 - 1
EXPECTED = {"frame": 42, "offsetNs": 5 * MS}


def result(offsets=(2 * MS, -5 * MS), *, start=4100 * MS, cadence=100 * MS,
           frame_ids=(41, 42)):
    value = fixtures.perception(current=42)
    for position, (frame, frame_id, offset) in enumerate(
        zip(value["frames"], frame_ids, offsets)
    ):
        stamp = start + position * cadence
        frame.update(frame=frame_id, simulationTimeNs=stamp,
                     sensorSimulationTimeNs=stamp + offset)
    return value


class CameraPairDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "offline diagnostic module is missing")
        real_import = builtins.__import__

        def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
            if level:
                absolute = resolve_name("." * level + name, globals["__package__"])
            else:
                absolute = name
            requested = [absolute]
            requested.extend(f"{absolute}.{item}" for item in (fromlist or ()))
            for module in requested:
                self.assertFalse(
                    any(module == root or module.startswith(root + ".")
                        for root in FORBIDDEN_IMPORTS),
                    f"unexpected live dependency {module}",
                )
            return real_import(name, globals, locals, fromlist, level)

        guards = ExitStack()
        self.addCleanup(guards.close)
        for owner, name in (
            (socket, "socket"), (socket, "create_connection"), (socket, "getaddrinfo"),
            (builtins, "open"), (io, "open"), (os, "open"),
        ):
            guards.enter_context(patch.object(
                owner, name, side_effect=AssertionError(f"offline I/O attempted via {name}")
            ))
        guards.enter_context(patch.object(builtins, "__import__", guarded_import))
        self.diagnostic = import_module(MODULE)

    def assert_answer(self, value, frame, offset):
        snapshot = deepcopy(value)
        answer = self.diagnostic.diagnose(value)
        self.assertEqual(answer, {"frame": frame, "offsetNs": offset})
        self.assertIs(type(answer["frame"]), int)
        self.assertIs(type(answer["offsetNs"]), int)
        self.assertEqual(value, snapshot)
        return answer

    def assert_rejection_and_recovery(self, value, error_type, code=None):
        snapshot = deepcopy(value)
        with self.assertRaises(error_type) as baseline_error:
            p.perception(value)
        with self.assertRaises(error_type) as actual_error:
            self.diagnostic.diagnose(value)
        self.assertIs(type(actual_error.exception), type(baseline_error.exception))
        self.assertEqual(actual_error.exception.args, baseline_error.exception.args)
        if code:
            self.assertEqual(str(actual_error.exception), code)
        self.assertEqual(value, snapshot)
        valid = result()
        for _ in range(2):
            self.assert_answer(valid, 42, 5 * MS)

    def test_winner_sign_and_ties(self):
        cases = (
            ((2, -5), (41, 42), 42, 5),
            ((7, 2), (41, 42), 41, 7),
            ((-7, -2), (41, 42), 41, 7),
            ((2, 7), (41, 57), 57, 7),
            ((-2, -7), (41, 57), 57, 7),
            ((5, -5), (41, 42), 41, 5),
            ((-5, 5), (41, 42), 41, 5),
            ((0, 0), (41, 42), 41, 0),
        )
        for (first, second), ids, winner, offset in cases:
            with self.subTest(offsets=(first, second), frames=ids):
                self.assert_answer(result((first * MS, second * MS), frame_ids=ids),
                                   winner, offset * MS)

    def test_exact_nanoseconds_above_float_precision(self):
        for offsets, winner in (((1, 2), 42), ((-2, -1), 41)):
            with self.subTest(offsets=offsets):
                self.assert_answer(result(offsets, start=2**53 + 1), winner, 2)

    def test_inclusive_integer_mismatch_and_cadence_bounds(self):
        for start in (0, MAX_INT - 100 * MS):
            with self.subTest(start=start):
                value = result((0, 0), start=start, frame_ids=(0, MAX_INT))
                self.assert_answer(value, 0, 0)
        for cadence in (80 * MS, 120 * MS):
            with self.subTest(cadence=cadence):
                self.assert_answer(result((0, 0), cadence=cadence), 41, 0)
        for offset in (-75 * MS, 75 * MS):
            with self.subTest(offset=offset):
                self.assert_answer(result((offset, offset)), 41, 75 * MS)

    def test_nullable_outputs_remain_valid(self):
        for name in result()["models"]:
            with self.subTest(model=name):
                value = result()
                models = value["models"]
                models[name] = dict.fromkeys(models[name])
                models[name]["valid"] = False
                self.assert_answer(value, 42, 5 * MS)

    def test_invalid_pair_shape(self):
        value = result()
        del value["frames"]
        self.assert_rejection_and_recovery(value, p.Invalid, "FIELDS_INVALID")
        first, second = result()["frames"]
        for pair in ([], [first], [first, second, second], (first, second)):
            with self.subTest(pair=pair):
                value = result()
                value["frames"] = pair
                self.assert_rejection_and_recovery(value, p.Invalid, "PAIR_INVALID")

    def test_invalid_fields_in_either_frame(self):
        for index in (0, 1):
            value = result()
            del value["frames"][index]["sha256"]
            self.assert_rejection_and_recovery(value, p.Invalid, "FIELDS_INVALID")
            value = result()
            value["frames"][index]["sha256"] = "A" * 64
            self.assert_rejection_and_recovery(value, p.Invalid, "DIGEST_INVALID")
            for key in ("frame", "simulationTimeNs", "sensorSimulationTimeNs"):
                for bad in (True, 1.0, -1, MAX_INT + 1):
                    with self.subTest(index=index, field=key, bad=bad):
                        value = result()
                        value["frames"][index][key] = bad
                        self.assert_rejection_and_recovery(value, p.Invalid, "INTEGER_INVALID")

    def test_invalid_order_and_cadence(self):
        for changes in (dict(frame_ids=(41, 41)), dict(frame_ids=(42, 41)),
                        dict(cadence=79 * MS), dict(cadence=121 * MS)):
            with self.subTest(**changes):
                self.assert_rejection_and_recovery(
                    result(**changes), p.Invalid, "PAIR_CADENCE_INVALID"
                )
        for offsets in ((50 * MS, -50 * MS), (51 * MS, -50 * MS)):
            with self.subTest(offsets=offsets):
                self.assert_rejection_and_recovery(
                    result(offsets), p.Invalid, "SENSOR_TIME_REGRESSION"
                )

    def test_mismatch_just_outside_bound_in_either_frame(self):
        for index in (0, 1):
            for mismatch in (-75 * MS - 1, 75 * MS + 1):
                with self.subTest(index=index, mismatch=mismatch):
                    offsets = [0, 0]
                    offsets[index] = mismatch
                    self.assert_rejection_and_recovery(
                        result(offsets), p.Invalid, "SENSOR_WORLD_MISMATCH"
                    )

    def test_invalid_fields_outside_the_pair(self):
        cases = (
            (("kind",), "context", "SCHEMA_INVALID"),
            (("schemaVersion",), True, "SCHEMA_INVALID"),
            (("binding", "sourceId"), "foreign", "IDENTITY_INVALID"),
            (("binding", "cameraId"), "rear", "CAMERA_INVALID"),
            (("producer", "sequence"), 0, "INTEGER_INVALID"),
            (("producer", "serviceVersion"), "dev", "VERSION_INVALID"),
            (("modelProfile",), "unknown", "MODEL_PROFILE_INCOMPATIBLE"),
            (("preprocessingProfile",), "unknown", "MODEL_PROFILE_INCOMPATIBLE"),
            (("models", "autosteer", "xp"), [0] * 63, "VECTOR_INVALID"),
            (("models", "autodrive", "curvatureRaw"), float("inf"), "NUMBER_INVALID"),
            (("timingsMs", "total"), float("inf"), "NUMBER_INVALID"),
            (("extra",), 0, "FIELDS_INVALID"),
            (("models", "autospeed", "detections"),
             [dict(box=[0, 0, 1, 1], score=.9, classId=0,
                   probabilities=[.1, .9, .2, .1])], "CLASS_SCORE_MISMATCH"),
        )
        for path, bad, code in cases:
            with self.subTest(path=path):
                value = result()
                field_owner = value
                for key in path[:-1]:
                    field_owner = field_owner[key]
                field_owner[path[-1]] = bad
                self.assert_rejection_and_recovery(value, p.Invalid, code)

    def test_validator_overflow_propagates_and_next_calls_recover(self):
        value = result()
        value["models"]["autodrive"]["curvatureRaw"] = 10**400
        self.assert_rejection_and_recovery(value, OverflowError)

    def test_repeated_answers_are_fresh(self):
        value = result()
        answers = [self.assert_answer(value, 42, 5 * MS) for _ in range(3)]
        self.assertEqual(len({id(answer) for answer in answers}), 3)
        answers[0]["frame"] = 0
        self.assertEqual(answers[1:], [EXPECTED, EXPECTED])

    def test_message_round_trip(self):
        value = result()
        wire = p.dumps(value)
        decoded = p.loads(wire)
        self.assertEqual(p.validate(decoded), value)
        self.assert_answer(decoded, 42, 5 * MS)
        self.assertEqual(p.dumps(decoded), wire)


if __name__ == "__main__":
    unittest.main()
