# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Synthetic offline regression checks for the Assessment lead status."""

from copy import deepcopy
from importlib import import_module
from importlib.util import find_spec
from itertools import product
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import fixtures
from vision_common import protocol


MODULE = "vision_assessment.lead_status"
METRIC_BOUNDS = {
    "distanceMetres": (0, 150),
    "relativeSpeedMps": (-120, 120),
    "distanceStddevMetres": (0, 150),
}


def available(present=None, *, sequence=1):
    value = fixtures.assessment()
    value.update(state="AVAILABLE", reason="CURRENT", deltaSimulationNs=100000000)
    value["producer"]["sequence"] = sequence
    if present is not None:
        value["lead"].update(valid=True, present=present)
    if present:
        value["lead"].update(
            distanceMetres=30, relativeSpeedMps=-2, distanceStddevMetres=1
        )
    return value


def with_plan(present):
    value = available(present)
    value["path"].update(
        valid=True, points=[[1, 0]], crossTrackMetres=0,
        yawRadians=0, curvaturePerMetre=0,
    )
    value["plan"].update(valid=True, accelerationMps2=0, steeringRadians=[0])
    return value


def containers(value):
    if isinstance(value, (dict, list)):
        yield value
        children = value.values() if isinstance(value, dict) else value
        for child in children:
            yield from containers(child)


