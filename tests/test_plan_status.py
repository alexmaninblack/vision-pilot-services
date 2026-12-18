# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
from contextlib import ExitStack
from copy import deepcopy
from importlib.util import find_spec
import unittest
from unittest.mock import Mock, patch

import fixtures
from vision_assessment.core import Assessment
from vision_common import protocol


class PlanStatusTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(
            find_spec("vision_assessment.plan_status"),
            "The offline Shadow Plan availability helper is missing",
        )
        from vision_assessment import plan_status

        self.status = plan_status.plan_status

    def assert_status(self, message, expected):
        before = deepcopy(message)
        try:
            self.assertEqual(self.status(message), expected)
        finally:
            self.assertEqual(message, before)

    def test_missing_dynamics_or_profile_preserves_estimates_and_recovers(self):
        estimate = {
            "lead": dict(valid=True, present=True, distanceMetres=20.0,
                         relativeSpeedMps=-1.0, distanceStddevMetres=0.5),
            "path": dict(valid=True, points=[[1.0, 0.0], [2.0, 0.1]],
                         crossTrackMetres=0.1, yawRadians=0.05, curvaturePerMetre=0.01),
            "plan": dict(valid=True, accelerationMps2=0.0, steeringRadians=[0.0]),
        }
        missing_inputs = (
            ("dynamics", "vehicleProfile"),
            ("vehicleProfile", "dynamics"),
        )
        for missing, present in missing_inputs:
            with self.subTest(missing=missing):
                algorithm = Mock()
                algorithm.update.return_value = deepcopy(estimate)
                core = Assessment(algorithm, epoch=fixtures.uid(5), clock=lambda: 1.0)
                core.process(fixtures.perception(), fixtures.context())
                reference = core.process(fixtures.perception(2, 3), fixtures.context(3))
                self.assertEqual(reference["state"], "AVAILABLE")
                self.assertEqual(reference["plan"], estimate["plan"])
                self.assert_status(reference, "PLAN_AVAILABLE")

                for sequence in (3, 4):
                    frame = sequence + 1
                    context = fixtures.context(frame)
                    context[missing] = dict.fromkeys(context[missing])
                    context[missing]["available"] = False
                    self.assertTrue(context[present]["available"])
                    message = core.process(fixtures.perception(sequence, frame), context)
                    self.assertEqual(message["state"], "AVAILABLE")
                    self.assertFalse(message["plan"]["valid"])
                    self.assertIsNone(message["plan"]["steeringRadians"])
                    self.assertIsNone(message["plan"]["accelerationMps2"])
                    for name in ("lead", "path"):
                        self.assertTrue(message[name]["valid"])
                        self.assertEqual(message[name], reference[name])
                    self.assert_status(message, "UNAVAILABLE")

                recovered = core.process(fixtures.perception(5, 6), fixtures.context(6))
                self.assertEqual(recovered["state"], "AVAILABLE")
                self.assertEqual(recovered["plan"], estimate["plan"])
                self.assert_status(recovered, "PLAN_AVAILABLE")

    def test_other_accepted_states_report_unavailable(self):
        for state in ("WARMING", "UNAVAILABLE", "INCOMPATIBLE"):
            with self.subTest(state=state):
                message = fixtures.assessment()
                message["state"] = state
                self.assert_status(message, "UNAVAILABLE")

    def test_whole_message_errors_and_precedence_match_validator(self):
        valid_plan = fixtures.assessment()
        valid_plan.update(state="AVAILABLE", reason="CURRENT")
        valid_plan["lead"].update(valid=True, present=False)
        valid_plan["path"].update(
            valid=True, points=[[1.0, 0.0]], crossTrackMetres=0.0,
            yawRadians=0.0, curvaturePerMetre=0.0,
        )
        valid_plan["plan"].update(valid=True, accelerationMps2=0.0, steeringRadians=[0.0])
        self.assert_status(valid_plan, "PLAN_AVAILABLE")

        faults = (
            ("plan flag", {"plan": dict(valid_plan["plan"], valid=1)}),
            ("timings after a valid plan", {"timingsMs": {}}),
            ("malformed plan before timings", {"plan": {}, "timingsMs": {}}),
            ("producer identity before plan", {
                "producer": dict(valid_plan["producer"], epoch="invalid"), "plan": {},
            }),
        )
        for case, changes in faults:
            with self.subTest(case=case):
                message = deepcopy(dict(valid_plan, **changes))
                before = deepcopy(message)
                with self.assertRaises(protocol.Invalid) as expected:
                    protocol.assessment(message)
                self.assertEqual(message, before)
                try:
                    with self.assertRaises(type(expected.exception)) as actual:
                        self.status(message)
                    self.assertIs(type(actual.exception), type(expected.exception))
                    self.assertEqual(str(actual.exception), str(expected.exception))
                finally:
                    self.assertEqual(message, before)

    def test_uses_validation_result_from_one_call_with_original_message(self):
        message = fixtures.assessment()
        with patch.object(protocol, "assessment", return_value={"plan": {"valid": True}}) as validate:
            self.assert_status(message, "PLAN_AVAILABLE")
        validate.assert_called_once_with(message)
        self.assertIs(validate.call_args.args[0], message)

        before = deepcopy(message)
        error = protocol.Invalid("VALIDATOR_ERROR")
        with patch.object(protocol, "assessment", side_effect=error) as validate:
            try:
                with self.assertRaises(protocol.Invalid) as raised:
                    self.status(message)
                self.assertIs(raised.exception, error)
            finally:
                self.assertEqual(message, before)
        validate.assert_called_once_with(message)
        self.assertIs(validate.call_args.args[0], message)

    def test_repeated_calls_have_no_io_or_logging(self):
        message = fixtures.assessment()
        targets = (
            "builtins.open", "io.open", "os.open", "socket.socket",
            "logging.Logger._log", "builtins.print",
        )
        with ExitStack() as stack:
            guards = [stack.enter_context(patch(target)) for target in targets]
            for _ in range(2):
                self.assert_status(message, "UNAVAILABLE")
        for guard in guards:
            guard.assert_not_called()


if __name__ == "__main__":
    unittest.main()
