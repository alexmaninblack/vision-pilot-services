<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Perception JPEG decode recovery

VP-UC-01, VP-RQ-01 and VP-RQ-02 trace to the `perception-input-and-models`
design. Perception checks both JPEG envelopes before decoding. A `cv2.error`
from either pixel decoder call becomes the existing `PIXEL_DECODE_INVALID`
rejection with the decoder error retained as its cause. The service loop
handles that rejection before inference, sequence advancement and publication.
The next fresh admitted pair follows the existing preprocessing, model routing
and capture-bound publication path.

## Offline verification

Run the existing offline regression suite with
`python -m unittest discover -s tests` from the repository root with the
repository packages on the Python import path.

- VP-TC-01 injects a decoder exception on the older frame. VP-TC-02 injects it
  on the newer frame in the next pair within the same service loop. Each pair
  yields `PIXEL_DECODE_INVALID`, zero inference and zero publish calls.
- The next fresh pair exercises each of the three model routes once and issues
  one combined publish call. Check the deterministic model payload, both capture
  identities, the binding, active model and preprocessing profiles, and producer
  sequence 1.
- Verify that empty and wrong-sized pixel results still reject and that
  unrelated exceptions propagate.

The test executes the runtime and service loop with deterministic doubles for
pixel decoding, tensors, model sessions, output adapters, schema validation and
resource I/O. It observes publish calls at the client boundary and checks the
valid payload against a clean run of the same pair with deterministic model outputs. Live JPEG decoding,
numerical model equivalence, hardware and external publication are outside the
offline test.
