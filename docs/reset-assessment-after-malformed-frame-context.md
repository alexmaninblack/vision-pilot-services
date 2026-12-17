<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Assessment recovery after malformed frame context

| Use case | Requirement | Design | Test case |
| --- | --- | --- | --- |
| VP-UC-03 | VP-RQ-07 | assessment-recovery | VP-TC-07 |
| VP-UC-02 | VP-RQ-03 | assessment-interfaces | VP-TC-03 |

In `apps/assessment/vision_assessment/core.py`, catch `Invalid` at the
supplied-context validation call in `Assessment.process`. Reset the injected
tracking algorithm, set recovery pending and re-raise the same exception.
The validation failure precedes fusion and the assessment return. The existing
recovery branch consumes the flag on the first fresh valid matching capture.
The wire format, temporal admission, timing and output ordering retain their
existing behavior.

The offline regression module
`tests/test_reset_assessment_after_malformed_frame_context.py` exercises the
real context validator with consecutive synthetic captures at 100 ms intervals,
valid models and valid calibration. The injected algorithm is mocked so the
tests can observe tracking reset and fusion calls.

1. Warm the stream and confirm it reaches `AVAILABLE`. Reject a malformed
   frame digest and verify the original validation exception, one reset, zero
   fusion calls and no completed assessment for the rejected capture.
2. Expect `WARMING` with `INPUT_RECOVERED` and invalid path, lead and plan on
   the next matching capture. Expect `AVAILABLE` and the matching input identity
   on the following capture. Repeat with a missing digest field on the same
   stream.
3. On warmed streams, verify that missing context returns `UNAVAILABLE` with
   `CONTEXT_UNAVAILABLE` and that a well-formed mismatch raises
   `CONTEXT_CAPTURE_MISMATCH` without an assessment. Verify each branch resets,
   skips fusion and follows the same two-capture recovery.

The checks cover the Python Assessment boundary and its calls to the injected
algorithm. Native fusion internals, transport and device behavior are outside
the offline evidence. Delivery requires separate offline QA, independent
review and owner authorization under the exact-candidate gate.
