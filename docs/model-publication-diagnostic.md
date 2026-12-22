<!--
SPDX-FileCopyrightText: 2026 maninblack
SPDX-License-Identifier: Apache-2.0
-->

# Saved Perception result diagnostic

As a Vision Pilot engineer, I want per-class AutoSpeed counts from saved
Perception results for offline inspection.

SDV-205 and SDV-208 trace VP-UC-01 through VP-RQ-02 and
`perception-input-and-models` to VP-TC-02. Base `9bc39eaf` is independent of PR #4.

## Interface and recovery

Call `vision_perception.model_publication_diagnostic.diagnose(value)` with one
decoded result. It calls `vision_common.protocol.perception(value)` once
before reading AutoSpeed. Validator errors propagate unchanged and silently.
Correct the input and retry. Each call leaves the input intact.

Available AutoSpeed returns fresh counts in classId order 0–3. Unavailable
AutoSpeed returns `None` (JSON null). Callers handle I/O and encoding.
Checks use synthetic data. Live services and hardware are outside scope.

## Offline verification

From the repository root, run the focused check.

```sh
PYTHONPATH=common:apps/perception python3 -m unittest discover -s tests -p test_model_publication_diagnostic.py
```

- The base fails the module-exists assertion.
- Mixed classes `[2,0,2,3]` give `[1,0,2,1]`, empty gives `[0,0,0,0]`,
  and unavailable gives `None`. 128 class-3 rows give `[0,0,0,128]`. Row
  129 is rejected. The tolerance case counts declared class 0.
- Malformed rows, fields, profiles, metadata, other models and timings raise
  exact errors silently. Other-model and timing checks use both speed flags.
- Retry returns equal counts in a distinct list. Inputs match snapshots.
  Import and calls stay offline. Cleanup restores both pipeline client aliases.
- The synthetic pipeline sends one full payload with the expected Exchange
  epoch. Its wire bytes match the fixture and pass protocol round-trip validation.

Run the full offline suite for service and wire regressions. Confirm the
baseline diff contains three additions.
