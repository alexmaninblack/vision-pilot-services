<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Perception admits camera pairs only when their identity, order,
cadence, calibration, and image digests satisfy the input contract.

### Setup

Use a fixture with two valid front-camera JPEGs, matching capture calibration,
and correct image digests. Keep both camera and source identities fixed. Use
an inference stub that records calls and observe publications. Start each
scenario with a fresh pair so duplicate suppression does not affect admission.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Below the limit | Submit an otherwise valid pair with newer simulation time 79 ms after the older frame. | The pair is rejected before inference. No result is published. |
| Inclusive limits | Submit two independent valid pairs with intervals of 80 ms and 120 ms. Keep frame numbers and sensor times increasing. | Both pairs are admitted and reach inference with their original capture identities. |
| Above the limit | Submit an otherwise valid pair with an interval of 121 ms. | The pair is rejected before inference. No result is published. |
| Capture order | In separate inputs, reverse the frame-number order and reverse the sensor timestamp order. In each input, preserve the other ordering fields. | Each invalid pair is rejected before inference. |
| Pair identity | In separate inputs, change the newer frame's source session, camera, or calibration identity. | Each inconsistent pair is rejected before inference. |
| Payload integrity | Replace one image with another valid JPEG while keeping the original declared digest. | The pair is rejected before inference. No result is published. |

### Pass criteria

Both boundary values are accepted. Every negative input leaves inference and
publication counts unchanged.
