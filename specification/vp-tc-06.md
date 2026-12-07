<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment declines repeated or older results and keeps the last
accepted producer sequence, frame number, and capture time as its ordering
reference.

### Setup

Warm Assessment with matched inputs from one continuing stream. Record the
last accepted producer sequence, newer-frame number, and newer-frame
simulation timestamp. Use a fusion stub that counts updates. Restore this
starting condition before independently varying an ordering field.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Exact duplicate | Replay the last accepted Perception result. | Assessment rejects it before fusion and produces no replacement assessment. |
| Each ordering field | In separate inputs, hold and then regress the producer sequence, the newer-frame number, and the newer-frame simulation time. Let the other fields advance and keep the affected pair otherwise valid. | Every held or regressed field causes rejection before fusion. The last accepted ordering reference remains in force. |
| Repeat an older result | Submit the same older result twice after the valid baseline. | Both submissions are rejected, including the second replay. |
| Resume with fresh input | Supply a matched result whose three ordering fields advance past the last accepted result. | Assessment accepts the fresh result and publishes `WARMING` with invalid estimates as recovery begins. |

### Pass criteria

All duplicate and ordering violations are rejected before fusion. Rejection
preserves the ordering reference, and a fresh matched result starts recovery.
