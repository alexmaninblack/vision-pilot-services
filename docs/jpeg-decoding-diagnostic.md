<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Perception JPEG shape diagnostic

Under user story US1.1, a Perception developer or reviewer can check two
saved JPEG-decoding shapes offline. U1 adds the standalone implementation in
`apps/perception/vision_perception/jpeg_decoding_diagnostic.py` and the
synthetic tests in `tests/test_jpeg_decoding_diagnostic.py`.

The service context is use case VP-UC-01, requirement VP-RQ-02, design
`perception-input-and-models`, and test case VP-TC-02. That context covers the
calibrated camera pair, inference routing and capture-bound publication. The
diagnostic covers the decoded shape condition only.

## Interface and design

`decoded_shapes_are_valid(first_shape, second_shape)` checks two tuples or
`None`. Each tuple must store three dimensions in height, width, channel
order. The predicate reads stored tuple contents directly, including for
tuple subclasses, and checks each dimension's exact built-in `int` type
before comparing with `(720, 1280, 3)`. The result is a Boolean with no
coercion or retained state.

```python
from vision_perception.jpeg_decoding_diagnostic import decoded_shapes_are_valid

shape = (720, 1280, 3)
decoded_shapes_are_valid(shape, shape)              # True
decoded_shapes_are_valid(None, shape)               # False
decoded_shapes_are_valid(shape, (720.0, 1280, 3))   # False
decoded_shapes_are_valid(shape, shape)              # True
```

## Offline checks and expected results

From the repository root, run the focused tests with standard-library Python.

```sh
PYTHONPATH=apps/perception python3 -m unittest discover -s tests -p test_jpeg_decoding_diagnostic.py -v
```

| Requirement | Checks | Expected result |
| --- | --- | --- |
| FR1 | TC01–TC09 exercise valid pairs, missing shapes, swapped axes, wrong channels or tuple lengths, adjacent sizes, and floats, strings, Booleans, `None` and `int` subclasses as dimensions. Each invalid shape is paired with a valid shape in both positions. | Both valid shapes return `True`. All negative cases, including `(None, None)` and numerically equal floats, return `False`. Tests check Boolean identity. |
| FR2 | TC10 repeats each pair three times. TC11 brackets each negative pair with valid pairs. | Repeated results agree. Every recovery sequence returns `True`, `False`, `True`. |
| FR3, NFR1 | TC12 reruns the shape checks in an isolated standard-library interpreter and monitors resource access during import and calls. TC13 compares the baseline and candidate suites and checks the candidate diff. | No optional image or ML packages or integration operations are needed. The baseline control fails at the missing-module assertion. The candidate adds only the module, tests and this note, with zero new failures in existing tests and no dependency on PR #5. |
| NFR2 | TC14 checks the offline test report, runner log, QA and independent review. | All evidence identifies one exact candidate. |
| NFR3 | TC15 reviews this English design and test note. | The interface, examples, expected results, recovery and limits are recorded. |

The predicate uses only saved shapes. Its evidence cannot establish JPEG
integrity, pixel content, decoder behavior or exception recovery, calibration,
inference, publication or the end-to-end VP-TC-02 outcome. The service and its
data formats are outside the diagnostic's execution path.
