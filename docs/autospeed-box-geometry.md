<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# AutoSpeed box geometry

VP-UC-01 and VP-RQ-02 trace through the Perception design
`perception-input-and-models` to `_autospeed_detections` in
`apps/perception/vision_perception/outputs.py` and the VP-TC-02 regression
in `tests/test_autospeed_box_geometry.py`.

Both AutoSpeed decoders filter by confidence before checking geometry.
The shared postprocessor requires positive dimensions and strictly
ordered computed corners on both axes. If floating-point rounding makes
either pair of corners equal, the selected box invalidates the entire
AutoSpeed result with `AUTOSPEED_BOX_INVALID` before NMS.

VP-TC-02 checks width-only and height-only collapse, including mixed
results with a valid box first, for synthetic list and NumPy FP32 inputs.
Each invalid decode must raise the expected error and call NMS zero times.
A subsequent valid decode must call NMS once and return the expected box,
class, score and probabilities. Near-threshold inputs check filtering,
including a collapsed box below the threshold. Ordinary boxes check
class-agnostic suppression, score ordering and stable order for ties.

The offline Perception entry-point check runs the real resource loop,
runtime inference orchestration, calibration and payload validation,
with synthetic camera pairs and model outputs. For each width-only,
height-only and mixed result, the loop reports `AUTOSPEED_BOX_INVALID`
with zero NMS calls and zero combined publications before the next
pair. The next fresh valid pair calls NMS once and issues one combined
publication request containing both fresh frame identities, capture
binding and expected model payload. Invalid captures do not advance
the publication sequence.

This verifies the publication request at a fake client boundary.
Native execution, real camera and model inputs, transport and
downstream delivery remain outside the offline check.
