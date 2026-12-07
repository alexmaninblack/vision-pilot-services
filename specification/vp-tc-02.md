<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Perception routes the correct frames to each model and publishes
one combined result identified by the original pair.

### Setup

Prepare two visually distinct front-camera images with valid capture metadata
and per-frame calibration. Use recording model stubs with distinct outputs
and capture all publications. Start each failure trial from a successful
publication so the publication count can be compared before and after.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Model inputs | Submit the valid pair in capture order. Compare each recorded model input with the expected prepared frame. | AutoSpeed and AutoSteer each receive the newer image. AutoDrive receives the older image followed by the newer image, each with its corresponding mapping. |
| Combined output | Read the published result from the successful input. Compare its identities, profiles, and output values with the supplied pair and model stubs. | One result carries both original capture identities, the active model and preprocessing profiles, and all three model outputs. |
| Repeated input | Immediately submit the accepted pair again. | The repeat produces no new publication. |
| Unusable calibration | Submit a fresh pair without calibration. In a separate trial, return calibration for another capture or binding. | Each trial produces no new publication. |
| Model failure | Submit a fresh calibrated pair and make one model report an inference failure. | The publication count stays unchanged. |

### Pass criteria

The recorded inputs and combined output match the valid reference pair.
Every negative trial leaves the publication count unchanged.
