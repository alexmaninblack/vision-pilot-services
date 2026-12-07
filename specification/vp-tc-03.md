<!-- SPDX-FileCopyrightText: 2026 maninblack -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

Verify that Assessment only fuses a Perception result with context for its
newer capture, and expresses missing inputs through result validity.

### Setup

Build a valid Perception sequence and matching context with a supported
calibration. Use a fusion stub that records updates. Before each trial, feed
matched inputs until Assessment is `AVAILABLE`. Change only the input named
in the trial.

### Steps and expected results

| Scenario | Steps | Expected results |
| --- | --- | --- |
| Matching context | Submit the next Perception result and matching context for its newer frame. | Assessment calls fusion with that context and publishes a result tied to the accepted capture. |
| Missing context | Submit a fresh Perception result and omit its context. | Assessment publishes `UNAVAILABLE` with reason `CONTEXT_UNAVAILABLE`. Path, lead, and plan are invalid. Fusion is skipped. |
| Unavailable calibration | Submit matching context that explicitly reports calibration unavailable. | Assessment publishes `UNAVAILABLE` with reason `CALIBRATION_UNAVAILABLE`. All estimates are invalid. Fusion is skipped. |
| Invalid Perception estimate | Invalidate one model result while keeping the context matched and calibrated. | Assessment publishes `UNAVAILABLE` with reason `PERCEPTION_INVALID`. All estimates are invalid. Fusion is skipped. |
| Context mismatch | In independent trials, supply well-formed context for another source session and for another frame in the same source session. | Assessment rejects the context with `CONTEXT_CAPTURE_MISMATCH` before fusion and produces no assessment result for the rejected input. |

### Pass criteria

Only matching, usable context reaches fusion. Missing inputs produce the
expected unavailable result, and mismatched context is rejected.
