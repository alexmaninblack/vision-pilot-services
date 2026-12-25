<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Perception input size diagnostic

US1.1 lets a Perception engineer classify the size of one saved input tensor
offline from its known byte count. The live capture and publication contract
is traced by VP-UC-01, VP-RQ-02, the `perception-input-and-models` design and
VP-TC-02. Unit U1 adds a standalone check alongside that contract.

## Design and implementation

Call `vision_perception.input_preprocessing_diagnostic.classify_input_size(byte_count)`.
One headerless, unpadded FP32 input uses NCHW shape `(1, 3, 512, 1024)` and
occupies `1 * 3 * 512 * 1024 * 4 = 6,291,456` bytes. The function checks for
the exact built-in `int` type before comparing values and accepts any
nonnegative count. Negative integers, booleans, integer subclasses and all
other types raise built-in `ValueError` without coercion or a classification.
After rejection, retry with a corrected count. Calls are stateless.

| Count | Result |
| --- | --- |
| Below 6,291,456 | `TOO_SMALL` |
| Exactly 6,291,456 | `EXACT_SIZE` |
| Above 6,291,456 | `TOO_LARGE` |

The function uses only the count and has zero imports. `EXACT_SIZE` establishes
size compatibility only. Payload values, encoding, layout and live buffer
overlap require separate evidence. PR #7 concerns overlap among three live
output buffers. The diagnostic has no service, protocol, preprocessing or
model-routing integration.

## Offline verification

From the repository root, run these checks in the existing offline test
environment. The focused diagnostic check uses only the standard library.

```sh
PYTHONPATH=apps/perception:common python3 -m unittest discover -s tests -p test_input_preprocessing_diagnostic.py
PYTHONPATH=apps/perception:common python3 -m unittest discover -s tests -p test_preprocessing.py
PYTHONPATH=apps/perception:common python3 -m unittest discover -s tests -p test_protocol.py
```

| Checks | Expected results |
| --- | --- |
| D01–D03, D08 (FR1, FR2, FR5) | 6,291,456 is exact. 0, 1 and 6,291,455 are too small. 6,291,457, 2**63 and 10**100 are too large. |
| D04–D07 (FR1, FR3, FR4) | Invalid counts raise exactly `ValueError`. Comparison and conversion hooks stay unused. Each immediate retry with 6,291,456 returns `EXACT_SIZE`. |
| D09 (FR4) | Three forward rounds and a reverse round interleaved with rejections produce all 16 expected valid classifications. |
| D10 (FR5, NFR1, NFR2) | The public import and valid/invalid calls succeed in isolated Python with the specified labels and errors. Only loader reads are observed. Source inspection confirms there is no buffer access, decoding, preprocessing, inference or tensor allocation. |
| D11 (FR5, NFR3) | Compare the candidate diff and digests against pinned main. Expect exactly the new module, test and note, with existing files and service contracts preserved. Preprocessing and protocol regressions should introduce no failures. |
| D12 (FR6) | Verify the API, byte derivation, expected results, recovery steps and limitations above against the source and tests. |
| D13 (NFR4) | Keep the verification report, runner log and receipt tied to the same candidate digest for engineering, QA and independent review. |

The focused suite should fail an assertion on the unchanged baseline because
the module is absent. It should pass when run with the three candidate additions.
