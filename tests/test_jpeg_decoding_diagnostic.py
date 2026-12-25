# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Synthetic offline regression tests for saved JPEG-decoding shapes."""

from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
import unittest


MODULE = "vision_perception.jpeg_decoding_diagnostic"
VALID_SHAPE = (720, 1280, 3)


class IntegerSubclass(int):
    def __eq__(self, other):
        raise AssertionError("A dimension must pass the exact-type check before comparison")


class StoredTuple(tuple):
    def __len__(self):
        raise AssertionError("Use the stored tuple length")

    def __getitem__(self, index):
        raise AssertionError("Use the stored tuple items")

    def __iter__(self):
        raise AssertionError("Use the stored tuple items")

    def __eq__(self, other):
        raise AssertionError("Compare the stored tuple items")


def _dimension_variants(convert):
    for index, dimension in enumerate(VALID_SHAPE):
        yield VALID_SHAPE[:index] + (convert(dimension),) + VALID_SHAPE[index + 1:]


def _negative_pairs():
    yield "both missing", (None, None)
    invalid_shapes = {
        "missing": (None,),
        "swapped height and width": ((1280, 720, 3),),
        "wrong channel count": tuple((720, 1280, count) for count in (0, 1, 2, 4)),
        "wrong length": ((), (720,), (720, 1280), (720, 1280, 3, 1)),
        "equal-valued float": _dimension_variants(float),
        "adjacent size": ((719, 1280, 3), (721, 1280, 3), (720, 1279, 3), (720, 1281, 3)),
        "missing dimension": _dimension_variants(lambda _: None),
        "string dimension": _dimension_variants(str),
        "Boolean dimension": _dimension_variants(lambda _: True),
        "int subclass dimension": _dimension_variants(IntegerSubclass),
        "tuple subclass with invalid storage": (StoredTuple(()), StoredTuple((720, 1280.0, 3))),
    }
    for case, shapes in invalid_shapes.items():
        for index, shape in enumerate(shapes):
            yield f"{case} [{index}] in first slot", (shape, VALID_SHAPE)
            yield f"{case} [{index}] in second slot", (VALID_SHAPE, shape)


class JpegDecodingDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec(MODULE), "The baseline has no JPEG shape diagnostic")
        self.check = import_module(MODULE).decoded_shapes_are_valid

    def test_valid_pairs_return_true(self):
        self.assertIs(self.check(VALID_SHAPE, VALID_SHAPE), True)
        stored = StoredTuple(VALID_SHAPE)
        for pair in ((stored, VALID_SHAPE), (VALID_SHAPE, stored), (stored, stored)):
            self.assertIs(self.check(*pair), True)

    def test_invalid_pairs_return_false(self):
        for case, pair in _negative_pairs():
            with self.subTest(case=case):
                self.assertIs(self.check(*pair), False)

    def test_identical_calls_keep_the_same_result(self):
        cases = [("valid pair", (VALID_SHAPE, VALID_SHAPE), True)]
        cases.extend((name, pair, False) for name, pair in _negative_pairs())
        for case, pair, expected in cases:
            with self.subTest(case=case):
                for _ in range(3):
                    self.assertIs(self.check(*pair), expected)

    def test_each_invalid_pair_allows_the_next_valid_pair(self):
        for case, pair in _negative_pairs():
            with self.subTest(case=case):
                self.assertIs(self.check(VALID_SHAPE, VALID_SHAPE), True)
                self.assertIs(self.check(*pair), False)
                self.assertIs(self.check(VALID_SHAPE, VALID_SHAPE), True)


# Run the same functional suite in a fresh interpreter with site packages
# disabled. Arm the audit hook only during the product import and calls.
_OFFLINE_CHECK = """
from importlib import import_module
from importlib.util import cache_from_source, find_spec
import os
from pathlib import Path
import sys
import unittest

perception_path, tests_path = sys.argv[1:]
sys.path[:0] = [perception_path, tests_path]
from test_jpeg_decoding_diagnostic import JpegDecodingDiagnosticTests, MODULE

for dependency in ("numpy", "cv2", "onnxruntime", "PIL"):
    if find_spec(dependency) is not None:
        raise AssertionError(f"Optional package is visible: {dependency}")

package = Path(perception_path) / "vision_perception"
sources = (str(package / "__init__.py"), str(package / "jpeg_decoding_diagnostic.py"))
import_reads = set(sources) | {cache_from_source(source) for source in sources}
import_directories = {perception_path, str(package)}
write_flags = os.O_ACCMODE | os.O_CREAT | os.O_TRUNC | os.O_APPEND
forbidden_operations = (
    "socket.", "subprocess.", "ctypes.", "mmap.", "urllib.", "http.client.", "os."
)
phase = None
violations = []


def audit(event, args):
    if phase is None:
        return
    if event == "open":
        if phase == "import" and args[0] in import_reads and not args[2] & write_flags:
            return
    elif event == "os.listdir" and phase == "import" and args[0] in import_directories:
        return
    elif not event.startswith(forbidden_operations):
        return
    violations.append(event)
    raise AssertionError(f"Unexpected diagnostic operation during {phase}: {event}")


sys.addaudithook(audit)
phase = "import"
try:
    diagnostic = import_module(MODULE)
finally:
    phase = None
check = diagnostic.decoded_shapes_are_valid


def guarded_check(first_shape, second_shape):
    global phase
    phase = "call"
    try:
        return check(first_shape, second_shape)
    finally:
        phase = None


diagnostic.decoded_shapes_are_valid = guarded_check
suite = unittest.defaultTestLoader.loadTestsFromTestCase(JpegDecodingDiagnosticTests)
result = unittest.TextTestRunner(verbosity=2).run(suite)
if violations:
    raise AssertionError(f"Unexpected diagnostic operations: {violations}")
if not result.wasSuccessful():
    raise SystemExit(1)
"""


class JpegDecodingDiagnosticIsolationTests(unittest.TestCase):
    def test_import_and_calls_are_offline(self):
        self.assertIsNotNone(find_spec(MODULE), "The baseline has no JPEG shape diagnostic")
        tests_path = Path(__file__).resolve().parent
        perception_path = tests_path.parent / "apps" / "perception"
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", _OFFLINE_CHECK,
             str(perception_path), str(tests_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
