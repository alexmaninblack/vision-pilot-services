<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->
# Offline Assessment elapsed time diagnostic

As a Vision Pilot engineer, I want the longest recorded interval and its first
position so I can locate it in a saved Assessment stream. VP-UC-02 and VP-UC-03
trace through VP-RQ-08 and the `assessment-interfaces` and `assessment-recovery`
designs to VP-TC-08. The diagnostic suite tests the saved output boundary.

Pass a local string or path-like object to
`vision_assessment.elapsed_time_diagnostic.diagnose(path)`. The recording uses
BOM-free UTF-8 JSONL with LF or CRLF and an optional final terminator. Reads are
bounded to 65,538 bytes. The 65,536-byte payload limit applies before skipping
empty or space/tab/CR-only lines. Raw NUL is invalid. `protocol.loads` and
`protocol.assessment` validate each DTO. The first fixes all binding fields,
`producer.epoch`, `input.epoch` and both profiles. Same-identity resets are valid.

The function scans once and compares `deltaSimulationNs` directly. Null records
count toward the one-based position and ties keep the first position. After
valid EOF and close it returns `status`, `max_delta_ns` and `position`. For
null, 100000000, null, 300000000, 300000000 and 100000000 ns, expect `ok`,
300000000 ns and position 4. Empty and all-null streams return `no_intervals`,
`None` and `None`.

Corruption raises `protocol.Invalid` with `INVALID_RECORD <position>` using
one plus the valid record count. No partial summary is returned. Open, read
and close errors propagate unchanged. Repair the input and rerun from the start
for a repeatable result.

Run the first command on the base and the second on the candidate.

```sh
PYTHONPATH=common:apps/assessment:tests python3 -m unittest test_assessment test_protocol
PYTHONPATH=common:apps/assessment:tests python3 -m unittest test_assessment test_protocol test_elapsed_time_diagnostic
```

Expect maxima at positions 1 and 2 and acceptance of 1 and 1000000000 ns.
Corruption after a valid maximum and a null yields `INVALID_RECORD 3`. The tests cover repair, I/O errors, read bounds and unchanged synthetic service
bytes. The baseline regression fails an assertion before importing the module.

The diagnostic covers one stream of recorded values. Frame recomputation and
cross-record chronology are outside its scope. The service and wire schema
stay at pinned main. Checks are offline and independent of PR #8.
