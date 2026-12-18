<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Assessment path status

A Vision Pilot diagnostic consumer needs path availability (VP-UC-02).
VP-RQ-04 and `assessment-interfaces` define estimate validity. Related
test coverage is VP-TC-04.

Import `path_status` from `vision_assessment.path_status`. It calls
`vision_common.protocol.assessment(message)` once on the original whole
message before reading the path. Any validator `Invalid` propagates as the
same object with its type, arguments and text intact, including errors in
non-path fields.

A true `path.valid` returns `PATH_AVAILABLE`. A false flag returns
`UNAVAILABLE` in every state and requires four null estimates in the path
object. A null path object raises `Invalid`. Only `AVAILABLE` permits a
true flag.

Calls use the current input without mutation, retained state or external
operations. The first valid message after repeated failures immediately
returns its status. The result reports estimate availability and conveys
no driving-safety, path-quality or readiness claim.

## Offline verification

Run the synthetic tests from the repository root.

```sh
PYTHONPATH=common:apps/assessment python3 -m unittest discover -s tests -p 'test_path_status.py'
```

Expect a base assertion before helper import, then passing focused tests
and offline regressions with the helper.

| Check | Expected result |
| --- | --- |
| P1, P2 | Exact results at point and yaw limits, with an invalid plan and in all four states. |
| N1-N4 | Original `Invalid` for malformed path or non-path fields, a true flag outside `AVAILABLE`, or a null path object. Four null estimates with a false flag are valid. |
| R1-R3 | One validation per call on the same whole message, preserved values, nested identities and key order, and immediate recovery on valid input. |
| S1 | Zero output, file I/O, network, subprocess, service or native initialization at the observed load and call boundaries. |
| D1, C1 | English trace and precisely three additions for the helper, tests and this note. |