class TrackedLead(dict):
    def __init__(self, value):
        super().__init__(value)
        self.flag_reads = []

    def __getitem__(self, key):
        if key in ("valid", "present"):
            self.flag_reads.append(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self[key] if key in self else default


IMPORT_PROBE = """
import _thread
from importlib import import_module
import json
import os
import sys
import threading

valid, invalid = json.loads(sys.argv[1])
sys.path[:] = sys.argv[2:]
name = "vision_assessment.lead_status"
assert name not in sys.modules

attempts = []
importing = True
write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def deny(event):
    attempts.append(event)
    raise AssertionError("Unexpected operation: " + event)


def audit(event, args):
    if event == "open" or event.startswith("os."):
        if importing:
            caller = sys._getframe(1).f_code
            if caller.co_filename == "<frozen importlib._bootstrap_external>":
                if event == "open" and not args[2] & write_flags:
                    return
                if event == "os.listdir" and caller.co_name == "_fill_cache":
                    return
        deny(event)
    if event.startswith(("socket.", "subprocess.", "ctypes.", "fcntl.", "mmap.")):
        deny(event)


def start_thread(*args, **kwargs):
    deny("thread start")


threading.Thread.start = start_thread
_thread.start_new_thread = start_thread
sys.addaudithook(audit)
helper = import_module(name).lead_status
importing = False

from vision_common.protocol import Invalid

assert helper(valid) == "LEAD_PRESENT"
try:
    helper(invalid)
except Invalid as error:
    assert error.args == ("NUMBER_INVALID",)
else:
    raise AssertionError("Expected Invalid for bad timings")
assert not attempts, attempts
assert "vision_assessment.__main__" not in sys.modules
assert "vision_assessment.native" not in sys.modules
assert "vision_common.client" not in sys.modules
"""


class LeadStatusTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), MODULE)
        self.status = import_module(MODULE).lead_status

    def call_and_check_input(self, value):
        snapshot = deepcopy(value)
        original = list(containers(value))
        try:
            return self.status(value)
        finally:
            self.assertEqual(value, snapshot)
            current = list(containers(value))
            self.assertEqual(len(current), len(original))
            for actual, expected in zip(current, original):
                self.assertIs(actual, expected)

    def assert_rejected(self, value):
        with self.assertRaises(protocol.Invalid) as direct:
            protocol.assessment(value)
        with self.assertRaises(protocol.Invalid) as through_helper:
            self.call_and_check_input(value)
        self.assertIs(type(through_helper.exception), type(direct.exception))
        self.assertEqual(through_helper.exception.args, direct.exception.args)

    def test_mappings_and_repeated_interleaved_calls(self):
        cases = [
            (available(True, sequence=9), "LEAD_PRESENT"),
            (available(False, sequence=2), "CLEAR_ROAD"),
            (available(), "UNAVAILABLE"),
        ]
        for state, reason in (
            ("WARMING", "FIRST_INPUT"),
            ("UNAVAILABLE", "CONTEXT_UNAVAILABLE"),
            ("INCOMPATIBLE", "INPUT_PROFILE_INCOMPATIBLE"),
        ):
            value = fixtures.assessment()
            value.update(state=state, reason=reason)
            cases.append((value, "UNAVAILABLE"))

        for metrics in product(*METRIC_BOUNDS.values()):
            value = available(True)
            value["lead"].update(zip(METRIC_BOUNDS, metrics))
            cases.append((value, "LEAD_PRESENT"))

        cases.append((with_plan(True), "LEAD_PRESENT"))

        for attempt in range(3):
            for value, expected in cases:
                with self.subTest(attempt=attempt, state=value["state"], lead=value["lead"]):
                    self.assertEqual(self.call_and_check_input(value), expected)

    def test_invalid_metrics(self):
        for metric, (minimum, maximum) in METRIC_BOUNDS.items():
            for bad in (minimum - 0.01, maximum + 0.01, float("nan"),
                        float("inf"), -float("inf")):
                with self.subTest(metric=metric, bad=bad):
                    value = available(True)
                    value["lead"][metric] = bad
                    self.assert_rejected(value)

    def test_invalid_lead_flags_and_nullability(self):
        malformed = [
            (None, {"present": False}),
            (None, {"distanceMetres": 0}),
        ]
        for flag in (0, 1):
            malformed.extend([(True, {"valid": flag}), (True, {"present": flag})])
        for metric in METRIC_BOUNDS:
            malformed.append((False, {metric: 0}))
        for present, fields in malformed:
            with self.subTest(present=present, fields=fields):
                value = available(present)
                value["lead"].update(fields)
                self.assert_rejected(value)

    def test_non_lead_errors_and_inconsistent_estimates(self):
        mutations = (
            ("frames", lambda dto: dto.update(frames=[])),
            ("schema", lambda dto: dto.update(schemaVersion=2)),
            ("binding", lambda dto: dto["binding"].update(sourceId="invalid")),
            ("producer", lambda dto: dto["producer"].update(sequence=0)),
            ("input", lambda dto: dto["input"].update(modelProfile="unknown")),
            ("path", lambda dto: dto["path"].update(valid=True, points=[])),
            ("timings", lambda dto: dto["timingsMs"].update(total=-1)),
            ("plan without path", lambda dto: dto["plan"].update(
                valid=True, accelerationMps2=0, steeringRadians=[0]
            )),
            ("non-available with lead", lambda dto: dto.update(state="WARMING")),
        )
        for field, mutate in mutations:
            with self.subTest(field=field):
                value = available(True)
                mutate(value)
                self.assert_rejected(value)

        self.assert_rejected(with_plan(None))

    def test_validator_order_and_exception_identity(self):
        for present, expected in ((None, "UNAVAILABLE"), (False, "CLEAR_ROAD"),
                                  (True, "LEAD_PRESENT")):
            for failure in (False, True):
                with self.subTest(present=present, failure=failure):
                    value = available(present)
                    tracked = TrackedLead(value["lead"])
                    value["lead"] = tracked
                    error = protocol.Invalid("sentinel", "detail")

                    def validate(original):
                        self.assertIs(original, value)
                        self.assertEqual(tracked.flag_reads, [])
                        if failure:
                            raise error
                        return original

                    with patch.object(protocol, "assessment", side_effect=validate) as spy:
                        if failure:
                            with self.assertRaises(protocol.Invalid) as caught:
                                self.status(value)
                            self.assertIs(caught.exception, error)
                            self.assertEqual(caught.exception.args, ("sentinel", "detail"))
                            self.assertEqual(tracked.flag_reads, [])
                        else:
                            self.assertEqual(self.status(value), expected)
                            self.assertIn("valid", tracked.flag_reads)
                            if present is not None:
                                self.assertIn("present", tracked.flag_reads)
                        spy.assert_called_once()
                        self.assertIs(spy.call_args.args[0], value)

    def test_repeated_failures_and_immediate_recovery(self):
        bad_metric = available(True)
        bad_metric["lead"]["distanceMetres"] = -1
        bad_timing = available(True)
        bad_timing["timingsMs"]["total"] = -1
        self.assert_rejected(bad_metric)
        self.assert_rejected(bad_metric)
        self.assertEqual(self.call_and_check_input(available(True)), "LEAD_PRESENT")
        self.assert_rejected(bad_timing)
        self.assertEqual(self.call_and_check_input(available(False)), "CLEAR_ROAD")
        self.assertEqual(self.call_and_check_input(available()), "UNAVAILABLE")

    def test_offline_import_and_calls(self):
        valid = available(True)
        invalid = deepcopy(valid)
        invalid["timingsMs"]["total"] = -1
        result = subprocess.run(
            [sys.executable, "-E", "-B", "-c", IMPORT_PROBE,
             json.dumps([valid, invalid]), *sys.path],
            capture_output=True, timeout=15, check=False,
        )
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"")
