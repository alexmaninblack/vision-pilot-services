<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Saved Assessment scene completeness

US1.1. As an offline investigator, I want to classify one saved Assessment
to see which estimates were valid. Trace VP-UC-02 → VP-RQ-04 →
`assessment-interfaces` → VP-TC-04 → US1.1 → U1.

`classify_scene_completeness` takes a decoded Assessment dictionary. The
caller handles file and decoding errors. The helper runs
`vision_common.protocol.assessment` (FR1), then reads path and lead validity
in that order (FR2).

| Path valid | Lead valid | Return |
| --- | --- | --- |
| true | true | `BOTH` |
| true | false | `PATH_ONLY` |
| false | true | `LEAD_ONLY` |
| false | false | `NEITHER` |

Clear road with a valid lead and `present=false` counts as lead-valid (FR3).
State, plan and metadata affect validation only. Partial scenes require invalid plans with null estimates. Validation exceptions, including
numeric overflow, propagate unchanged before classification (FR4). After a
rejection, submit the next valid message directly. Calls are independent
and preserve their inputs (FR5).

The helper performs zero I/O, service, inference or native calls (NFR1).
The scope is three additions (NFR2). Tests use synthetic offline inputs
(NFR3). Live and device behavior remain unverified (NFR4).

## Offline checks

Run from the repository root.

```sh
PYTHONPATH=common:apps/assessment python3 -m unittest discover -s tests -p test_scene_completeness_diagnostic.py
```

Expect a pre-import assertion on base and passing tests on the candidate.
Retain the report, log, QA and review for the exact candidate.

| Check | Expected result |
| --- | --- |
| P1 | Validation precedes path then lead reads. All four tokens match the table. |
| P2 | Clear road and present lead yield the same lead-valid tokens. |
| P3 | Metadata, timing and plan changes preserve the token. Valid non-available states yield `NEITHER`. |
| N1 | Bad sequence, identity, digest, profile or timing rejects. Overflow propagates. |
| N2 | Missing or extra fields and non-boolean flags reject. |
| N3, N4 | Invalid nullability, state or plan rejects. Counts 1 and 64 pass. Counts 0 and 65 reject. |
| N5 | Pair intervals of 80,000,000 to 120,000,000 ns and null or deltas of 1 to 1,000,000,000 ns pass. Adjacent invalid values reject. |
| R1, R2, R3 | Repeated and interleaved calls preserve inputs and tokens. |
