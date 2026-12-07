<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Assessment resets tracking when it loses continuity, so estimates from an old
stream cannot carry over to a fresh capture. Recovery begins with a warm-up
result and resumes estimates when the next valid, matching input arrives.

### Inputs and ownership

| Part | Responsibility |
| --- | --- |
| Perception | Supplies model estimates, the two capture identities, their simulation times, and the stream and calibration identities. |
| Context provider | Supplies calibration and vehicle context for the newer capture. |
| Assessment | Checks capture order and continuity, matches context to the newer capture, and publishes the path, lead-object state, and advisory plan with separate validity flags. |
| Exchange and consumer | Expire the last result if the upstream stream stops. Assessment runs when a Perception result arrives. |

### Recovery behavior

```mermaid
flowchart LR
  Warm["WARMING"] -->|Next valid matched capture| Ready["AVAILABLE"]
  Ready -->|Stream changes or capture gap exceeds 1 s| Warm
  Ready -->|Capture arrives without required context| Missing["UNAVAILABLE"]
  Missing -->|First valid matched capture| Warm
```

| Event | Assessment action | Published result |
| --- | --- | --- |
| Startup, source or producer restart, calibration change, or a gap greater than one second | Reset tracking on the first accepted capture in the new sequence. | `WARMING`. Path, lead and plan are invalid. |
| A fresh capture arrives during normal operation with required context missing | Reset tracking and wait for matching context. | `UNAVAILABLE`. Path, lead and plan are invalid. |
| The first valid match arrives after context returns | Warm tracking with the recovered input. | `WARMING`. Estimates remain invalid. |
| The next valid, matched capture arrives | Resume estimation using elapsed simulation time between processed captures. | `AVAILABLE`. Each estimate keeps its own validity flag. |

The continuity check compares the simulation timestamps of the newer frames in
successive Perception results. A gap of exactly one second in a continuing
stream stays within the limit. The interval between the two frames inside one
Perception result is a separate input constraint.

Repeated or out-of-order results are rejected without advancing the last
accepted sequence or capture time. The next fresh result starts recovery.
