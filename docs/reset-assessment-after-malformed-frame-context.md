<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Assessment recovery after malformed frame context

| Use case | Requirement | Design | Test case |
| --- | --- | --- | --- |
| VP-UC-03 | VP-RQ-07 | assessment-recovery | VP-TC-07 |
| VP-UC-02 | VP-RQ-03 | assessment-interfaces | VP-TC-03 |

This correction targets Assessment PR #8 source
`104ed6c47a54da41868187d2583b25e989908cfd` and requirements draft `04ac04bd7b42`.
The pinned core already resets tracking when its direct context validation
fails. The service client validates the reply before the core receives it.

The client in `common/vision_common/client.py` selects a private validation
method after checking the `CONTEXT` envelope on `context-read`, decoding its
payload and identifying its `context` kind. The Assessment specialization in
`apps/assessment/vision_assessment/__main__.py` uses the ordinary strict
validator. If it raises `Invalid`, Assessment resets native tracking through
the same recovery method used by `Assessment.process` and re-raises the original
exception. The existing service handler logs the failure. The rejected capture
reaches neither fusion nor publication.

Within a continuing stream, the first fresh valid match publishes
`WARMING / INPUT_RECOVERED` with invalid path, lead and plan. The next valid
match can publish `AVAILABLE` for its own capture. Temporal admission and
discontinuity rules retain their precedence. Transport, framing, status,
envelope, kind, role and publication failures retain their existing handling.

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

The service regression in `tests/test_assessment_context_boundary.py` runs the
real loop, Python client and framing in memory with synthetic messages and
mocked native fusion. It checks bad and missing digests, unknown fields,
consecutive rejections, original exception identity, diagnostics, publication,
fusion calls and two-capture recovery. Controls cover valid traffic and time
gaps, explicit unavailability, mismatched capture identity and excluded
failures, including replies with the same diagnostic codes.

Execution evidence is offline and field reachability remains unverified.
Independent QA and review must reference the same resulting candidate.
Formal acceptance remains with the named decision owner.
