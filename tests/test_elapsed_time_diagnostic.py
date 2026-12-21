# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Synthetic offline regression tests for saved Assessment recordings."""
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

import fixtures as f
from vision_assessment.core import Assessment
from vision_common import protocol


MODULE = "vision_assessment.elapsed_time_diagnostic"
SAMPLE = (None, 100000000, None, 300000000, 300000000, 100000000)


def record(delta, sequence=1, frame=2):
    value = f.assessment()
    value["deltaSimulationNs"] = delta
    value["producer"]["sequence"] = sequence
    value["input"]["sequence"] = sequence
    value["frames"] = [f.frame(frame - 1), f.frame(frame)]
    if delta is not None:
        value.update(state="UNAVAILABLE", reason="CONTEXT_UNAVAILABLE")
    return value


def lines(*intervals):
    return b"".join(
        protocol.dumps(record(delta, index, index + 1)) + b"\n"
        for index, delta in enumerate(intervals, 1)
    )


class ElapsedTimeDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "Diagnostic module is missing")
        self.module = import_module(MODULE)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "assessment.jsonl"

    def assert_summary(self, result, status, maximum=None, position=None):
        self.assertEqual(list(result), ["status", "max_delta_ns", "position"])
        self.assertEqual(result, dict(status=status, max_delta_ns=maximum, position=position))

    def assert_invalid(self, payload):
        self.path.write_bytes(lines(300000000, None) + payload)
        with self.assertRaises(protocol.Invalid) as raised:
            self.module.diagnose(self.path)
        self.assertEqual(str(raised.exception), "INVALID_RECORD 3")

    def test_maximum_and_ties(self):
        cases = (
            (SAMPLE, 300000000, 4),
            ((300000000, 100000000), 300000000, 1),
            ((100000000, 300000000), 300000000, 2),
            ((1, 1000000000), 1000000000, 2),
        )
        for intervals, maximum, position in cases:
            with self.subTest(intervals=intervals):
                raw = lines(*intervals)
                self.path.write_bytes(raw)
                self.assert_summary(self.module.diagnose(str(self.path)), "ok", maximum, position)
                self.assertEqual(self.path.read_bytes(), raw)

    def test_empty_and_all_null_after_success(self):
        self.path.write_bytes(lines(*SAMPLE))
        self.assert_summary(self.module.diagnose(self.path), "ok", 300000000, 4)
        for raw in (b"", b"\n \t\r\n\r", lines(None, None)):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assert_summary(self.module.diagnose(self.path), "no_intervals")

    def test_line_boundaries(self):
        valid = protocol.dumps(record(1))
        padded = valid.ljust(protocol.MAX_RESULT, b" ")
        blank = b"\t" * protocol.MAX_RESULT + b"\r\n"
        for ending in (b"\n", b"\r\n", b""):
            with self.subTest(ending=ending):
                self.path.write_bytes(blank + lines(None) + b" \t\r\r\n" + padded + ending)
                self.assert_summary(self.module.diagnose(self.path), "ok", 1, 2)

    def test_corruption_yields_no_summary(self):
        valid = protocol.dumps(record(100000000))
        cases = {
            "oversize blank": b" " * (protocol.MAX_RESULT + 1),
            "oversize nonblank": valid.ljust(protocol.MAX_RESULT + 1, b" "),
            "BOM": b"\xef\xbb\xbf" + valid,
            "NUL": valid + b"\x00",
            "invalid UTF-8": valid.replace(b"assessment", b"assess\xffment", 1),
            "truncated JSON": valid[:-1],
            "duplicate key": b'{"deltaSimulationNs":2,' + valid[1:],
        }
        for kind, raw in cases.items():
            with self.subTest(kind=kind):
                self.assert_invalid(raw + b"\r\n")
        self.assert_invalid(valid.ljust(protocol.MAX_RESULT, b" ") + b"\r")

    def test_identity_change_and_invalid_profiles(self):
        changes = (
            ("binding", "componentEpoch", f.uid(99)),
            ("binding", "sourceId", f.uid(99)),
            ("binding", "sourceEpoch", f.uid(99)),
            ("binding", "cameraId", "rear"),
            ("binding", "calibrationId", "other-calibration"),
            ("producer", "epoch", f.uid(99)),
            ("input", "epoch", f.uid(99)),
            ("input", "modelProfile", "other-model"),
            ("input", "preprocessingProfile", "other-preprocessing"),
        )
        for group, field, replacement in changes:
            with self.subTest(group=group, field=field):
                value = record(100000000)
                value[group][field] = replacement
                self.assert_invalid(protocol.dumps(value))

    def test_same_identity_reset(self):
        values = (record(100000000, 9, 19), record(None), record(300000000, 2, 5))
        self.path.write_bytes(b"\n".join(map(protocol.dumps, values)))
        self.assert_summary(self.module.diagnose(self.path), "ok", 300000000, 3)

    def test_invalid_intervals_and_dto(self):
        for delta in (0, -1, 1000000001, 1.0, True, "1"):
            with self.subTest(delta=delta):
                self.assert_invalid(protocol.dumps(record(delta)))
        missing = record(1)
        del missing["deltaSimulationNs"]
        self.assert_invalid(protocol.dumps(missing))
        bad_frame = record(1)
        bad_frame["frames"][0]["sha256"] = "invalid"
        self.assert_invalid(protocol.dumps(bad_frame))

    def test_parser_and_validator_errors(self):
        valid = protocol.dumps(record(1))
        loads = protocol.loads

        def fail_on_third(raw):
            if raw == valid:
                raise ValueError("parser failure")
            return loads(raw)

        with patch.object(protocol, "loads", side_effect=fail_on_third):
            self.assert_invalid(valid)
        overflow = record(1)
        overflow["timingsMs"]["total"] = 10**400
        self.assert_invalid(protocol.dumps(overflow))

    def test_repair_is_repeatable(self):
        raw = lines(*SAMPLE)
        self.path.write_bytes(raw + b"{")
        with self.assertRaisesRegex(protocol.Invalid, r"\AINVALID_RECORD 7\Z"):
            self.module.diagnose(self.path)
        self.path.write_bytes(raw)
        for _ in range(2):
            self.assert_summary(self.module.diagnose(self.path), "ok", 300000000, 4)

    def test_io_errors_and_read_bounds(self):
        for stage in ("open", "read", "close"):
            with self.subTest(stage=stage):
                error = OSError(stage)
                stream = Mock()
                final_read = error if stage == "read" else b""
                stream.readline.side_effect = [lines(300000000), final_read]
                handle = MagicMock()
                handle.__enter__.return_value = stream
                if stage == "close":
                    handle.__exit__.side_effect = error
                with patch.object(self.module, "open", return_value=handle, create=True) as opener:
                    if stage == "open":
                        opener.side_effect = error
                    with self.assertRaises(OSError) as raised:
                        self.module.diagnose(self.path)
                    self.assertIs(raised.exception, error)
                    opener.assert_called_once_with(self.path, "rb")
                    if stage != "open":
                        self.assertEqual(
                            [call.args for call in stream.readline.call_args_list],
                            [(65538,), (65538,)],
                        )

    def test_service_wire_output(self):
        def service_output():
            core = Assessment(Mock(), epoch=f.uid(5), clock=lambda: 1.0)
            first = core.process(f.perception(), None)
            second = core.process(f.perception(2, 5), None)
            return b"\n".join(map(protocol.dumps, (first, second)))

        raw = service_output()
        self.path.write_bytes(raw)
        self.assert_summary(self.module.diagnose(self.path), "ok", 300000000, 2)
        self.assertEqual(service_output(), raw)
