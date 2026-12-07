<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Assessment combines Perception estimates with vehicle context for the same
capture. It publishes the estimated path and lead-object state, plus an
advisory steering and acceleration plan when the inputs support one.

### Inputs and ownership

| Part | Responsibility |
| --- | --- |
| Perception | Supplies model estimates and the identities and times of both frames. |
| Context provider | Supplies calibration, vehicle dynamics, and vehicle profile for the newer frame. Dynamics and profile carry their own availability. |
| Assessment | Matches capture and context, applies tracking and fusion, and publishes capture-bound estimates with separate validity flags. |

### Assessment flow

1. Check sequence and continuity. Use the actual elapsed simulation time
   between the newer frames of processed results for temporal estimation and
   planning. Warm-up and reset are described in the linked Assessment Recovery
   card.
2. Match context to the same source, stream, calibration, and newer capture.
   Reject context for another capture before fusion. After warm-up, a missing
   context, unavailable calibration, or invalid model result produces an
   `UNAVAILABLE` assessment with invalid estimates.
3. Fuse the accepted inputs to estimate path and lead state. Publish the
   input capture identities and validity for each output. Expose a plan through
   the assessment data interface when planning succeeds with valid vehicle
   dynamics and profile. The plan is advisory.

### Output interpretation

| Output | How to read it |
| --- | --- |
| Path | Estimated ego path for the accepted capture, with its own validity flag. |
| Lead present | Valid lead estimate with presence, distance, and relative speed. |
| Clear road | Valid lead estimate with `present=false`. Distance and relative speed are unset. |
| Lead unavailable | Invalid lead estimate. Presence, distance, and relative speed are unset. |
| Plan | Valid steering and acceleration when calculable. Missing dynamics or vehicle profile leaves plan values unset and preserves independently valid scene estimates. |
