<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment uses the simulation time between processed captures for
fusion and planning, and clears elapsed time when a new sequence warms up.

### Setup

Prepare valid camera pairs with 100 ms between their two frames. Provide
matching calibration and context, including vehicle dynamics and profile. Use
a recording algorithm stub to capture the elapsed-time input to fusion and
planning. Choose advancing frame numbers and producer sequence numbers.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Initial sample | Submit an initial matched pair whose newer-frame simulation time is 1.0 s. | Assessment publishes `WARMING` with elapsed time unset. |
| Skipped captures | Submit the next processed pair with newer-frame time 1.3 s. Keep 100 ms within this pair. Compare the elapsed-time input and output metadata. | Assessment advances to `AVAILABLE`. The result records 300 ms of elapsed simulation time, and the algorithm receives 0.3 s. |
| Across reset | Change the source session and submit a fresh matched pair in the new session. | The first result in the new session is `WARMING` with elapsed time unset. The algorithm receives no update for that result. |

### Pass criteria

The 300 ms interval is preserved between processed captures. Startup and the
first accepted sample after reset publish no elapsed-time value.
