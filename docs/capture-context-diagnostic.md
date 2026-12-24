<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Saved Assessment capture context diagnostic

An engineer inspecting a saved Vision Pilot Assessment result needs to know
whether Assessment reported missing capture context as the cause of unavailability.

VP-UC-02 → VP-RQ-03 → assessment-interfaces → VP-TC-03 → US1.1 → U1.
FR1 covers validation (C1), rejection cases (AC1/C3) and boundaries (AC2/C4).
FR2 covers classification (C2). Both requirements cover repeatability and
corrected retry (AC3/C5).

## Interface and implementation

Call `vision_assessment.capture_context_diagnostic.diagnose(payload)` with
caller-read bytes for one JSON document at position 1. The function uses
`protocol.loads` with `MAX_RESULT` (65,536 bytes) and its existing encoding
rules, then uses `protocol.assessment` on the entire record. It propagates
`protocol.Invalid` unchanged and converts residual `ValueError` or
`OverflowError` to `protocol.Invalid("RECORD_NUMBER_INVALID")`. A rejection
raises an error with no position prefix and yields no Boolean.

Only a valid `UNAVAILABLE/CONTEXT_UNAVAILABLE` pair yields `True`. All other
valid pairs yield `False`.

## Offline verification

Run the new tests on the base first. Expect an assertion failure before import.
Then run them with the candidate and run the full offline suite.

```sh
PYTHONPATH=common:apps/assessment python3 -m unittest discover -s tests -p test_capture_context_diagnostic.py
```

| Check | Test step | Expected result |
| --- | --- | --- |
| C2 | Supply the matching pair, then calibration unavailable, perception invalid, current, input recovered and warming with context unavailable. | Exactly `True` for the matching pair and exactly `False` for each alternative. |
| AC1/C3 | Independently corrupt the matching record's binding source, frame digest, frame list or producer sequence. | `IDENTITY_INVALID`, `DIGEST_INVALID`, `PAIR_INVALID` or `INTEGER_INVALID`, respectively. |
| AC1/C3 | Change either input profile. Set one nullable value in each invalid estimate to zero in separate records. | `INPUT_PROFILE_INCOMPATIBLE` for each profile and `INVALID_VALUE_NOT_NULL` for each estimate. |
| AC1/C3 | Use timings of 60,001 and a 401-digit integer. Remove or add a field. | `NUMBER_INVALID`, `RECORD_NUMBER_INVALID` and `FIELDS_INVALID`, respectively. |
| AC1/C3 | Supply truncated JSON, invalid encoding, concatenated documents, a duplicate key or a nonfinite constant (`NaN`, `Infinity` or `-Infinity`). | `JSON_INVALID` for the first three, `DUPLICATE_FIELD` for the duplicate and `NONFINITE_NUMBER` for each constant. |
| AC2/C4 | Synchronize sensor and simulation timestamps. Test 80,000,000 and 120,000,000 ns frame cadence, then one ns below and above the respective endpoints. | `True` at both endpoints and `PAIR_CADENCE_INVALID` outside. |
| AC2/C4 | Test null, 1 and 1,000,000,000 ns deltas, then 0 and 1,000,000,001 ns. | `True` for the first three and `INTEGER_INVALID` for the last two. |
| AC2/C4 | Pad valid JSON to 65,536 and 65,537 bytes. Also supply empty bytes and a non-bytes input. | `True` at 65,536 bytes and `MESSAGE_LIMIT` for the other inputs. |
| AC3/C5 | Run each case twice. Pass bad-digest bytes, corrected bytes and the same bad-digest bytes again. | Identical typed outcomes on repetition. The retry sequence yields `DIGEST_INVALID`, `True` and `DIGEST_INVALID`. |

## Limits

The diagnostic is stateless and uses only caller-supplied bytes. PR #8 covers
live recovery independently. Offline checks use synthetic fixtures. QA, the
report, runner log and independent review use the same candidate. A draft PR
requires owner DCO for that revision and fresh checks on the signed commit.
