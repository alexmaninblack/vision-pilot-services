<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Reject empty frame lists before Assessment context lookup

The Assessment loop advances the producer cursor as soon as it receives a
Perception result. An empty frame list previously raised `IndexError` when the
loop indexed the newer frame. The guard follows cursor advancement and routes
the empty list to the existing `PAIR_INVALID` handler before indexing or
requesting context. A successful publication clears the remembered failure so
a later empty list can generate a fresh diagnostic.

| Use case and requirement | Design | Offline coverage |
| --- | --- | --- |
| VP-UC-02 / VP-RQ-03 | assessment-interfaces | VP-TC-03 checks empty-list rejection before context lookup, core processing or publishing, and checks newer-frame lookup for valid input. |
| VP-UC-03 / VP-RQ-07 | assessment-recovery | VP-TC-07 checks cursor advancement, diagnostic deduplication, recovery against the valid control and diagnostic reset after publication. |

## Offline verification

Run `tests/test_reject_empty_frame_lists_before_context_lookup.py` with the
repository's offline unittest runner, then run the full suite. Use the runner
report and log for the exact candidate revision as evidence for VP-TC-03 and
VP-TC-07.

1. Run the loop with one valid pair and matching context. Expect a single
   context request for the newer frame, one core call and one valid Assessment
   publication in the initial `WARMING` state.
2. In a separate loop, feed two empty lists with distinct producer sequences,
   then the same valid pair and one more empty list. Expect the read cursor to
   advance past both initial empty results, each to take the retry path, and
   the two to emit one `PAIR_INVALID` diagnostic with zero context lookups,
   core calls or publications.
3. Expect the recovered pair to use the same context and produce the same single
   publication as the control. Expect the final empty list to emit a fresh
   `PAIR_INVALID` diagnostic with no context lookup, core call or publication.

The test runs the service loop and Python Assessment core with synthetic
clients, a fixed clock, and a stub native algorithm. The evidence covers offline
loop behavior for empty frame lists and the next valid pair. Native execution,
live transport and hardware behavior are outside this test's scope.
