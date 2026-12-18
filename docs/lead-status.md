<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Assessment lead status

Diagnostics developers read reported lead presence.
VP-UC-02 → VP-RQ-04 → `assessment-interfaces` → VP-TC-04.

```python
from vision_assessment.lead_status import lead_status

status = lead_status(message)
```

The helper calls `vision_common.protocol.assessment(message)` once on the
original DTO before reading either flag (FR1, FR2). The flags map to these
statuses after validation succeeds (FR3).

| `lead.valid` | `lead.present` | Status |
| --- | --- | --- |
| `False` | `None` | `UNAVAILABLE` |
| `True` | `False` | `CLEAR_ROAD` |
| `True` | `True` | `LEAD_PRESENT` |

`AVAILABLE` permits all three. Other accepted states yield `UNAVAILABLE`.
Validator exceptions propagate unchanged (FR4). The next valid call
succeeds immediately, with no retained history (FR5). Plain DTO values
and container identities stay intact (FR6). Validator comparisons may
invoke caller-defined methods. Status describes reported presence only
and makes no road safety or freshness claim.

## Offline checks

```sh
PYTHONPATH=common:apps/assessment python3 -B -m unittest discover -s tests -p test_lead_status.py
```

- P1–P4 check the mappings and inclusive metric limits.
- R1–R2 check three interleaved calls per DTO, repeated failures and immediate recovery.
- N1–N4 expect matching validator error types and arguments for bad metrics, flags, other fields and inconsistent estimates.
- N5 checks a single call with the original DTO, no early flag reads, and exception identity with no flag reads on failure.
- I1 checks values and container identities after successes and failures.
- I2 guards a fresh import and both call outcomes. Expect only normal module loading, no prohibited operations and empty output (NFR1).
- D1 expects only the helper, test and note as new files (FR7, NFR2).

Expected: base assertion failure and passing offline suites with the additions.
