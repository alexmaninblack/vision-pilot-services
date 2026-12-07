<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment publishes path and lead estimates for the correct
capture and distinguishes clear road from an unavailable lead estimate.

### Setup

Prepare matched input and context for a known lead object and a clear-road
reference. Record the expected path points and lead distance and relative
speed from the selected reference fixture before running the check. Feed
matched inputs until Assessment is `AVAILABLE` before each trial.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Lead present | Submit the lead-object reference and read the published assessment. Compare both capture identities and the published path and lead fields with the reference. | The result identifies the accepted pair. The path is valid and matches the expected path. The lead has `valid=true` and `present=true`, with the expected distance and relative speed. |
| Clear road | Submit the clear-road reference. Inspect the lead validity, presence, distance, and relative speed. | The lead has `valid=true` and `present=false`. Distance and relative speed are unset. |
| Estimate unavailable | Submit a fresh capture that lacks required context. Inspect the result and all lead fields. | The result identifies the fresh capture and reports `UNAVAILABLE`. The lead has `valid=false`. Presence, distance, and relative speed are unset. |

### Pass criteria

Capture identities and reference estimates match. The clear-road and
unavailable results can be distinguished by their validity and presence fields.
