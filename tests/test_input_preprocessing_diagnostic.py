# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Offline regression tests for the saved Perception tensor byte count."""

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
import unittest


MODULE = "vision_perception.input_preprocessing_diagnostic"
EXACT_BYTES = 6_291_456
BOUNDARIES = (
    (0, "TOO_SMALL"),
    (6_291_455, "TOO_SMALL"),
    (EXACT_BYTES, "EXACT_SIZE"),
    (6_291_457, "TOO_LARGE"),
)

# The parent launches a fresh interpreter. Install traps in the child after
# standard-library bootstrap and before the first public diagnostic import.
ISOLATED_CHECK = """
from importlib.util import cache_from_source
import os
import sys

root = sys.argv[1]
package = os.path.join(root, "vision_perception")
source = os.path.join(package, "input_preprocessing_diagnostic.py")
sources = (source, os.path.join(package, "__init__.py"))
loader_paths = set(sources) | {cache_from_source(path) for path in sources}
sys.path[:] = [root]
loader_reads = []
forbidden = []
loading = True
allowed_imports = {
    "vision_perception",
    "vision_perception.input_preprocessing_diagnostic",
}
write_flags = os.O_ACCMODE | os.O_APPEND | os.O_CREAT | os.O_TRUNC
loader_modules = ("_frozen_importlib_external", "importlib._bootstrap_external")


def audit(event, args):
    if event == "import":
        if loading and args[0] in allowed_imports:
            return
    elif event == "open":
        if (loading and args[0] in loader_paths and not args[2] & write_flags
                and sys._getframe(1).f_globals["__name__"] in loader_modules):
            loader_reads.append(args[0])
            return
    elif event == "os.listdir":
        if (loading and args[0] in (root, package)
                and sys._getframe(1).f_globals["__name__"] in loader_modules):
            return
    elif not event.startswith(("os.", "socket.", "subprocess.", "ctypes.",
                               "mmap.", "fcntl.", "pty.")):
        return
    forbidden.append(event)
    raise RuntimeError(f"Unexpected diagnostic operation: {event}")


sys.addaudithook(audit)
from vision_perception.input_preprocessing_diagnostic import classify_input_size
loading = False

for count, expected in ((0, "TOO_SMALL"), (6291455, "TOO_SMALL"),
                        (6291456, "EXACT_SIZE"), (6291457, "TOO_LARGE"),
                        (10**100, "TOO_LARGE")):
    result = classify_input_size(count)
    assert type(result) is str and result == expected, (count, result)

for value in (True, False, None, -1, "6291456", 6291456.0):
    try:
        classify_input_size(value)
    except ValueError as error:
        assert type(error) is ValueError
    else:
        raise AssertionError("Invalid input accepted")
    assert classify_input_size(6291456) == "EXACT_SIZE"

assert source in loader_reads or cache_from_source(source) in loader_reads, loader_reads
assert not forbidden, forbidden
"""


class InputPreprocessingDiagnosticTests(unittest.TestCase):
    def setUp(self):
        spec = find_spec(MODULE)
        self.assertIsNotNone(spec, "The offline input size diagnostic is missing")
        from vision_perception.input_preprocessing_diagnostic import classify_input_size

        self.classify = classify_input_size
        self.package_root = Path(spec.origin).resolve().parents[1]

    def assert_classification(self, count, expected):
        result = self.classify(count)
        self.assertIs(type(result), str)
        self.assertEqual(result, expected)

    def assert_invalid(self, value):
        with self.assertRaises(ValueError) as caught:
            self.classify(value)
        self.assertIs(type(caught.exception), ValueError)

    def test_boundaries_and_unbounded_counts(self):
        cases = BOUNDARIES + ((1, "TOO_SMALL"), (2**63, "TOO_LARGE"),
                              (10**100, "TOO_LARGE"))
        for count, expected in cases:
            with self.subTest(count=count):
                self.assert_classification(count, expected)

    def test_invalid_inputs_are_rejected_without_hooks_and_allow_retry(self):
        comparison_calls = []
        conversion_calls = []

        class ComparedInt(int):
            def compare(self, other):
                comparison_calls.append(other)
                return NotImplemented

            __lt__ = __le__ = __eq__ = __ne__ = __gt__ = __ge__ = compare

        class Convertible:
            def __index__(self):
                conversion_calls.append("index")
                return EXACT_BYTES

            def __int__(self):
                conversion_calls.append("int")
                return EXACT_BYTES

            def __float__(self):
                conversion_calls.append("float")
                return float(EXACT_BYTES)

        invalid = (
            -1, -EXACT_BYTES, True, False, ComparedInt(EXACT_BYTES),
            6291456.0, 0.0, -1.0, float("nan"), float("inf"), float("-inf"),
            "6291456", "", None, b"6291456", [], {}, Convertible(),
        )
        for value in invalid:
            with self.subTest(value=value):
                self.assert_invalid(value)
                self.assert_classification(EXACT_BYTES, "EXACT_SIZE")
        self.assertEqual(comparison_calls, [])
        self.assertEqual(conversion_calls, [])

    def test_repeat_and_reversed_order_with_interleaved_rejections(self):
        for position, (count, expected) in enumerate(BOUNDARIES * 3, 1):
            with self.subTest(position=position):
                self.assert_classification(count, expected)

        invalid = (True, -1, None, "6291456")
        for position, ((count, expected), value) in enumerate(
            zip(reversed(BOUNDARIES), invalid), 13
        ):
            with self.subTest(position=position):
                self.assert_invalid(value)
                self.assert_classification(count, expected)

    def test_import_and_calls_are_isolated(self):
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", ISOLATED_CHECK, str(self.package_root)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
