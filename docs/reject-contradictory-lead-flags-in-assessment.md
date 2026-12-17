<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Reject contradictory lead flags in Assessment

VP-TC-04 verifies requirement VP-RQ-04 from use case VP-UC-02 and user
story US1.1 at the `assessment-interfaces` design boundary.

## Design

The existing ABI guard in `vision_assessment.native.decode` raises
`p.Invalid('NATIVE_OUTPUT_ABI_INVALID')` when `lead_valid=0` and
`lead_present=1`, before `absent()` or any decoded result construction.
This uses the existing error path in the Assessment core and preserves
the ABI layout, schema, transport, core and service loop.

## Offline verification

- C1 and C2. Decode a contradictory output twice, first with the same
  object and then with distinct objects. Expect the exact error on each
  call and zero calls to the result constructor. Decode 1/1 immediately
  after each pair and expect normal metrics without a reset.
- C3 through C5. Check 0/0 for unavailable lead with null presence and
  metrics. Check 1/0 with the 150 m sentinel for valid clear road with
  false presence and null metrics. Check 1/1 for present lead with
  42.5 m distance, -2.25 m/s relative speed and 0.75 m standard deviation.
- C6 and C7. Reject ABI 0 and 2, each checked flag set to 2, and each
  count set to 65. At the decoder, check path and steering array values
  and scalar fields for counts 0, 1 and 64.
- C8. Run the real service loop and core with seven synthetic inputs
  and matched contexts at 100 ms cadence. Inject the exact error twice
  in consecutive algorithm update attempts. At the mocked publish
  client, expect the following requests with both matching captures.
  Update and reset deltas use the second request as the baseline,
  where totals are one update and one reset.

| Request | State and reason | Estimates | Update / reset delta |
| --- | --- | --- | --- |
| 1 | WARMING / FIRST_INPUT | Absent | Before baseline |
| 2 | AVAILABLE / CURRENT | Supplied | 0 / 0 |
| 3 | UNAVAILABLE / ALGORITHM_INVALID | Absent | 1 / 1 |
| 4 | WARMING / INPUT_RECOVERED | Absent | 1 / 2 |
| 5 | UNAVAILABLE / ALGORITHM_INVALID | Absent | 2 / 3 |
| 6 | WARMING / INPUT_RECOVERED | Absent | 2 / 4 |
| 7 | AVAILABLE / CURRENT | Supplied | 3 / 4 |

Run the new unittest module against the pinned base as a failing control
for C1 and C2, then require the full offline suite to pass on the
candidate. The synthetic Python checks cover calls to the mocked publish
client. Native library execution, hardware and physical message delivery
are outside this verification.
