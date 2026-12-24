# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Exercise the saved Assessment diagnostic with synthetic records offline."""

from contextlib import ExitStack
from importlib.util import find_spec
import json
import unittest
from unittest.mock import Mock, patch

import fixtures
from vision_common import protocol


def result(state="UNAVAILABLE", reason="CONTEXT_UNAVAILABLE"):
    value = fixtures.assessment()
    value.update(state=state, reason=reason)
    return value


class CaptureContextDiagnosticTests(unittest.TestCase):
    def setUp(self):
        module = "vision_assessment.capture_context_diagnostic"
        self.assertIsNotNone(find_spec(module), f"Missing diagnostic module: {module}")
        from vision_assessment.capture_context_diagnostic import diagnose

        self.diagnose = diagnose

    def assert_rejection(self, payload, code):
        with self.assertRaises(protocol.Invalid) as caught:
            self.diagnose(payload)
        self.assertIs(type(caught.exception), protocol.Invalid)
        self.assertEqual(str(caught.exception), code)

    def test_state_and_reason_pairs(self):
        cases = (
            ("UNAVAILABLE", "CONTEXT_UNAVAILABLE", True),
            ("UNAVAILABLE", "CALIBRATION_UNAVAILABLE", False),
            ("UNAVAILABLE", "PERCEPTION_INVALID", False),
            ("UNAVAILABLE", "ALGORITHM_INVALID", False),
            ("AVAILABLE", "CURRENT", False),
            ("WARMING", "INPUT_RECOVERED", False),
            ("WARMING", "CONTEXT_UNAVAILABLE", False),
            ("INCOMPATIBLE", "CONTEXT_UNAVAILABLE", False),
        )
        for state, reason, expected in cases:
            payload = protocol.dumps(result(state, reason))
            for attempt in range(2):
                with self.subTest(state=state, reason=reason, attempt=attempt):
                    self.assertIs(self.diagnose(payload), expected)

    def test_matching_record_still_requires_full_validation(self):
        cases = (
            ("foreign source", lambda v: v["binding"].update(sourceId="foreign"), "IDENTITY_INVALID"),
            ("bad digest", lambda v: v["frames"][0].update(sha256="bad"), "DIGEST_INVALID"),
            ("empty frames", lambda v: v.update(frames=[]), "PAIR_INVALID"),
            ("Boolean sequence", lambda v: v["producer"].update(sequence=True), "INTEGER_INVALID"),
            ("model profile", lambda v: v["input"].update(modelProfile="other"), "INPUT_PROFILE_INCOMPATIBLE"),
            ("preprocessing profile", lambda v: v["input"].update(preprocessingProfile="other"), "INPUT_PROFILE_INCOMPATIBLE"),
            ("invalid lead", lambda v: v["lead"].update(distanceMetres=0), "INVALID_VALUE_NOT_NULL"),
            ("invalid path", lambda v: v["path"].update(points=0), "INVALID_VALUE_NOT_NULL"),
            ("invalid plan", lambda v: v["plan"].update(accelerationMps2=0), "INVALID_VALUE_NOT_NULL"),
            ("timing out of range", lambda v: v["timingsMs"].update(total=60_001), "NUMBER_INVALID"),
            ("401-digit timing", lambda v: v["timingsMs"].update(total=10**400), "RECORD_NUMBER_INVALID"),
            ("missing field", lambda v: v.pop("timingsMs"), "FIELDS_INVALID"),
            ("extra field", lambda v: v.update(extra=True), "FIELDS_INVALID"),
        )
        for label, corrupt, code in cases:
            value = result()
            corrupt(value)
            payload = protocol.dumps(value)
            for attempt in range(2):
                with self.subTest(case=label, attempt=attempt):
                    self.assert_rejection(payload, code)

    def test_invalid_json_and_nonfinite_constants(self):
        raw = protocol.dumps(result())
        cases = [
            ("truncated", raw[:-1], "JSON_INVALID"),
            ("invalid encoding", b"\xff", "JSON_INVALID"),
            ("two documents", raw + raw, "JSON_INVALID"),
            ("duplicate reason", raw[:-1] + b',"reason":"CONTEXT_UNAVAILABLE"}', "DUPLICATE_FIELD"),
        ]
        for number in (float("nan"), float("inf"), float("-inf")):
            value = result()
            value["timingsMs"]["total"] = number
            cases.append((str(number), json.dumps(value).encode(), "NONFINITE_NUMBER"))
        for label, payload, code in cases:
            for attempt in range(2):
                with self.subTest(case=label, attempt=attempt):
                    self.assert_rejection(payload, code)

    def test_cadence_boundaries(self):
        for cadence, code in (
            (79_999_999, "PAIR_CADENCE_INVALID"),
            (80_000_000, None),
            (120_000_000, None),
            (120_000_001, "PAIR_CADENCE_INVALID"),
        ):
            value = result()
            first, second = value["frames"]
            stamp = first["simulationTimeNs"] + cadence
            second.update(simulationTimeNs=stamp, sensorSimulationTimeNs=stamp)
            payload = protocol.dumps(value)
            for attempt in range(2):
                with self.subTest(cadence=cadence, attempt=attempt):
                    if code is None:
                        self.assertIs(self.diagnose(payload), True)
                    else:
                        self.assert_rejection(payload, code)

    def test_delta_boundaries(self):
        for delta, code in (
            (None, None),
            (0, "INTEGER_INVALID"),
            (1, None),
            (1_000_000_000, None),
            (1_000_000_001, "INTEGER_INVALID"),
        ):
            value = result()
            value["deltaSimulationNs"] = delta
            payload = protocol.dumps(value)
            for attempt in range(2):
                with self.subTest(delta=delta, attempt=attempt):
                    if code is None:
                        self.assertIs(self.diagnose(payload), True)
                    else:
                        self.assert_rejection(payload, code)

    def test_byte_boundary_and_input_type(self):
        raw = protocol.dumps(result())
        maximum = raw.ljust(65_536)
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                self.assertIs(self.diagnose(maximum), True)
            for label, payload in (
                ("empty", b""),
                ("65,537 bytes", maximum + b" "),
                ("text", raw.decode()),
                ("bytearray", bytearray(raw)),
            ):
                with self.subTest(case=label, attempt=attempt):
                    self.assert_rejection(payload, "MESSAGE_LIMIT")

    def test_supported_json_encodings(self):
        document = json.dumps(result())
        for encoding in ("utf-8-sig", "utf-16", "utf-32"):
            payload = document.encode(encoding)
            for attempt in range(2):
                with self.subTest(encoding=encoding, attempt=attempt):
                    self.assertIs(self.diagnose(payload), True)

    def test_invalid_exception_is_propagated_unchanged(self):
        raw = protocol.dumps(result())
        for entry_point in ("loads", "assessment"):
            error = protocol.Invalid("ORIGINAL_ERROR")
            with patch.object(protocol, entry_point, side_effect=error):
                for attempt in range(2):
                    with self.subTest(entry_point=entry_point, attempt=attempt):
                        with self.assertRaises(protocol.Invalid) as caught:
                            self.diagnose(raw)
                        self.assertIs(caught.exception, error)

    def test_residual_value_error_uses_record_number_code(self):
        raw = protocol.dumps(result())
        with patch.object(protocol, "loads", side_effect=ValueError("integer conversion")):
            for attempt in range(2):
                with self.subTest(attempt=attempt):
                    self.assert_rejection(raw, "RECORD_NUMBER_INVALID")

    def test_retry_has_no_io_or_retained_state(self):
        value = result()
        corrected = protocol.dumps(value)
        value["frames"][0]["sha256"] = "bad"
        rejected = protocol.dumps(value)
        unexpected_io = Mock(side_effect=AssertionError("Diagnostic attempted I/O"))
        with ExitStack() as stack:
            for target in (
                "builtins.open", "io.open", "os.open", "socket.socket",
                "time.time", "time.monotonic",
            ):
                stack.enter_context(patch(target, new=unexpected_io))
            for attempt in range(2):
                with self.subTest(attempt=attempt):
                    self.assert_rejection(rejected, "DIGEST_INVALID")
                    self.assertIs(self.diagnose(corrected), True)
                    self.assert_rejection(rejected, "DIGEST_INVALID")
        unexpected_io.assert_not_called()


if __name__ == "__main__":
    unittest.main()
