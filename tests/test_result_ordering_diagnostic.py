# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0

from importlib import import_module
from importlib.util import find_spec
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, mock_open, patch

import fixtures as f
from vision_assessment.core import Assessment
from vision_common import protocol as p

MODULE = "vision_assessment.result_ordering_diagnostic"
FIELDS = ("producer.sequence", "frames[-1].frame", "frames[-1].simulationTimeNs")
CLEAN = dict(status="no_violation", position=None, fields=[])
MILLISECOND = 1_000_000


def record(sequence, number, milliseconds):
    value = f.perception(sequence, number)
    for frame, stamp in zip(value["frames"], (milliseconds - 100, milliseconds)):
        frame.update(simulationTimeNs=stamp * MILLISECOND,
                     sensorSimulationTimeNs=stamp * MILLISECOND)
    return p.dumps(value)


def entry(field, kind, previous, current):
    return dict(field=field, kind=kind, previous=previous, current=current)


def violation(*fields):
    return dict(status="violation", position=3, fields=list(fields))


class ResultOrderingDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "missing diagnostic")
        self.diagnose = import_module(MODULE).diagnose
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "recording.jsonl"
        self.first = record(1, 2, 200)
        self.second = record(3, 4, 400)
        self.prefix = self.first + b"\r\n \t\r\n" + self.second + b"\n"
        self.rejected = self.prefix + self.second + b"\n"

    def replay(self, data):
        self.path.write_bytes(data)
        return self.diagnose(self.path)

    def assert_invalid(self, data, code):
        with self.assertRaisesRegex(p.Invalid, f"^{code}$"):
            self.replay(data)

    def test_clean_recordings_and_framing(self):
        blank = b" \t\r" * p.MAX_RESULT + b"\r\n"
        padded = self.first + b" " * (p.MAX_RESULT - len(self.first))
        for data in (self.first, self.prefix + record(7, 18, 1800),
                     blank + padded + b"\r\n\t\n" + self.second, padded + b"\n"):
            self.assertEqual(self.replay(data), CLEAN)

    def test_all_ordering_combinations(self):
        previous = (3, 4, 400 * MILLISECOND)
        for changes in product((-1, 0, 1), repeat=3):
            ds, df, dt = changes
            values = (3 + ds, 4 + df, 400 + 100 * dt)
            current = (*values[:2], values[2] * MILLISECOND)
            expected = [
                entry(name, "tie" if change == 0 else "decrease", old, new)
                for name, change, old, new in zip(FIELDS, changes, previous, current)
                if change <= 0
            ]
            with self.subTest(changes=changes):
                data = self.prefix + b"\t\n" + record(*values)
                self.assertEqual(self.replay(data), violation(*expected) if expected else CLEAN)

    def test_mixed_duplicate_and_repeat(self):
        expected = violation(entry(FIELDS[0], "tie", 3, 3),
                             entry(FIELDS[1], "decrease", 4, 3))
        mixed = self.prefix + record(3, 3, 500)
        self.assertEqual(self.replay(mixed), expected)
        later = b"\n".join((mixed, record(2, 3, 300), record(4, 5, 600)))
        self.assertEqual(self.replay(later), expected)
        self.assertEqual(self.diagnose(self.path), expected)
        self.assertEqual(self.replay(self.rejected), violation(
            entry(FIELDS[0], "tie", 3, 3), entry(FIELDS[1], "tie", 4, 4),
            entry(FIELDS[2], "tie", 400 * MILLISECOND, 400 * MILLISECOND),
        ))

    def test_invalid_records(self):
        overlong = self.first + b" " * (p.MAX_RESULT + 1 - len(self.first))
        overflow = p.loads(self.second)
        overflow["timingsMs"]["total"] = 10**400
        text = self.second.decode("utf-8")
        bad_records = {
            "oversize": overlong + b"\r\n",
            "bare CR at EOF counts": overlong[:-1] + b"\r",
            "oversize after blank prefix": b" " * (2 * p.MAX_RESULT) + self.first,
            "UTF-8": b"\xff",
            "UTF-16 BOM": text.encode("utf-16"),
            "UTF-16 without BOM": text.encode("utf-16-le"),
            "UTF-32": text.encode("utf-32"),
            "NUL": self.second + b"\0",
            "JSON": b"{",
            "duplicate key": b'{"a":1,"a":2}',
            "incomplete DTO": b"{}",
            "numeric overflow": p.dumps(overflow),
        }
        for field in ("cameraId", "modelProfile", "preprocessingProfile"):
            value = p.loads(self.second)
            value["binding"]["sourceId"] = f.uid(99)
            target = value["binding"] if field == "cameraId" else value
            target[field] = "incompatible"
            bad_records[field] = p.dumps(value)
        for name, raw in bad_records.items():
            with self.subTest(name=name):
                self.assert_invalid(raw, "INVALID_RECORD 1")
                self.assert_invalid(self.rejected + raw, "INVALID_RECORD 4")

    def test_json_integer_conversion_error(self):
        if hasattr(sys, "set_int_max_str_digits"):
            original = sys.get_int_max_str_digits()
            sys.set_int_max_str_digits(640)
            self.addCleanup(sys.set_int_max_str_digits, original)
            raw = b'{"integer":' + b"1" * 641 + b"}"
            self.assert_invalid(raw, "INVALID_RECORD 1")
            self.assert_invalid(self.rejected + raw, "INVALID_RECORD 4")
        else:
            with patch.object(p, "loads", side_effect=ValueError("integer conversion")):
                self.assert_invalid(self.first, "INVALID_RECORD 1")

    def test_stream_identity_changes(self):
        for field in ("componentEpoch", "sourceId", "sourceEpoch", "calibrationId", "epoch"):
            value = p.loads(self.second)
            target = value["producer"] if field == "epoch" else value["binding"]
            target[field] = f.uid(99)
            raw = p.dumps(value)
            with self.subTest(field=field):
                self.assert_invalid(self.prefix + raw, "SESSION_IDENTITY_CHANGED 3")
                self.assert_invalid(self.rejected + raw, "SESSION_IDENTITY_CHANGED 4")

    def test_empty_recordings(self):
        for data in (b"", b"\n \r\n" + b"\t" * (2 * p.MAX_RESULT)):
            self.assert_invalid(data, "EMPTY_RECORDING")

    def test_file_errors(self):
        error = FileNotFoundError("missing recording")
        with patch("builtins.open", side_effect=error):
            with self.assertRaises(FileNotFoundError) as result:
                self.diagnose(self.path)
        self.assertIs(result.exception, error)

        error = OSError("read failed")
        reader = mock_open()
        reader.return_value.readline.side_effect = [*self.rejected.splitlines(keepends=True), error]
        with patch("builtins.open", reader), self.assertRaises(OSError) as result:
            self.diagnose(self.path)
        self.assertIs(result.exception, error)

    def test_assessment_recovery(self):
        algorithm = Mock()
        core = Assessment(algorithm, epoch=f.uid(5), clock=lambda: 1.0)
        core.process(f.perception(5, 10), f.context(10))
        for sequence, frame in ((3, 8), (3, 8), (5, 10)):
            algorithm.reset.reset_mock()
            with self.assertRaisesRegex(p.Invalid, "^TEMPORAL_REGRESSION$"):
                core.process(f.perception(sequence, frame), f.context(frame))
            self.assertEqual(core.sequence, 1)
            algorithm.reset.assert_called_once_with()
            algorithm.update.assert_not_called()
        recovered = core.process(f.perception(6, 11), f.context(11))
        self.assertEqual(recovered["state"], "WARMING")
        self.assertEqual(recovered["reason"], "RECOVERY_AFTER_REGRESSION")
        self.assertIsNone(recovered["deltaSimulationNs"])
        self.assertEqual(recovered["producer"]["sequence"], 2)
        algorithm.update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
