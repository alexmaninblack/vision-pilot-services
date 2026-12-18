<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Offline Assessment tracking recovery

Under VP-UC-03 (US1.1), an Assessment QA engineer can locate the first
post-gap recovery in one saved session. VP-RQ-07 traces through
assessment-recovery to VP-TC-07. U1 implements FR1 via BR1.1 and FR2 via BR2.1.

Call `vision_assessment.tracking_recovery_diagnostic.diagnose(path)`. FR1 uses
bounded binary reads of strict UTF-8 JSONL with LF, CRLF or a complete
unterminated record. BOM and raw NUL are invalid. The 65,536-byte payload
limit applies before skipping blanks. The public Assessment validator
checks records through EOF, and the diagnostic matches the first record's
producer epoch and five bindings. Existing protocol and I/O errors
propagate. Framing, identity and escaped numeric errors raise `protocol.Invalid`.

FR2 counts from 1 at the first CAPTURE_GAP, including repeated gaps. The
first subsequent AVAILABLE freezes the position. At clean EOF the report
contains `status` and `recovery_position`. Gapless or empty input yields
`no_gap` and `None`. A gap without later AVAILABLE yields
`recovery_unconfirmed` and `None`.

## Offline verification

Use the offline unittest runner. Expect the presence assertion to fail on main.
Repeat candidate checks and compare Assessment and protocol results to main.

- WARMING/CAPTURE_GAP, UNAVAILABLE, WARMING and AVAILABLE yield `recovered`
  at 4. Truncation yields `recovery_unconfirmed` with `None`. Append AVAILABLE
  to restore 4. A pre-gap AVAILABLE, blanks and a later AVAILABLE leave 4.
- AVAILABLE/CAPTURE_GAP alone is unconfirmed. Follow it with another gap
  and AVAILABLE/CAPTURE_GAP to recover at 3.
- Check line endings and the byte limit on records and blanks. Expect
  `protocol.Invalid` for malformed input or identity changes through EOF.
  Verify read-only access. Retain the report, runner log and receipt.

## Limitations

This callable is independent of PR #8. It reads one local recording, has no
write or service side effects, and provides a message position only.
