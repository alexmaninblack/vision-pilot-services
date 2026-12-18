# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline regression checks for the Assessment recovery diagnostic."""

from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import mock_open, patch

import fixtures as f
from vision_common import protocol as p


def message(state, reason, sequence=1):
    record = f.assessment()
    record.update(state=state, reason=reason)
    record["producer"]["sequence"] = sequence
    return record


class TrackingRecoveryDiagnosticTests(unittest.TestCase):
    def setUp(self):
        module = "vision_assessment.tracking_recovery_diagnostic"
        self.assertIsNotNone(find_spec(module), "Missing offline diagnostic")
        from vision_assessment import tracking_recovery_diagnostic

        self.diagnose = tracking_recovery_diagnostic.diagnose
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "assessment.jsonl"
        self.gap = p.dumps(message("WARMING", "CAPTURE_GAP", 30))
        self.unavailable = p.dumps(message("UNAVAILABLE", "CONTEXT_UNAVAILABLE", 21))
        self.warming = p.dumps(message("WARMING", "INPUT_RECOVERED", 22))
        available = message("AVAILABLE", "CURRENT", 9)
        available["input"]["epoch"] = f.uid(44)
        self.available = p.dumps(available)

    def assert_report(self, status, position):
        expected = {"status": status, "recovery_position": position}
        self.assertEqual(self.diagnose(self.path), expected)

    def test_recovery_truncation_append_and_repeat(self):
        truncated = b"\n".join((self.gap, self.unavailable, self.warming, b""))
        complete = truncated + self.available + b"\n"
        self.path.write_bytes(complete)
        with patch("builtins.open", wraps=open) as opener:
            self.assert_report("recovered", 4)
        opener.assert_called_once_with(self.path, "rb")
        self.assert_report("recovered", 4)

        self.path.write_bytes(truncated)
        self.assert_report("recovery_unconfirmed", None)
        with self.path.open("ab") as recording:
            recording.write(self.available + b"\n")
        self.assert_report("recovered", 4)
        self.assertEqual(self.path.read_bytes(), complete)

    def test_empty_blank_and_gapless_recordings(self):
        for recording in (b"", b"\n \t\r\n\t", self.warming + b"\n" + self.available):
            with self.subTest(recording=recording):
                self.path.write_bytes(recording)
                self.assert_report("no_gap", None)

    def test_pre_gap_and_blanks_do_not_count_and_recovery_freezes(self):
        records = (
            self.available, self.gap, b" \t", self.unavailable, self.warming,
            self.available, b"", self.gap, self.available,
        )
        self.path.write_bytes(b"\n".join(records))
        self.assert_report("recovered", 4)

    def test_gap_marked_available_and_repeated_gaps(self):
        gap_available = p.dumps(message("AVAILABLE", "CAPTURE_GAP"))
        self.path.write_bytes(gap_available + b"\n")
        self.assert_report("recovery_unconfirmed", None)
        with self.path.open("ab") as recording:
            recording.write(self.gap + b"\n" + gap_available)
        self.assert_report("recovered", 3)

    def test_line_endings(self):
        for separator, ending in ((b"\n", b"\n"), (b"\r\n", b"\r\n"), (b"\n", b"")):
            with self.subTest(separator=separator, ending=ending):
                self.path.write_bytes(separator.join((self.gap, self.available)) + ending)
                self.assert_report("recovered", 2)

    def test_record_and_blank_byte_limits(self):
        for sample in (self.gap, b"\t"):
            for ending in (b"\n", b"\r\n", b""):
                with self.subTest(blank=sample == b"\t", ending=ending):
                    payload = sample.ljust(p.MAX_RESULT, b" ")
                    self.path.write_bytes(payload + ending)
                    if sample == b"\t":
                        self.assert_report("no_gap", None)
                    else:
                        self.assert_report("recovery_unconfirmed", None)
                    self.path.write_bytes(payload + b" " + ending)
                    with self.assertRaises(p.Invalid):
                        self.diagnose(self.path)

    def test_invalid_framing_and_records_before_gap_and_after_recovery(self):
        bad_records = {
            "invalid UTF-8": b'"\xff"',
            "UTF-8 BOM": b"\xef\xbb\xbf" + self.available,
            "UTF-16": self.available.decode("utf-8").encode("utf-16-le"),
            "raw NUL": self.available + b"\x00",
            "malformed JSON": b'{"a":}',
            "partial JSON": self.available[:-1],
            "non-JSON whitespace": b"\x0b",
            "non-Assessment": p.dumps(f.perception()),
            "non-object": b"null",
        }
        recovered = self.gap + b"\n" + self.available + b"\n"
        for name, bad in bad_records.items():
            for prefix in (b"", recovered):
                with self.subTest(name=name, after_recovery=bool(prefix)):
                    self.path.write_bytes(prefix + bad)
                    with self.assertRaises(p.Invalid):
                        self.diagnose(self.path)

    def test_session_identity_starts_at_first_record_and_checks_the_tail(self):
        identities = {
            "epoch": f.uid(40),
            "componentEpoch": f.uid(41),
            "sourceId": f.uid(42),
            "sourceEpoch": f.uid(43),
            "cameraId": "rear",
            "calibrationId": "different-calibration",
        }
        for field, value in identities.items():
            changed = message("WARMING", "FIRST_INPUT")
            owner = "producer" if field == "epoch" else "binding"
            changed[owner][field] = value
            expected = "CAMERA_INVALID" if field == "cameraId" else "SESSION_IDENTITY_CHANGED"
            for prefix in (self.warming + b"\n", self.gap + b"\n" + self.available + b"\n"):
                with self.subTest(field=field, after_recovery=prefix.startswith(self.gap)):
                    self.path.write_bytes(prefix + p.dumps(changed))
                    with self.assertRaisesRegex(p.Invalid, expected):
                        self.diagnose(self.path)

    def test_session_camera_comparison(self):
        # Isolate identity from the protocol restriction to "front".
        changed = message("AVAILABLE", "CURRENT")
        changed["binding"]["cameraId"] = "rear"
        self.path.write_bytes(self.gap + b"\n" + p.dumps(changed))
        with patch.object(p, "assessment", side_effect=lambda record: record):
            with self.assertRaisesRegex(p.Invalid, "SESSION_IDENTITY_CHANGED"):
                self.diagnose(self.path)

    def test_protocol_and_numeric_errors(self):
        self.path.write_bytes(self.available)
        for stage in ("loads", "assessment"):
            for kind in (ValueError, OverflowError, p.Invalid):
                error = kind("test error")
                with self.subTest(stage=stage, error=kind.__name__):
                    with patch.object(p, stage, side_effect=error):
                        with self.assertRaises(p.Invalid) as raised:
                            self.diagnose(self.path)
                    if kind is p.Invalid:
                        self.assertIs(raised.exception, error)
                    else:
                        self.assertIs(raised.exception.__cause__, error)

        large = message("AVAILABLE", "CURRENT")
        large["timingsMs"]["total"] = 10**400
        self.path.write_bytes(self.gap + b"\n" + self.available + b"\n" + p.dumps(large))
        with self.assertRaises(p.Invalid) as raised:
            self.diagnose(self.path)
        self.assertIsInstance(raised.exception.__cause__, OverflowError)

    def test_open_and_read_errors_propagate(self):
        open_error = FileNotFoundError("missing recording")
        with patch("builtins.open", side_effect=open_error):
            with self.assertRaises(OSError) as raised:
                self.diagnose(self.path)
        self.assertIs(raised.exception, open_error)

        read_error = OSError("read failed after recovery")
        opener = mock_open()
        stream = opener.return_value
        stream.readline.side_effect = [self.gap + b"\n", self.available + b"\n", read_error]
        with patch("builtins.open", opener):
            with self.assertRaises(OSError) as raised:
                self.diagnose(self.path)
        self.assertIs(raised.exception, read_error)
        stream.__exit__.assert_called_once()
        stream.readline.assert_called_with(p.MAX_RESULT + 2)
