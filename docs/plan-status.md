<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Shadow Plan availability

In VP-UC-02, a diagnostic reader needs to know whether the current Assessment
contains a usable advisory Shadow Plan. VP-RQ-05 and the
`assessment-interfaces` design allow an `AVAILABLE` Assessment to retain valid
lead and path estimates when dynamics or vehicle-profile information is missing.

`vision_assessment.plan_status.plan_status(message)` calls the public
`vision_common.protocol.assessment` validator once for the complete schema-v1
message. A true `plan.valid` in the validated result returns `PLAN_AVAILABLE`.
A false flag returns `UNAVAILABLE` in any accepted Assessment state. Validation
errors propagate with their original precedence. The helper leaves its input
unchanged and retains no state.

## VP-TC-05 offline checks

Run `test_plan_status.py` through the repository's offline unittest discovery
with the existing synthetic fixtures. On the baseline, the module-presence
assertion fails before the first helper import. With the candidate applied,
expect these results and a passing full offline suite.

1. Process a full synthetic context through Assessment. Expect
   `PLAN_AVAILABLE` with zero acceleration and a single zero steering angle.
2. Repeat each omission twice, first for dynamics and separately for the
   vehicle profile. Mark only the omitted input unavailable and set its
   dependent fields to `None`. Expect Assessment `AVAILABLE`, exact lead and
   path parity with the full-context reference, both plan controls unset,
   and `UNAVAILABLE` from the helper for each message.
3. Restore the omitted input. Expect `PLAN_AVAILABLE` on the first valid
   plan. Check input equality after successful and failing calls.
4. Send malformed plan, producer identity and timing fields. Expect the
   same exception type, text and precedence as the public validator. Check
   validator result and exception propagation, other accepted Assessment
   states, and repeated calls without logging or I/O.

This is synthetic coverage of the diagnostic boundary. The Assessment message
does not identify the cause of an absent plan. Native publication, deployed
bindings and hardware behavior are outside the evidence from these checks.
