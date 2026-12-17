<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Perception tensor buffer isolation

VP-UC-01 and VP-RQ-02 trace through the perception-input-and-models
design to `apps/perception/vision_perception/preprocessing.py`. The
`tensors` helper checks the shared, previous and current caller-supplied
FP32 destinations for pairwise storage overlap before resizing, warping
or writing. Any overlapping pair raises a local `ValueError`. Adjacent
disjoint slices of one allocation and independent buffers remain valid.
A one-pass iterable is consumed once and valid supplied arrays are
returned by identity. The default call continues to allocate its outputs.
AutoSpeed and AutoSteer receive the newer frame's shared tensor, while
AutoDrive receives the previous and current tensors in that order.

VP-TC-02 is extended by `tests/test_tensor_buffer_overlap.py`. Each
pair must reject the same array object and distinct partially overlapping
views without calling resize or warp or changing any sentinel bytes in
the backing allocations. A subsequent call using adjacent disjoint
slices must succeed. It and the separate-buffer path must produce the
same bytes as default allocation for distinct synthetic frames and
mappings. The regression should fail on the original preprocessing
source, and the complete offline suite should pass on the candidate.

The checks use synthetic arrays and fake image operations. Evidence
covers the optional preprocessing helper with contiguous FP32 buffers.
Camera admission, native runtime execution, model inference, hardware
behavior and publication are outside the verification scope.
