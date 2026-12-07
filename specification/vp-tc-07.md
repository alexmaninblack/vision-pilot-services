<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment resets tracking when a sequence changes or loses
continuity, suppresses estimates during warm-up, and recovers on fresh,
matching input. This is an offline source check with synthetic captures and
a stubbed fusion algorithm.

### Setup

Start each scenario with a fresh Assessment instance. Supply valid Perception
results with two ordered frames 100 ms apart. Provide context for the newer
frame, including matching calibration, vehicle speed, and vehicle geometry.
Use a fusion stub that returns valid path, lead, and plan estimates. Change
only the input named in each scenario.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Startup | Submit the first matched capture. Then submit the next matched capture. | The first result is `WARMING` with reason `FIRST_INPUT`. The next result is `AVAILABLE` and refers to the new capture. |
| Source restart | Submit the initial capture. Change the source session in both Perception and context. Submit two ordered, matched captures in the new session. | The first result in the new session is `WARMING` with reason `EPOCH_CHANGED`. The second is `AVAILABLE` for that session. |
| Producer restart | Submit the initial capture. Start a new Perception producer session at sequence 1. Submit two matched captures with advancing capture times and sequence numbers. | The first result in the new producer session is `WARMING` with reason `EPOCH_CHANGED`. The second is `AVAILABLE`. |
| Calibration change | Submit the initial capture. Supply a supported calibration with a different digest and matching context. Submit two ordered captures with the new calibration. | The first result is `WARMING` with reason `EPOCH_CHANGED`. The second is `AVAILABLE` with the new calibration. |
| Context loss and return | Submit matched captures until the result is `AVAILABLE`. Supply a fresh Perception result without context. Restore matching context for the next two captures. | The sequence is `UNAVAILABLE` with reason `CONTEXT_UNAVAILABLE`, then `WARMING` with reason `INPUT_RECOVERED`, then `AVAILABLE`. |
| Gap of exactly one second | Submit the initial capture. Advance the newer-frame simulation time by exactly 1 s and submit the next matched result in the same stream. | The result is `AVAILABLE`. The fusion stub receives an elapsed time of exactly 1 s. |
| Gap of one second plus one nanosecond | Submit the initial capture in a fresh instance. Advance the newer-frame simulation time by 1 s + 1 ns. Submit that matched result and then the next fresh match. | The first result after the gap is `WARMING` with reason `CAPTURE_GAP`. The following result is `AVAILABLE`. |

### Pass criteria

- Every `WARMING` and `UNAVAILABLE` result in these scenarios has invalid path,
  lead, and plan estimates. Assessment resets its tracking and skips fusion
  for those results.
- Every expected `AVAILABLE` result matches the accepted capture and carries
  the valid estimates returned by the stub.
- All seven scenarios produce the expected sequence and reason codes.
