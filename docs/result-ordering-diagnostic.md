<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Perception ordering

**US1.1 → U1 · VP-UC-03 → VP-RQ-06 → assessment-recovery → VP-TC-06**

As a Vision Pilot QA engineer, I want the first ordering rejection in a saved
Perception stream or an explicit clean result.

Call `vision_assessment.result_ordering_diagnostic.diagnose(path)` on a local
UTF-8 JSONL file. One bounded binary pass accepts LF, CRLF and an unterminated
last record. It skips JSON-whitespace-only lines. The 65,536-byte record limit
includes padding and excludes the terminator.

Protocol validates each DTO. Every record must match the first record's
binding, producer epoch and model and preprocessing profiles. A call-local
Temporal gate admits input whose sequence, newer-frame number and newer-frame
simulation time all increase. Rejection retains the accepted reference.

At EOF, `status`, `position` and `fields` are `no_violation`, `None` and
`[]` for clean input. A `violation` gives the first one-based nonblank
position and each offending field in sequence, frame and time order. Each
entry has `field` (`producer.sequence`, `frames[-1].frame` or
`frames[-1].simulationTimeNs`), `kind` (`tie` or `decrease`), `previous`
and `current` with raw integers and nanoseconds.

Input errors override a finding. `protocol.Invalid` reports `INVALID_RECORD N`
for malformed or oversized data, `SESSION_IDENTITY_CHANGED N` for a changed
stream key and `EMPTY_RECORDING` for no records. File I/O and unexpected
admission errors propagate.

Run offline unittest discovery for the diagnostic, Protocol, Temporal and
Assessment. Expect exact findings, repeatable replay and positional errors.
The service stub checks reset, zero rejected outputs or updates, a retained
reference and WARMING with `RECOVERY_AFTER_REGRESSION` on fresh matched input.
The tests use synthetic data and exercise offline behavior.
