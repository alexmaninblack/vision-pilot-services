# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline contract checks for the Assessment path availability diagnostic."""

import builtins
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
import ctypes
from importlib import import_module
from importlib.util import find_spec, module_from_spec
import io
import math
import os
import socket
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

import fixtures
from vision_common import protocol


MODULE = "vision_assessment.path_status"


def message_with_path(count=1, yaw=0.0):
    message = fixtures.assessment()
    message.update(state="AVAILABLE", reason="CURRENT", deltaSimulationNs=100000000)
    message["path"].update(
        valid=True,
        points=[[float(index), 0.0] for index in range(count)],
        crossTrackMetres=0.0,
        yawRadians=yaw,
        curvaturePerMetre=0.0,
    )
    return message


def container_layout(value):
    if isinstance(value, dict):
        yield value, tuple(value)
        for child in value.values():
            yield from container_layout(child)
    elif isinstance(value, list):
        yield value, None
        for child in value:
            yield from container_layout(child)


class PathStatusTests(unittest.TestCase):
    def setUp(self):
        self.spec = find_spec(MODULE)
        self.assertIsNotNone(self.spec, "Path status helper is missing")

    def check_call(self, message, *, status=None, error=None):
        path_status = import_module(MODULE).path_status
        original = deepcopy(message)
        layout = list(container_layout(message))
        validate = protocol.assessment
        failures = []

        def observe(value):
            try:
                return validate(value)
            except protocol.Invalid as invalid:
                failures.append((invalid, type(invalid), invalid.args, str(invalid)))
                raise

        with patch.object(protocol, "assessment", side_effect=observe) as validator:
            if error is None:
                self.assertEqual(path_status(message), status)
            else:
                with self.assertRaises(protocol.Invalid) as raised:
                    path_status(message)
                self.assertEqual(len(failures), 1)
                original_error, error_type, args, text = failures[0]
                self.assertIs(raised.exception, original_error)
                self.assertIs(type(raised.exception), error_type)
                self.assertEqual(raised.exception.args, args)
                self.assertEqual(str(raised.exception), text)
                self.assertEqual(text, error)

        validator.assert_called_once()
        self.assertEqual(validator.call_args.kwargs, {})
        self.assertEqual(len(validator.call_args.args), 1)
        self.assertIs(validator.call_args.args[0], message)
        self.assertEqual(message, original)
        final_layout = list(container_layout(message))
        self.assertEqual(len(final_layout), len(layout))
        for (before, keys), (after, final_keys) in zip(layout, final_layout):
            self.assertIs(after, before)
            self.assertEqual(final_keys, keys)

    def test_available_at_point_and_yaw_limits(self):
        for count, yaw in ((1, -math.pi), (64, math.pi)):
            with self.subTest(count=count, yaw=yaw):
                self.check_call(message_with_path(count, yaw), status="PATH_AVAILABLE")

    def test_unavailable_path_in_all_states(self):
        for state in ("WARMING", "AVAILABLE", "UNAVAILABLE", "INCOMPATIBLE"):
            with self.subTest(state=state):
                message = fixtures.assessment()
                message["state"] = state
                self.check_call(message, status="UNAVAILABLE")

    def test_malformed_paths(self):
        cases = (
            ("zero points", {"points": []}, "PATH_LIMIT"),
            ("65 points", {"points": [[0.0, 0.0]] * 65}, "PATH_LIMIT"),
            ("nonfinite", {"points": [[0.0, math.inf]]}, "NUMBER_INVALID"),
            ("nonboolean", {"valid": 1}, "BOOLEAN_INVALID"),
            ("low yaw", {"yawRadians": -math.pi - 0.1}, "NUMBER_INVALID"),
            ("high yaw", {"yawRadians": math.pi + 0.1}, "NUMBER_INVALID"),
        )
        for name, changes, error in cases:
            with self.subTest(case=name):
                message = message_with_path()
                message["path"].update(changes)
                self.check_call(message, error=error)

    def test_path_object_and_null_estimates(self):
        message = message_with_path()
        message["path"] = fixtures.assessment()["path"]
        message["path"]["points"] = [[0.0, 0.0]]
        self.check_call(message, error="INVALID_VALUE_NOT_NULL")
        message["path"] = None
        self.check_call(message, error="FIELDS_INVALID")

    def test_invalid_non_path_fields(self):
        cases = (
            ("schema", lambda m: m.update(schemaVersion=2), "SCHEMA_INVALID"),
            ("kind", lambda m: m.update(kind="context"), "SCHEMA_INVALID"),
            ("missing field", lambda m: m.pop("reason"), "FIELDS_INVALID"),
            ("binding", lambda m: m["binding"].update(sourceId="invalid"), "IDENTITY_INVALID"),
            ("frames", lambda m: m.update(frames=[]), "PAIR_INVALID"),
            ("producer", lambda m: m["producer"].update(sequence=True), "INTEGER_INVALID"),
            ("profile", lambda m: m["input"].update(modelProfile="other"), "INPUT_PROFILE_INCOMPATIBLE"),
            ("lead", lambda m: m["lead"].update(present=False), "INVALID_VALUE_NOT_NULL"),
            ("plan", lambda m: m["plan"].update(accelerationMps2=0.0), "INVALID_VALUE_NOT_NULL"),
            ("timings", lambda m: m["timingsMs"].update(total=-1.0), "NUMBER_INVALID"),
        )
        for name, invalidate, error in cases:
            with self.subTest(case=name):
                message = message_with_path()
                invalidate(message)
                self.check_call(message, error=error)

    def test_other_states_reject_a_valid_path(self):
        for state in ("WARMING", "UNAVAILABLE", "INCOMPATIBLE"):
            with self.subTest(state=state):
                message = message_with_path()
                message["state"] = state
                self.check_call(message, error="UNAVAILABLE_HAS_VALID_ESTIMATE")

    def test_validation_precedes_message_access(self):
        path_status = import_module(MODULE).path_status
        message = MagicMock(spec=dict)
        failure = protocol.Invalid("SYNTHETIC_EARLY_FAILURE")
        with patch.object(protocol, "assessment", side_effect=failure) as validator:
            with self.assertRaises(protocol.Invalid) as raised:
                path_status(message)
        validator.assert_called_once_with(message)
        self.assertIs(validator.call_args.args[0], message)
        self.assertIs(raised.exception, failure)
        self.assertEqual(message.mock_calls, [])

    def test_first_valid_call_recovers_after_repeated_errors(self):
        bad_path = message_with_path()
        bad_path["path"]["points"] = []
        bad_timing = message_with_path()
        bad_timing["timingsMs"]["total"] = -1.0
        cases = (
            (bad_path, "PATH_LIMIT", message_with_path(), "PATH_AVAILABLE"),
            (bad_timing, "NUMBER_INVALID", fixtures.assessment(), "UNAVAILABLE"),
        )
        for broken, error, repaired, status in cases:
            with self.subTest(error=error):
                for _ in range(2):
                    self.check_call(broken, error=error)
                self.check_call(repaired, status=status)

    def test_repeated_calls_follow_current_input(self):
        module = import_module(MODULE)
        initial_globals = vars(module).copy()
        initial_attributes = vars(module.path_status).copy()
        message = message_with_path()
        for _ in range(3):
            self.check_call(message, status="PATH_AVAILABLE")
        unavailable = fixtures.assessment()
        for current, status in (
            (message, "PATH_AVAILABLE"),
            (unavailable, "UNAVAILABLE"),
            (message, "PATH_AVAILABLE"),
        ):
            self.check_call(current, status=status)
        path = message["path"]
        original_path = path.copy()
        path.update(unavailable["path"])
        self.check_call(message, status="UNAVAILABLE")
        path.update(original_path)
        self.check_call(message, status="PATH_AVAILABLE")
        self.assertEqual(vars(module), initial_globals)
        self.assertEqual(vars(module.path_status), initial_attributes)

    def test_load_and_calls_have_no_side_effects(self):
        available, unavailable = message_with_path(), fixtures.assessment()
        bad_path, bad_timing = message_with_path(), message_with_path()
        bad_path["path"]["points"] = []
        bad_timing["timingsMs"]["total"] = -1.0
        boundaries = (
            (builtins, "open"),
            (io, "open"),
            (os, "open"),
            (os, "write"),
            (os, "system"),
            (socket, "socket"),
            (socket, "create_connection"),
            (subprocess, "Popen"),
            (ctypes, "CDLL"),
            (ctypes.cdll, "LoadLibrary"),
        )
        service_modules = (
            "vision_assessment.__main__",
            "vision_assessment.core",
            "vision_assessment.native",
            "vision_common.client",
        )
        module = module_from_spec(self.spec)
        stdout, stderr = io.StringIO(), io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, dict.fromkeys(service_modules)))
            stack.enter_context(redirect_stdout(stdout))
            stack.enter_context(redirect_stderr(stderr))
            blocked = []
            for owner, name in boundaries:
                guard = patch.object(owner, name, side_effect=AssertionError(name))
                blocked.append(stack.enter_context(guard))
            self.spec.loader.exec_module(module)
            self.assertEqual(module.path_status(available), "PATH_AVAILABLE")
            self.assertEqual(module.path_status(unavailable), "UNAVAILABLE")
            for message in (bad_path, bad_timing):
                with self.assertRaises(protocol.Invalid):
                    module.path_status(message)
        for operation in blocked:
            operation.assert_not_called()
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
