<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Perception turns an ordered pair of front-camera images into model estimates
that Assessment can match back to the exact captures. Camera Access provides
the images and capture metadata. Perception owns admission, image preparation,
inference, and publication of the combined result.

### Inputs and outputs

| Direction | Data |
| --- | --- |
| Camera Access → Perception | Two 720p JPEGs in the retained native profile, with source session, camera, calibration, frame numbers, timestamps, and image digests. |
| Calibration provider → Perception | The calibration and image mappings for the admitted pair. |
| Perception → Assessment | Raw model outputs, both capture identities, the producer sequence, and the active model and preprocessing profiles. |

### Data flow

```mermaid
flowchart LR
  Camera["Camera Access"] --> Check["Validate pair and calibration"]
  Check --> Newer["Newer frame"]
  Check --> Both["Both frames in capture order"]
  Newer --> Single["AutoSpeed and AutoSteer"]
  Both --> Temporal["AutoDrive"]
  Single --> Publish["Publish combined result for the pair"]
  Temporal --> Publish
```

| Model | Input | Contribution |
| --- | --- | --- |
| AutoSpeed | Newer frame | Detections relative to the predicted driving path. |
| AutoSteer | Newer frame | Ego-path waypoints and the model's raw path mask values. |
| AutoDrive | Both frames in capture order | Direct estimates of object presence, distance, and curvature. |

Each image is prepared using its corresponding mapping. The retained Jetson
package uses TensorRT FP32 for the three models.

### Admission and publication rules

- Both frames belong to the same source session, front camera, and calibration.
  Frame numbers and both clocks advance. The simulation-time interval is
  80 to 120 ms inclusive, and both image digests match their declarations.
- Calibration must match the admitted pair. An immediately repeated pair,
  rejected input, or failed inference leaves the publication count unchanged.
- A successful publication carries all three model outputs and both original
  capture identities, so Assessment can join the result to matching context.
